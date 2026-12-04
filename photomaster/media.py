"""Vidéos (miniature, durée, date, GPS) et photos de drone (altitude, inclinaison nacelle)."""
from __future__ import annotations

import re
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image

from .config import VIDEO_EXTENSIONS

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None


def is_video(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


# ----------------------------------------------------------------------------- MP4 / MOV
def _atoms(f, start, end):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        hdr = f.read(8)
        if len(hdr) < 8:
            return
        size, typ = struct.unpack(">I4s", hdr)
        head = 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            head = 16
        elif size == 0:
            size = end - pos
        if size < head:
            return
        yield typ, pos + head, pos + size
        pos += size


_ISO6709 = re.compile(rb"([+-]\d{1,2}\.\d{2,})([+-]\d{1,3}\.\d{2,})([+-]\d+(?:\.\d+)?)?/?")
_DATE_STR = re.compile(rb"(20\d{2}|19\d{2})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})([+-]\d{2}:?\d{2}|Z)?")


def mp4_metadata(path: str | Path) -> dict:
    """Date de création et position GPS d'un fichier MP4/MOV (iPhone, Android, DJI…)."""
    out = {"taken": None, "lat": None, "lon": None, "alt": None}
    try:
        size = Path(path).stat().st_size
        with open(path, "rb") as f:
            moov = None
            for typ, a, b in _atoms(f, 0, size):
                if typ == b"moov":
                    moov = (a, b)
                    break
            if not moov:
                return out
            a, b = moov
            if b - a > 64 * 1024 * 1024:
                return out
            f.seek(a)
            data = f.read(b - a)
    except Exception:
        return out
    # position (Apple ©xyz ou com.apple.quicktime.location.ISO6709, Android idem)
    for key in (b"\xa9xyz", b"ISO6709"):
        i = data.find(key)
        if i >= 0:
            m = _ISO6709.search(data, i, i + 200)
            if m:
                try:
                    lat, lon = float(m.group(1)), float(m.group(2))
                    if -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0):
                        out["lat"], out["lon"] = lat, lon
                        if m.group(3):
                            out["alt"] = float(m.group(3))
                        break
                except ValueError:
                    pass
    # date locale (com.apple.quicktime.creationdate) sinon mvhd (UTC)
    i = data.find(b"creationdate")
    if i >= 0:
        m = _DATE_STR.search(data, i, i + 300)
        if m:
            try:
                y, mo, d, h, mi, s = (int(x) for x in m.groups()[:6])
                out["taken"] = datetime(y, mo, d, h, mi, s)
            except ValueError:
                pass
    if out["taken"] is None:
        i = data.find(b"mvhd")
        if i >= 0:
            try:
                ver = data[i + 4]
                if ver == 1:
                    secs = struct.unpack(">Q", data[i + 8:i + 16])[0]
                else:
                    secs = struct.unpack(">I", data[i + 8:i + 12])[0]
                if secs > 0:
                    utc = datetime(1904, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=secs)
                    if 1995 < utc.year < 2100:
                        out["taken"] = utc.astimezone().replace(tzinfo=None)
            except Exception:
                pass
    return out


def video_probe(path: str | Path) -> tuple[Image.Image, dict]:
    """Image représentative (à 10 % de la durée) + durée, dimensions."""
    if cv2 is None:
        raise RuntimeError("OpenCV indisponible")
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError("Vidéo illisible")
    try:
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        duration = frames / fps if fps > 0 else None
        if frames > 10:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(frames * 0.1))
        ok, frame = cap.read()
        if not ok:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if not ok:
            raise RuntimeError("Impossible de lire une image de la vidéo")
        img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        return img, {"duration": duration, "width": img.size[0] or w, "height": img.size[1] or h}
    finally:
        cap.release()


def fmt_duration(sec) -> str:
    if not sec:
        return ""
    sec = int(round(sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


# ----------------------------------------------------------------------------- drone (DJI…)
def read_xmp_packet(path: str | Path, limit: int = 2 * 1024 * 1024) -> str | None:
    """Paquet XMP intégré au fichier (JPEG, HEIC, TIFF, DNG…), s'il existe."""
    try:
        with open(path, "rb") as f:
            data = f.read(limit)
    except OSError:
        return None
    i = data.find(b"<x:xmpmeta")
    if i < 0:
        return None
    j = data.find(b"</x:xmpmeta>", i)
    if j < 0:
        return None
    return data[i:j + 12].decode("utf-8", errors="replace")


def _xmp_num(xmp: str, name: str):
    m = re.search(name + r'\s*=\s*"([+-]?[\d.]+)"', xmp) or \
        re.search(r"<" + name + r">\s*([+-]?[\d.]+)\s*</" + name + ">", xmp)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


def drone_info(xmp: str | None, make: str | None) -> dict:
    out = {"is_drone": 0, "rel_alt": None, "gimbal_pitch": None}
    if not xmp and not make:
        return out
    x = xmp or ""
    if "drone-dji" in x or "drone:" in x or (make and make.strip().upper() in ("DJI", "PARROT", "AUTEL ROBOTICS", "SKYDIO")):
        out["is_drone"] = 1
        out["rel_alt"] = _xmp_num(x, "drone-dji:RelativeAltitude") or _xmp_num(x, "Camera:AboveGroundAltitude")
        out["gimbal_pitch"] = _xmp_num(x, "drone-dji:GimbalPitchDegree")
    return out
