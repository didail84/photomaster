"""Retouches simples, toujours sur une copie marquée « retouchée » (jamais utilisée comme preuve dans les
rapports de chantier) : rotation, redressement, recadrage, luminosité / contraste / couleurs / netteté,
correction automatique, et gomme (effacement d'un élément gênant par reconstruction du fond).
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

from . import imaging

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None

DEFAULT = {"rotate": 0, "straighten": 0.0, "crop": None, "brightness": 1.0, "contrast": 1.0, "saturation": 1.0,
           "sharpness": 1.0, "auto": False, "erase": []}


def edited_path(lib, pid: int) -> Path:
    return Path(lib.dir) / "edited" / f"{pid // 1000:04d}" / f"{pid}.jpg"


def load_ops(lib, pid: int) -> dict:
    r = lib.db.q1("SELECT ops FROM edits WHERE photo_id=?", (pid,))
    ops = dict(DEFAULT)
    if r and r[0]:
        try:
            ops.update(json.loads(r[0]))
        except ValueError:
            pass
    return ops


def has(lib, pid: int) -> bool:
    return edited_path(lib, pid).exists()


def _straighten(img: Image.Image, deg: float) -> Image.Image:
    if not deg:
        return img
    W, H = img.size
    r = img.rotate(-deg, resample=Image.BICUBIC, expand=False)
    # plus grand rectangle sans bord noir (même proportion)
    a = math.radians(abs(deg))
    s = 1 / (math.cos(a) + max(W / H, H / W) * math.sin(a))
    w, h = W * s, H * s
    return r.crop(((W - w) / 2, (H - h) / 2, (W + w) / 2, (H + h) / 2)).resize((W, H), Image.LANCZOS)


def _erase(img: Image.Image, rects) -> Image.Image:
    if not rects or cv2 is None:
        return img
    arr = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    H, W = arr.shape[:2]
    mask = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in rects:
        cv2.rectangle(mask, (int(min(x0, x1) * W), int(min(y0, y1) * H)), (int(max(x0, x1) * W), int(max(y0, y1) * H)),
                      255, -1)
    radius = max(3, int(max(W, H) * 0.004))
    out = cv2.inpaint(arr, mask, radius, cv2.INPAINT_TELEA)
    return Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))


def apply(img: Image.Image, ops: dict) -> Image.Image:
    img = img.convert("RGB")
    rot = int(ops.get("rotate") or 0) % 360
    if rot:
        img = img.rotate(-rot, expand=True)
    img = _straighten(img, float(ops.get("straighten") or 0))
    img = _erase(img, ops.get("erase") or [])
    c = ops.get("crop")
    if c:
        W, H = img.size
        x0, y0, x1, y1 = c
        box = (int(min(x0, x1) * W), int(min(y0, y1) * H), int(max(x0, x1) * W), int(max(y0, y1) * H))
        if box[2] - box[0] > 10 and box[3] - box[1] > 10:
            img = img.crop(box)
    if ops.get("auto"):
        img = ImageOps.autocontrast(img, cutoff=1)
    for key, enh in (("brightness", ImageEnhance.Brightness), ("contrast", ImageEnhance.Contrast),
                     ("saturation", ImageEnhance.Color), ("sharpness", ImageEnhance.Sharpness)):
        v = float(ops.get(key) or 1.0)
        if abs(v - 1.0) > 1e-3:
            img = enh(img).enhance(v)
    return img


def is_identity(ops: dict) -> bool:
    return all(ops.get(k) == v for k, v in DEFAULT.items())


def save(lib, pid: int, ops: dict) -> Path | None:
    p = lib.db.photo(pid)
    dest = edited_path(lib, pid)
    if is_identity(ops):
        lib.db.x("DELETE FROM edits WHERE photo_id=?", (pid,))
        if dest.exists():
            dest.unlink()
        return None
    img = imaging.open_image(p["path"], max_side=6000)
    out = apply(img, ops)
    dest.parent.mkdir(parents=True, exist_ok=True)
    exif = None
    try:
        with Image.open(p["path"]) as im:
            ex = im.getexif()
            if ex:
                ex[0x0112] = 1
                ex[0x0131] = "PhotoMaster (retouche)"
                exif = ex.tobytes()
    except Exception:
        pass
    out.save(dest, "JPEG", quality=92, **({"exif": exif} if exif else {}))
    lib.db.x("INSERT OR REPLACE INTO edits(photo_id, ops, path, updated_at) VALUES(?,?,?,?)",
             (pid, json.dumps(ops), str(dest), time.time()))
    return dest


def estimate_horizon(img: Image.Image) -> float:
    """Angle de redressement proposé (degrés) d'après les grandes lignes presque horizontales/verticales."""
    if cv2 is None:
        return 0.0
    g = np.asarray(img.convert("L").resize((800, int(800 * img.size[1] / img.size[0]))))
    edges = cv2.Canny(g, 60, 160)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 720, 80, minLineLength=120, maxLineGap=8)
    if lines is None:
        return 0.0
    angles = []
    for x0, y0, x1, y1 in lines[:, 0]:
        a = math.degrees(math.atan2(y1 - y0, x1 - x0))
        for ref in (0, 90, -90, 180, -180):
            d = a - ref
            if abs(d) <= 8:
                angles.append(d if ref in (0, 180, -180) else d)
    if not angles:
        return 0.0
    return round(float(np.median(angles)), 1)
