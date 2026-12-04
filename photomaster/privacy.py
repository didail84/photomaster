"""Floutage automatique des visages et des plaques d'immatriculation (RGPD) avant publication :
book de références, galerie web, export. Le floutage est appliqué sur une copie, jamais sur l'original.
"""
from __future__ import annotations

import os
import re

import numpy as np
from PIL import Image, ImageFilter

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None

PLATE_RX = re.compile(r"^([A-Z]{2}[- ]?\d{3}[- ]?[A-Z]{2})$|^(\d{1,4}[- ]?[A-Z]{1,3}[- ]?(\d{2}|2A|2B|97\d))$")
_plate_cascade = None


def _expand(box, W, H, k=0.18):
    x, y, w, h = box
    dx, dy = w * k, h * k
    return (max(0, int(x - dx)), max(0, int(y - dy)), min(W, int(x + w + dx)), min(H, int(y + h + dy)))


def face_boxes(img: Image.Image) -> list[tuple]:
    from .ai.faces import FaceEngine
    eng = FaceEngine.get()
    if not eng.available():
        return []
    W, H = img.size
    out = []
    for bbox, score, _emb, _crop in eng.analyze(img, min_score=0.6, max_side=1600):
        x, y, w, h = bbox
        out.append((x * W, y * H, w * W, h * H))
    return out


def plate_boxes(img: Image.Image) -> list[tuple]:
    """Plaques : lecture du texte (OCR) + forme des plaques françaises ; repli sur un détecteur OpenCV."""
    out = []
    try:
        from .ocr import OcrEngine
        eng = OcrEngine.get()
        if eng.available():
            arr = np.asarray(img.convert("RGB"))
            with eng._run_lock:
                res, _ = eng.engine(arr)
            for box, text, score in res or []:
                t = re.sub(r"[^A-Z0-9 -]", "", str(text).upper()).strip()
                if PLATE_RX.match(t) or PLATE_RX.match(t.replace(" ", "-")):
                    xs = [p[0] for p in box]
                    ys = [p[1] for p in box]
                    out.append((min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    except Exception:
        pass
    if not out and cv2 is not None:
        global _plate_cascade
        if _plate_cascade is None:
            _plate_cascade = False
            try:
                p = os.path.join(cv2.data.haarcascades, "haarcascade_russian_plate_number.xml")
                c = cv2.CascadeClassifier(p) if os.path.exists(p) else None
                if c is not None and not c.empty():
                    _plate_cascade = c
            except Exception:
                pass
        if _plate_cascade:
            g = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
            for (x, y, w, h) in _plate_cascade.detectMultiScale(g, 1.1, 6, minSize=(60, 15)):
                if 2.0 <= w / max(1, h) <= 6.5:
                    out.append((x, y, w, h))
    return out


def blur_boxes(img: Image.Image, boxes, mode: str = "pixel") -> Image.Image:
    img = img.convert("RGB").copy()
    W, H = img.size
    for b in boxes:
        x0, y0, x1, y1 = _expand(b, W, H)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        region = img.crop((x0, y0, x1, y1))
        if mode == "pixel":
            n = max(4, (x1 - x0) // 12)
            region = region.resize((max(1, (x1 - x0) // n), max(1, (y1 - y0) // n)), Image.BILINEAR)
            region = region.resize((x1 - x0, y1 - y0), Image.NEAREST)
        else:
            region = region.filter(ImageFilter.GaussianBlur(max(6, (x1 - x0) // 6)))
        img.paste(region, (x0, y0))
    return img


def anonymize(img: Image.Image, faces: bool = True, plates: bool = True) -> tuple[Image.Image, int]:
    boxes = []
    if faces:
        boxes += face_boxes(img)
    if plates:
        boxes += plate_boxes(img)
    if not boxes:
        return img, 0
    return blur_boxes(img, boxes), len(boxes)
