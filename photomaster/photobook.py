"""Livre photo prêt à imprimer (PDF) : couverture, mise en page automatique selon l'orientation des photos,
légendes facultatives (date, lieu), fond perdu de 3 mm en option pour les imprimeurs en ligne.
"""
from __future__ import annotations

import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import annotations, imaging

MM = 72 / 25.4
FORMATS = {"a4_paysage": (297, 210), "a4_portrait": (210, 297), "carre_21": (210, 210), "carre_30": (300, 300)}
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def _cover_crop(img: Image.Image, w: float, h: float) -> Image.Image:
    """Recadre l'image pour remplir exactement le cadre w×h (sans déformation)."""
    W, H = img.size
    target = w / h
    if W / H > target:
        nw = int(H * target)
        x = (W - nw) // 2
        return img.crop((x, 0, x + nw, H))
    nh = int(W / target)
    y = max(0, (H - nh) // 3)          # on garde plutôt le haut (visages)
    return img.crop((0, y, W, y + nh))


def _layouts(orients: list[str]) -> list[int]:
    """Découpe la suite de photos en pages de 1 à 4 photos (alternance pour un rendu vivant)."""
    pages, i, pattern = [], 0, [1, 2, 3, 4, 2, 3]
    k = 0
    while i < len(orients):
        n = min(pattern[k % len(pattern)], len(orients) - i)
        pages.append(n)
        i += n
        k += 1
    return pages


def _frames(n: int, W: float, H: float, m: float, g: float, orients: list[str]) -> list[tuple]:
    """Cadres (x, y, w, h) en points, origine en bas à gauche."""
    iw, ih = W - 2 * m, H - 2 * m
    if n == 1:
        return [(m, m, iw, ih)]
    if n == 2:
        if all(o == "L" for o in orients) and H > W * 0.9:
            h = (ih - g) / 2
            return [(m, m + h + g, iw, h), (m, m, iw, h)]
        w = (iw - g) / 2
        return [(m, m, w, ih), (m + w + g, m, w, ih)]
    if n == 3:
        w1 = iw * 0.62
        w2 = iw - w1 - g
        h = (ih - g) / 2
        return [(m, m, w1, ih), (m + w1 + g, m + h + g, w2, h), (m + w1 + g, m, w2, h)]
    w = (iw - g) / 2
    h = (ih - g) / 2
    return [(m, m + h + g, w, h), (m + w + g, m + h + g, w, h), (m, m, w, h), (m + w + g, m, w, h)]


def build(lib, ids: list[int], dest, title: str, subtitle: str = "", fmt: str = "a4_paysage", bleed: bool = False,
          captions: bool = True, progress=lambda *a: None, cancel=lambda: False) -> Path:
    from reportlab.lib import colors
    from reportlab.pdfgen import canvas as rl_canvas
    db = lib.db
    rows = [db.photo(i) for i in ids]
    rows = [r for r in rows if r is not None and r["media_type"] == "photo"]
    rows.sort(key=lambda r: r["taken_ts"] or 0)
    if not rows:
        raise ValueError("Aucune photo.")
    wmm, hmm = FORMATS.get(fmt, FORMATS["a4_paysage"])
    b = 3 * MM if bleed else 0
    W, H = wmm * MM + 2 * b, hmm * MM + 2 * b
    tmp = Path(tempfile.mkdtemp(prefix="pm_livre_"))
    c = rl_canvas.Canvas(str(dest), pagesize=(W, H))
    c.setTitle(title)
    c.setAuthor("PhotoMaster")

    def place(row, x, y, w, h, n_tag):
        try:
            img = imaging.open_image(annotations.best_path(lib, row["id"], prefer_annotated=False), max_side=3000)
        except Exception:
            return
        img = _cover_crop(img, w, h)
        target_px = int(max(w, h) / 72 * 220)          # ≈ 220 dpi
        if max(img.size) > target_px:
            img.thumbnail((target_px, target_px), Image.LANCZOS)
        fp = tmp / f"{n_tag}.jpg"
        img.save(fp, "JPEG", quality=90)
        c.drawImage(str(fp), x, y, width=w, height=h)

    def caption(row, x, y, w):
        parts = []
        if row["taken_at"]:
            d = datetime.fromisoformat(row["taken_at"])
            parts.append(f"{d.day} {MOIS[d.month - 1]} {d.year}")
        if row["place_poi"] or row["place_city"]:
            parts.append(row["place_poi"] or row["place_city"])
        if row["note"]:
            parts.append(row["note"][:80])
        if parts:
            txt = " · ".join(parts)
            c.setFont("Helvetica", 7.5)
            tw = c.stringWidth(txt, "Helvetica", 7.5)
            c.setFillColor(colors.Color(0, 0, 0, alpha=0.45))
            c.roundRect(x + 6, y + 6, tw + 10, 13, 3, stroke=0, fill=1)
            c.setFillColor(colors.white)
            c.drawString(x + 11, y + 10, txt)

    # couverture : la plus belle photo en pleine page
    best = max(rows, key=lambda r: ((r["favorite"] or 0), (r["rating"] or 0), r["quality_score"] or 0))
    place(best, 0, 0, W, H, "cover")
    c.setFillColor(colors.Color(0, 0, 0, alpha=0.45))
    c.rect(0, H * 0.08, W, H * 0.2, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", min(40, W / 16))
    c.drawCentredString(W / 2, H * 0.08 + H * 0.11, title)
    if subtitle:
        c.setFont("Helvetica", min(16, W / 40))
        c.drawCentredString(W / 2, H * 0.08 + H * 0.045, subtitle)
    c.showPage()

    m, g = b + 12 * MM, 4 * MM
    orients = ["P" if (r["height"] or 0) > (r["width"] or 0) else "L" for r in rows]
    i, n_img = 0, 0
    pages = _layouts(orients)
    for pi, n in enumerate(pages):
        if cancel():
            break
        group = rows[i:i + n]
        frames = _frames(n, W, H, m, g, orients[i:i + n])
        if n == 1:
            frames = [(0, 0, W, H)] if pi % 3 == 0 else frames
        for row, (x, y, w, h) in zip(group, frames):
            n_img += 1
            place(row, x, y, w, h, f"p{n_img}")
            if captions:
                caption(row, x, y, w)
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.grey)
        if frames[0] != (0, 0, W, H):
            c.drawCentredString(W / 2, b + 4 * MM, str(pi + 2))
        c.showPage()
        i += n
        progress("Mise en page du livre photo", i, len(rows))
    c.save()
    shutil.rmtree(tmp, ignore_errors=True)
    return Path(dest)
