"""Timelapse : petite vidéo MP4 à partir d'une série de photos (même point de vue ou tout un chantier).

Option « recaler » : chaque photo est alignée sur la première (points remarquables + homographie)
pour que le cadrage reste stable même si les photos n'ont pas été prises exactement du même endroit.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import annotations, imaging
from .annotations import font

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None


def _fit(img: Image.Image, W: int, H: int) -> Image.Image:
    im = img.copy()
    im.thumbnail((W, H), Image.LANCZOS)
    out = Image.new("RGB", (W, H), (0, 0, 0))
    out.paste(im, ((W - im.size[0]) // 2, (H - im.size[1]) // 2))
    return out


def _align(ref_gray, img_bgr):
    """Aligne img sur la référence ; renvoie l'image recalée ou None si impossible."""
    orb = cv2.ORB_create(3000)
    g = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    k1, d1 = orb.detectAndCompute(ref_gray, None)
    k2, d2 = orb.detectAndCompute(g, None)
    if d1 is None or d2 is None or len(k1) < 20 or len(k2) < 20:
        return None
    m = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d2, d1)
    m = sorted(m, key=lambda x: x.distance)[:400]
    if len(m) < 25:
        return None
    src = np.float32([k2[x.queryIdx].pt for x in m]).reshape(-1, 1, 2)
    dst = np.float32([k1[x.trainIdx].pt for x in m]).reshape(-1, 1, 2)
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    if H is None or mask is None or mask.sum() < 20:
        return None
    h, w = ref_gray.shape
    return cv2.warpPerspective(img_bgr, H, (w, h))


def _caption(frame: Image.Image, text: str, sub: str = "") -> Image.Image:
    d = ImageDraw.Draw(frame, "RGBA")
    W, H = frame.size
    f = font(int(H * 0.045))
    f2 = font(int(H * 0.028))
    d.rounded_rectangle((20, H - int(H * 0.13), 20 + int(W * 0.42), H - 20), radius=12, fill=(0, 0, 0, 150))
    d.text((40, H - int(H * 0.115)), text, font=f, fill=(255, 255, 255))
    if sub:
        d.text((40, H - int(H * 0.055)), sub, font=f2, fill=(220, 220, 220))
    return frame


def make(lib, ids: list[int], dest, seconds_per_photo: float = 1.0, fade: float = 0.4, fps: int = 25,
         size=(1920, 1080), align: bool = True, captions: bool = True, title: str = "",
         progress=lambda *a: None, cancel=lambda: False) -> Path:
    if cv2 is None:
        raise RuntimeError("OpenCV indisponible")
    db = lib.db
    rows = [db.photo(i) for i in ids]
    rows = [r for r in rows if r is not None and r["media_type"] == "photo"]
    rows.sort(key=lambda r: r["taken_ts"] or 0)
    if len(rows) < 2:
        raise ValueError("Il faut au moins 2 photos.")
    W, H = size
    dest = Path(dest)
    writer = None
    for codec in ("avc1", "mp4v"):
        writer = cv2.VideoWriter(str(dest), cv2.VideoWriter_fourcc(*codec), fps, (W, H))
        if writer.isOpened():
            break
    if writer is None or not writer.isOpened():
        raise RuntimeError("Impossible de créer la vidéo")
    hold = max(1, int(seconds_per_photo * fps))
    nfade = min(hold - 1, int(fade * fps)) if fade > 0 else 0
    ref_gray = None
    prev = None
    first_date = rows[0]["taken_ts"]
    try:
        for k, p in enumerate(rows):
            if cancel():
                break
            img = imaging.open_image(annotations.best_path(lib, p["id"], prefer_annotated=False), max_side=2400)
            frame = _fit(img, W, H)
            bgr = cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2BGR)
            if align:
                if ref_gray is None:
                    ref_gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                else:
                    al = _align(ref_gray, bgr)
                    if al is not None:
                        bgr = al
            if captions:
                pil = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                d = datetime.fromtimestamp(p["taken_ts"]) if p["taken_ts"] else None
                txt = d.strftime("%d/%m/%Y") if d else p["filename"]
                sub = title
                if d and first_date:
                    jours = int((p["taken_ts"] - first_date) // 86400)
                    sub = (title + " · " if title else "") + f"jour {jours}"
                bgr = cv2.cvtColor(np.asarray(_caption(pil, txt, sub)), cv2.COLOR_RGB2BGR)
            if prev is not None and nfade:
                for f in range(nfade):
                    a = (f + 1) / (nfade + 1)
                    writer.write(cv2.addWeighted(prev, 1 - a, bgr, a, 0))
            for _ in range(hold - (nfade if prev is not None else 0)):
                writer.write(bgr)
            prev = bgr
            progress("Création du timelapse", k + 1, len(rows))
        if prev is not None:
            for _ in range(fps):          # dernière image tenue 1 s de plus
                writer.write(prev)
    finally:
        writer.release()
    return dest
