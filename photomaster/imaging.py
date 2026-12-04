"""Lecture des images, métadonnées EXIF, miniatures, empreintes et qualité."""
from __future__ import annotations

import colorsys
import hashlib
import io
import re
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, ExifTags

from .config import RAW_EXTENSIONS, VIDEO_EXTENSIONS

Image.MAX_IMAGE_PIXELS = 300_000_000

try:
    import pillow_heif  # type: ignore
    pillow_heif.register_heif_opener()
    HEIF_OK = True
except Exception:  # pragma: no cover
    HEIF_OK = False

try:
    import rawpy  # type: ignore
    RAW_OK = True
except Exception:  # pragma: no cover
    RAW_OK = False

try:
    import imagehash  # type: ignore
except Exception:  # pragma: no cover
    imagehash = None

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None

THUMB_SIZE = 400


# ----------------------------------------------------------------------------- ouverture
def open_image(path: str | Path, max_side: int | None = None) -> Image.Image:
    """Ouvre n'importe quel format pris en charge, orientation corrigée, en RGB."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in VIDEO_EXTENSIONS:
        from .media import video_probe
        img, _ = video_probe(path)
        if max_side and max(img.size) > max_side:
            img.thumbnail((max_side, max_side), Image.LANCZOS)
        return img
    if ext in RAW_EXTENSIONS:
        if not RAW_OK:
            raise RuntimeError("Format RAW : installez le module rawpy")
        with rawpy.imread(str(path)) as raw:
            try:
                thumb = raw.extract_thumb()
                if thumb.format == rawpy.ThumbFormat.JPEG:
                    img = Image.open(io.BytesIO(thumb.data))
                    img = ImageOps.exif_transpose(img)
                else:
                    img = Image.fromarray(thumb.data)
            except Exception:
                img = Image.fromarray(raw.postprocess(half_size=True, use_camera_wb=True))
    else:
        img = Image.open(path)
        if max_side and hasattr(img, "draft") and img.format == "JPEG":
            img.draft("RGB", (max_side, max_side))
        try:
            img = ImageOps.exif_transpose(img)
        except Exception:
            pass
    if getattr(img, "n_frames", 1) > 1:
        img.seek(0)
    if img.mode not in ("RGB",):
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
    if max_side and max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.LANCZOS)
    return img


def file_md5(path: str | Path, chunk=1 << 20) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ----------------------------------------------------------------------------- EXIF
_FILENAME_DATE = [
    re.compile(r"(20\d{2}|19\d{2})[-_.]?(\d{2})[-_.]?(\d{2})[ _\-T.]?(\d{2})[-_.h:]?(\d{2})[-_.m:]?(\d{2})"),
    re.compile(r"(20\d{2}|19\d{2})[-_.]?(\d{2})[-_.]?(\d{2})"),
]


def _ratio(v) -> float:
    try:
        return float(v)
    except Exception:
        try:
            return v[0] / v[1]
        except Exception:
            return 0.0


def _dms(values, ref) -> float | None:
    try:
        d, m, s = (_ratio(x) for x in values)
        val = d + m / 60 + s / 3600
        if ref in ("S", "W", b"S", b"W"):
            val = -val
        return val
    except Exception:
        return None


def _parse_exif_date(s) -> datetime | None:
    if not s:
        return None
    s = str(s).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            d = datetime.strptime(s[:19], fmt)
            if 1900 < d.year < 2100:
                return d
        except ValueError:
            continue
    return None


def date_from_filename(name: str) -> datetime | None:
    for rx in _FILENAME_DATE:
        m = rx.search(name)
        if m:
            parts = [int(x) for x in m.groups()]
            try:
                d = datetime(*parts)
                if 1990 <= d.year <= datetime.now().year + 1:
                    return d
            except ValueError:
                continue
    return None


def read_metadata(path: str | Path, img: Image.Image | None = None) -> dict:
    """Métadonnées de base + EXIF (date, appareil, GPS…)."""
    path = Path(path)
    st = path.stat()
    meta = {
        "size": st.st_size, "mtime": st.st_mtime, "width": None, "height": None,
        "taken": None, "date_source": None, "camera_make": None, "camera_model": None,
        "lens": None, "iso": None, "fnumber": None, "exposure": None, "focal": None,
        "lat": None, "lon": None, "alt": None, "software": None, "pano": False,
    }
    exif = None
    try:
        if path.suffix.lower() not in RAW_EXTENSIONS:
            with Image.open(path) as im:
                meta["width"], meta["height"] = im.size
                exif = im.getexif()
                # orientation 5-8 : dimensions inversées à l'affichage
                if exif and exif.get(0x0112) in (5, 6, 7, 8):
                    meta["width"], meta["height"] = im.size[1], im.size[0]
        elif img is not None:
            meta["width"], meta["height"] = img.size
    except Exception:
        exif = None

    if exif:
        base = dict(exif)
        try:
            sub = dict(exif.get_ifd(0x8769))
        except Exception:
            sub = {}
        try:
            gps = dict(exif.get_ifd(0x8825))
        except Exception:
            gps = {}
        d = (_parse_exif_date(sub.get(36867)) or _parse_exif_date(sub.get(36868))
             or _parse_exif_date(base.get(306)))
        if d:
            meta["taken"], meta["date_source"] = d, "exif"
        meta["camera_make"] = (str(base.get(271) or "").strip().strip("\x00") or None)
        meta["camera_model"] = (str(base.get(272) or "").strip().strip("\x00") or None)
        meta["lens"] = (str(sub.get(42036) or "").strip().strip("\x00") or None)
        meta["software"] = (str(base.get(305) or "").strip().strip("\x00")[:80] or None)
        iso = sub.get(34855)
        if isinstance(iso, (tuple, list)):
            iso = iso[0] if iso else None
        meta["iso"] = int(iso) if iso else None
        if sub.get(33437):
            meta["fnumber"] = round(_ratio(sub.get(33437)), 1)
        if sub.get(33434):
            t = _ratio(sub.get(33434))
            meta["exposure"] = (f"1/{round(1 / t)} s" if 0 < t < 1 else f"{t:g} s") if t else None
        if sub.get(37386):
            meta["focal"] = round(_ratio(sub.get(37386)), 1)
        if gps:
            lat = _dms(gps.get(2), gps.get(1)) if gps.get(2) else None
            lon = _dms(gps.get(4), gps.get(3)) if gps.get(4) else None
            if lat is not None and lon is not None and not (lat == 0 and lon == 0):
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    meta["lat"], meta["lon"] = lat, lon
                    if gps.get(6) is not None:
                        alt = _ratio(gps.get(6))
                        if gps.get(5) in (1, b"\x01"):
                            alt = -alt
                        meta["alt"] = round(alt, 1)

    if meta["taken"] is None:
        d = date_from_filename(path.name)
        if d:
            meta["taken"], meta["date_source"] = d, "nom"
        else:
            meta["taken"], meta["date_source"] = datetime.fromtimestamp(st.st_mtime), "fichier"
    return meta


def exif_display(path: str | Path) -> list[tuple[str, str]]:
    """Toutes les balises EXIF lisibles (pour la fiche d'information)."""
    out = []
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            items = dict(ex)
            try:
                items.update(ex.get_ifd(0x8769))
            except Exception:
                pass
            for k, v in items.items():
                name = ExifTags.TAGS.get(k)
                if not name or name in ("MakerNote", "UserComment", "PrintImageMatching") or isinstance(v, bytes):
                    continue
                s = str(v)
                if len(s) > 80:
                    s = s[:77] + "…"
                out.append((name, s))
    except Exception:
        pass
    return sorted(out)


# ----------------------------------------------------------------------------- analyse
def make_thumbnail(img: Image.Image, dest: Path, size: int = THUMB_SIZE) -> None:
    t = img.copy()
    t.thumbnail((size, size), Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    t.save(dest, "JPEG", quality=85, optimize=True)


def perceptual_hash(img: Image.Image) -> int | None:
    if imagehash is None:
        return None
    h = imagehash.phash(img, hash_size=8)
    v = int(str(h), 16)
    # stocké en entier signé 64 bits pour SQLite
    return v - (1 << 64) if v >= (1 << 63) else v


def quality_metrics(img: Image.Image) -> dict:
    """Netteté (variance du laplacien), luminosité moyenne, part de pixels brûlés."""
    g = img.convert("L")
    g.thumbnail((800, 800))
    a = np.asarray(g, dtype=np.float32)
    if cv2 is not None:
        blur = float(cv2.Laplacian(a, cv2.CV_32F).var())
    else:  # repli numpy
        lap = (-4 * a[1:-1, 1:-1] + a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:])
        blur = float(lap.var())
    return {
        "blur": round(blur, 1),
        "brightness": round(float(a.mean()), 1),
        "overexposed": round(float((a >= 250).mean()), 3),
    }


COLOR_NAMES = ["noir", "blanc", "gris", "rouge", "orange", "jaune", "vert", "bleu",
               "violet", "rose", "marron", "beige"]
COLOR_HEX = {"noir": "#1a1a1a", "blanc": "#f5f5f5", "gris": "#8c8c8c", "rouge": "#d32f2f",
             "orange": "#f57c00", "jaune": "#fbc02d", "vert": "#388e3c", "bleu": "#1976d2",
             "violet": "#7b1fa2", "rose": "#e91e63", "marron": "#6d4c41", "beige": "#d7c4a3"}


def name_color(rgb) -> str:
    r, g, b = (c / 255 for c in rgb)
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    h *= 360
    if v < 0.18:
        return "noir"
    if s < 0.12:
        return "blanc" if v > 0.85 else "gris"
    if 15 <= h < 50 and s < 0.45 and v > 0.6:
        return "beige"
    if (h < 45 or h >= 345) and v < 0.55:
        return "marron"
    if 20 <= h < 45 and v < 0.75 and s > 0.35:
        return "marron"
    if h < 15 or h >= 345:
        return "rose" if (s < 0.5 and v > 0.7) else "rouge"
    if h < 40:
        return "orange"
    if h < 68:
        return "jaune"
    if h < 165:
        return "vert"
    if h < 255:
        return "bleu"
    if h < 290:
        return "violet"
    return "rose"


def dominant_colors(img: Image.Image, n: int = 3) -> tuple[list[str], str]:
    small = img.copy()
    small.thumbnail((96, 96))
    q = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts) or 1
    shares: dict[str, float] = {}
    first_rgb = None
    for c, idx in counts:
        rgb = pal[idx * 3: idx * 3 + 3]
        if first_rgb is None:
            first_rgb = rgb
        nm = name_color(rgb)
        shares[nm] = shares.get(nm, 0) + c / total
    names = [k for k, v in sorted(shares.items(), key=lambda kv: -kv[1]) if v >= 0.10][:n]
    hexv = "#%02x%02x%02x" % tuple(first_rgb or (128, 128, 128))
    return names, hexv


def basic_vector(img: Image.Image) -> np.ndarray:
    """Signature visuelle légère (sans IA) : histogramme HSV + vignette en niveaux de gris.

    Sert de repli pour la recherche d'images similaires quand CLIP n'est pas installé.
    """
    small = img.copy()
    small.thumbnail((128, 128))
    hsv = np.asarray(small.convert("HSV"), dtype=np.float32) / 255.0
    hist, _ = np.histogramdd(hsv.reshape(-1, 3), bins=(8, 4, 4), range=((0, 1), (0, 1), (0, 1)))
    hist = np.sqrt(hist.flatten() / max(hist.sum(), 1))
    g = np.asarray(img.convert("L").resize((8, 8), Image.BILINEAR), dtype=np.float32).flatten()
    g = (g - g.mean()) / (g.std() + 1e-6) * 0.08
    v = np.concatenate([hist, g]).astype(np.float32)
    return v / (np.linalg.norm(v) + 1e-9)
