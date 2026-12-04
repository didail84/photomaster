"""Plans de chantier : import (image ou PDF), photos et réserves épinglées dessus."""
from __future__ import annotations

import time
from pathlib import Path

from PIL import Image, ImageDraw

from .annotations import font

PLAN_MAX = 3200


def pdf_page_count(path: str) -> int:
    import pypdfium2 as pdfium  # type: ignore
    pdf = pdfium.PdfDocument(path)
    try:
        return len(pdf)
    finally:
        pdf.close()


def render_pdf_page(path: str, page: int = 0, max_side: int = PLAN_MAX) -> Image.Image:
    import pypdfium2 as pdfium  # type: ignore
    pdf = pdfium.PdfDocument(path)
    try:
        pg = pdf[page]
        w, h = pg.get_size()
        scale = max_side / max(w, h)
        img = pg.render(scale=scale).to_pil().convert("RGB")
        return img
    finally:
        pdf.close()


def import_plan(lib, chantier_id: int, file: str, name: str | None = None, page: int = 0) -> int:
    file = str(file)
    if file.lower().endswith(".pdf"):
        img = render_pdf_page(file, page)
    else:
        img = Image.open(file)
        img = img.convert("RGB")
        if max(img.size) > PLAN_MAX:
            img.thumbnail((PLAN_MAX, PLAN_MAX), Image.LANCZOS)
    db = lib.db
    pid = db.x("INSERT INTO plans(chantier_id, name, width, height, created_at) VALUES(?,?,?,?,?)",
               (chantier_id, name or Path(file).stem, img.size[0], img.size[1], time.time())).lastrowid
    dest = lib.dir / "plans" / f"{pid}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "PNG", optimize=True)
    db.x("UPDATE plans SET path=? WHERE id=?", (str(dest), pid))
    return pid


def delete_plan(lib, plan_id: int):
    p = lib.db.q1("SELECT path FROM plans WHERE id=?", (plan_id,))
    lib.db.x("DELETE FROM plans WHERE id=?", (plan_id,))
    lib.db.x("UPDATE reserves SET plan_id=NULL, x=NULL, y=NULL WHERE plan_id=?", (plan_id,))
    if p and p[0]:
        try:
            Path(p[0]).unlink()
        except OSError:
            pass


def set_pin(lib, plan_id: int, photo_id: int, x: float, y: float):
    lib.db.x("INSERT OR REPLACE INTO plan_pins(plan_id, photo_id, x, y) VALUES(?,?,?,?)", (plan_id, photo_id, x, y))


def remove_pin(lib, plan_id: int, photo_id: int):
    lib.db.x("DELETE FROM plan_pins WHERE plan_id=? AND photo_id=?", (plan_id, photo_id))


def pins(lib, plan_id: int):
    return lib.db.q("""SELECT pp.photo_id, pp.x, pp.y, p.taken_ts FROM plan_pins pp JOIN photos p ON p.id=pp.photo_id
                       WHERE pp.plan_id=? ORDER BY p.taken_ts""", (plan_id,))


def render_with_pins(lib, plan_id: int, numbers: dict[int, int] | None = None, show_reserves: bool = True,
                     only_photos: set | None = None) -> Image.Image:
    """Plan avec pastilles numérotées (bleu = photos, rouge = réserves ouvertes, vert = levées)."""
    plan = lib.db.q1("SELECT * FROM plans WHERE id=?", (plan_id,))
    img = Image.open(plan["path"]).convert("RGB")
    d = ImageDraw.Draw(img)
    W, H = img.size
    r = max(14, int(max(W, H) * 0.015))
    fnt = font(int(r * 1.2))
    for i, pin in enumerate(pins(lib, plan_id)):
        if only_photos is not None and pin["photo_id"] not in only_photos:
            continue
        n = (numbers or {}).get(pin["photo_id"], i + 1)
        x, y = pin["x"] * W, pin["y"] * H
        d.ellipse((x - r, y - r, x + r, y + r), fill=(25, 118, 210), outline="white", width=max(2, r // 5))
        d.text((x, y), str(n), font=fnt, fill="white", anchor="mm")
    if show_reserves:
        for rs in lib.db.q("SELECT * FROM reserves WHERE plan_id=? AND x IS NOT NULL", (plan_id,)):
            x, y = rs["x"] * W, rs["y"] * H
            col = (46, 125, 50) if rs["status"] == "levée" else (211, 47, 47)
            d.rounded_rectangle((x - r * 1.4, y - r, x + r * 1.4, y + r), radius=r // 2, fill=col, outline="white",
                                width=max(2, r // 5))
            d.text((x, y), f"R{rs['num']}", font=fnt, fill="white", anchor="mm")
    return img
