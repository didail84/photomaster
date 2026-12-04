"""Annotations dessinées sur les photos : flèches, formes, texte, cotes, dessin libre.

Les formes sont stockées en coordonnées relatives (0..1) dans la base ; une copie annotée
est rendue dans <bibliothèque>/annotated/. L'original n'est jamais modifié.
Les rapports, galeries et exports utilisent la version annotée quand elle existe.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import imaging

COLORS = ["#e53935", "#fdd835", "#43a047", "#1e88e5", "#ffffff", "#000000", "#fb8c00", "#8e24aa"]
_FONT_CANDIDATES = ["DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "arialbd.ttf", "arial.ttf", "Arial Bold.ttf",
                    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
                    "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def font(size: int):
    for f in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def annotated_path(lib, pid: int) -> Path:
    return lib.dir / "annotated" / f"{pid // 1000:04d}" / f"{pid}.jpg"


def load(lib, pid: int) -> list[dict]:
    r = lib.db.q1("SELECT shapes FROM annotations WHERE photo_id=?", (pid,))
    if not r or not r[0]:
        return []
    try:
        return json.loads(r[0])
    except ValueError:
        return []


def has(lib, pid: int) -> bool:
    return lib.db.q1("SELECT 1 FROM annotations WHERE photo_id=?", (pid,)) is not None


def best_path(lib, pid: int, prefer_annotated: bool = True) -> str:
    if prefer_annotated:
        ap = annotated_path(lib, pid)
        if ap.exists():
            return str(ap)
    p = lib.db.photo(pid)
    if p and p["media_type"] == "video":
        return str(lib.thumb_path(pid))
    return lib.real_path(p["path"]) if hasattr(lib, "real_path") else p["path"]


# ----------------------------------------------------------------------------- dessin
def _hex(c, alpha=255):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (alpha,)


def _arrow_head(d, a, b, size, color):
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    p1 = (b[0] - size * math.cos(ang - 0.45), b[1] - size * math.sin(ang - 0.45))
    p2 = (b[0] - size * math.cos(ang + 0.45), b[1] - size * math.sin(ang + 0.45))
    d.polygon([b, p1, p2], fill=color)


def _label(d, xy, text, fnt, color, anchor="mm", box=True):
    if not text:
        return
    bbox = d.textbbox(xy, text, font=fnt, anchor=anchor)
    if box:
        pad = max(3, (bbox[3] - bbox[1]) // 5)
        bg = (255, 255, 255, 215) if sum(color[:3]) < 600 else (0, 0, 0, 180)
        d.rounded_rectangle((bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad), radius=pad, fill=bg)
    d.text(xy, text, font=fnt, fill=color, anchor=anchor)


def fmt_len(m: float) -> str:
    if m < 1:
        return f"{m * 100:.0f} cm".replace(".", ",")
    return f"{m:.2f} m".replace(".", ",")


def scale_m_per_px(shapes: list[dict], W: int, H: int) -> float | None:
    """Échelle donnée par la longueur de référence (étalon) tracée sur la photo."""
    for sh in shapes:
        if sh.get("type") == "ref" and len(sh.get("pts", [])) >= 2 and sh.get("length"):
            (x0, y0), (x1, y1) = sh["pts"][0], sh["pts"][-1]
            px = math.hypot((x1 - x0) * W, (y1 - y0) * H)
            if px > 0:
                return float(sh["length"]) / px
    return None


def measure_text(sh: dict, shapes: list[dict], W: int, H: int) -> str:
    if sh.get("type") == "ref":
        return f"Réf. {fmt_len(float(sh.get('length') or 0))}"
    k = scale_m_per_px(shapes, W, H)
    if not k:
        return "? (tracez d'abord une longueur de référence)"
    (x0, y0), (x1, y1) = sh["pts"][0], sh["pts"][-1]
    return "≈ " + fmt_len(math.hypot((x1 - x0) * W, (y1 - y0) * H) * k)


def render(img: Image.Image, shapes: list[dict]) -> Image.Image:
    """Dessine les formes sur une copie de l'image (anticrénelage par sur-échantillonnage)."""
    base = img.convert("RGBA")
    W, H = base.size
    # zones floutées (avant le dessin des formes)
    blurs = [sh for sh in shapes if sh.get("type") == "blur" and len(sh.get("pts", [])) >= 2]
    if blurs:
        from .privacy import blur_boxes
        boxes = []
        for sh in blurs:
            (x0, y0), (x1, y1) = sh["pts"][0], sh["pts"][-1]
            boxes.append((min(x0, x1) * W, min(y0, y1) * H, abs(x1 - x0) * W, abs(y1 - y0) * H))
        base = blur_boxes(base.convert("RGB"), boxes).convert("RGBA")
    shapes = [dict(sh, type="cote", text=measure_text(sh, shapes, W, H),
                   color=sh.get("color", "#00e5ff" if sh.get("type") == "ref" else "#fdd835"))
              if sh.get("type") in ("ref", "measure") else sh for sh in shapes if sh.get("type") != "blur"]
    ss = 2 if max(W, H) <= 3200 else 1
    ov = Image.new("RGBA", (W * ss, H * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    ref = max(W, H) * ss
    for sh in shapes:
        col = _hex(sh.get("color", "#e53935"))
        lw = max(2, int(sh.get("width", 0.005) * ref))
        pts = [(x * W * ss, y * H * ss) for x, y in sh.get("pts", [])]
        t = sh.get("type")
        fsize = max(12, int(sh.get("size", 0.028) * ref))
        fnt = font(fsize)
        if t in ("line", "arrow", "cote") and len(pts) >= 2:
            a, b = pts[0], pts[-1]
            d.line([a, b], fill=col, width=lw)
            head = lw * 4.5
            if t == "arrow":
                _arrow_head(d, a, b, head, col)
            elif t == "cote":
                _arrow_head(d, a, b, head, col)
                _arrow_head(d, b, a, head, col)
                ang = math.atan2(b[1] - a[1], b[0] - a[0]) + math.pi / 2
                tick = head * 1.4
                for p in (a, b):
                    d.line([(p[0] - tick * math.cos(ang), p[1] - tick * math.sin(ang)),
                            (p[0] + tick * math.cos(ang), p[1] + tick * math.sin(ang))], fill=col, width=max(2, lw // 2 + 1))
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                off = fsize * 0.9
                _label(d, (mid[0] + off * math.cos(ang) * -1, mid[1] + off * math.sin(ang) * -1),
                       sh.get("text", ""), fnt, col)
        elif t == "rect" and len(pts) >= 2:
            (x0, y0), (x1, y1) = pts[0], pts[-1]
            d.rectangle((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), outline=col, width=lw)
        elif t == "ellipse" and len(pts) >= 2:
            (x0, y0), (x1, y1) = pts[0], pts[-1]
            d.ellipse((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), outline=col, width=lw)
        elif t == "free" and len(pts) >= 2:
            d.line(pts, fill=col, width=lw, joint="curve")
            r = lw / 2
            for p in (pts[0], pts[-1]):
                d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=col)
        elif t == "text" and pts:
            _label(d, pts[0], sh.get("text", ""), fnt, col, anchor="lm")
        elif t == "number" and pts:
            r = fsize * 0.75
            x, y = pts[0]
            d.ellipse((x - r, y - r, x + r, y + r), fill=col, outline=(255, 255, 255, 255), width=max(2, lw // 2))
            fg = (0, 0, 0, 255) if sum(col[:3]) > 600 else (255, 255, 255, 255)
            d.text((x, y), sh.get("text", "1"), font=fnt, fill=fg, anchor="mm")
    if ss > 1:
        ov = ov.resize((W, H), Image.LANCZOS)
    return Image.alpha_composite(base, ov).convert("RGB")


def save(lib, pid: int, shapes: list[dict]) -> Path | None:
    db = lib.db
    ap = annotated_path(lib, pid)
    if not shapes:
        db.x("DELETE FROM annotations WHERE photo_id=?", (pid,))
        if ap.exists():
            ap.unlink()
        return None
    db.x("INSERT OR REPLACE INTO annotations(photo_id, shapes, updated_at) VALUES(?,?,?)",
         (pid, json.dumps(shapes, ensure_ascii=False), time.time()))
    src = best_path(lib, pid, prefer_annotated=False)
    img = imaging.open_image(src, max_side=3000)
    out = render(img, shapes)
    ap.parent.mkdir(parents=True, exist_ok=True)
    out.save(ap, "JPEG", quality=90)
    return ap
