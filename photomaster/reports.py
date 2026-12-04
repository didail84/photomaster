"""Rapports PDF personnalisés : visite de chantier, PV de réception avec réserves,
dossier photo de fin de chantier, et book de références.

Toutes les pages portent l'identité de l'entreprise (logo, nom, adresse, couleur).
Les photos annotées sont utilisées quand elles existent, et un tampon « date · GPS · chantier »
peut être incrusté sur chaque photo (sur une copie, jamais sur l'original).
"""
from __future__ import annotations

import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from . import annotations, imaging, plans, reserves as reserves_mod
from .annotations import font

TEMPLATES = {
    "visite": "Rapport de visite de chantier",
    "reception": "Procès-verbal de réception — réserves",
    "doe": "Dossier photo de fin de chantier",
}
PHASE_ORDER = ["Avant", "Pendant", "Après", "Réserve", "Remarque", None]


def _esc(s) -> str:
    return (str(s or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fmt_date(s: str | None) -> str:
    if not s:
        return "—"
    try:
        return datetime.fromisoformat(s[:19]).strftime("%d/%m/%Y")
    except ValueError:
        return s


def stamp_image(img: Image.Image, text: str) -> Image.Image:
    """Bandeau d'horodatage en bas de l'image (copie)."""
    img = img.convert("RGB").copy()
    W, H = img.size
    fs = max(14, int(W * 0.022))
    fnt = font(fs)
    d = ImageDraw.Draw(img, "RGBA")
    bbox = d.textbbox((0, 0), text, font=fnt)
    th = bbox[3] - bbox[1]
    pad = int(fs * 0.45)
    d.rectangle((0, H - th - 2 * pad, W, H), fill=(0, 0, 0, 150))
    d.text((pad, H - th - pad - bbox[1]), text, font=fnt, fill=(255, 255, 255, 255))
    return img


def stamp_text(p, chantier_name: str | None = None) -> str:
    parts = []
    if p["taken_at"]:
        parts.append(datetime.fromisoformat(p["taken_at"]).strftime("%d/%m/%Y %H:%M"))
    if p["lat"] is not None:
        est = " (est.)" if p["geo_source"] in ("voisine", "gpx") else ""
        parts.append(f"{p['lat']:.5f}, {p['lon']:.5f}{est}")
    if chantier_name:
        parts.append(chantier_name)
    return "  ·  ".join(parts)


class _Builder:
    """Outils communs : styles, entête / pied de page, images temporaires."""

    def __init__(self, lib, company: dict | None, title: str, anonymize: bool = False, use_edits: bool = False):
        from reportlab.lib import colors
        self.anonymize = anonymize
        self.use_edits = use_edits
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        self.lib = lib
        self.company = company or {}
        self.title = title
        self.tmp = Path(tempfile.mkdtemp(prefix="pm_pdf_"))
        self.n = 0
        col = self.company.get("report_color") or "#1f4e3d"
        try:
            self.color = colors.HexColor(col)
        except Exception:
            self.color = colors.HexColor("#1f4e3d")
        ss = getSampleStyleSheet()
        self.st = {
            "kicker": ParagraphStyle("k", parent=ss["Normal"], fontSize=10, textColor=colors.grey),
            "h1": ParagraphStyle("h1", parent=ss["Title"], fontSize=22, leading=26, alignment=0, spaceAfter=6,
                                 textColor=self.color),
            "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontSize=14, textColor=self.color, spaceBefore=10,
                                 spaceAfter=4),
            "h3": ParagraphStyle("h3", parent=ss["Heading3"], fontSize=11.5, spaceBefore=6, spaceAfter=2),
            "n": ss["Normal"],
            "sm": ParagraphStyle("sm", parent=ss["Normal"], fontSize=9, leading=11),
            "cap": ParagraphStyle("cap", parent=ss["Normal"], fontSize=9, leading=11.5),
            "tiny": ParagraphStyle("tiny", parent=ss["Normal"], fontSize=7, leading=8.5, textColor=colors.grey),
        }

    # --- images -------------------------------------------------------------------------------
    def photo_file(self, pid: int, stamp: bool, chantier_name=None, max_side=1600) -> tuple[str, int, int] | None:
        p = self.lib.db.photo(pid)
        if p is None:
            return None
        try:
            img = imaging.open_image(annotations.best_path(self.lib, pid), max_side=max_side)
        except Exception:
            try:
                img = Image.open(self.lib.thumb_path(pid)).convert("RGB")
            except Exception:
                return None
        if self.use_edits:
            from . import edits
            ep = edits.edited_path(self.lib, pid)
            if ep.exists():
                img = imaging.open_image(ep, max_side=max_side)
        if self.anonymize:
            from .privacy import anonymize
            img, _ = anonymize(img)
        if stamp:
            img = stamp_image(img, stamp_text(p, chantier_name))
        self.n += 1
        fp = self.tmp / f"i{self.n}.jpg"
        img.save(fp, "JPEG", quality=84)
        return str(fp), img.size[0], img.size[1]

    def pil_file(self, img: Image.Image, fmt="JPEG") -> str:
        self.n += 1
        fp = self.tmp / f"x{self.n}.{'jpg' if fmt == 'JPEG' else 'png'}"
        img.convert("RGB").save(fp, fmt, quality=86) if fmt == "JPEG" else img.save(fp, fmt)
        return str(fp)

    def rl_image(self, path_w_h, max_w, max_h):
        from reportlab.platypus import Image as RLImage
        path, w, h = path_w_h
        s = min(max_w / w, max_h / h)
        return RLImage(path, width=w * s, height=h * s)

    # --- mise en page ---------------------------------------------------------------------------
    def info_table(self, rows, col1=4.2):
        from reportlab.lib import colors
        from reportlab.lib.units import cm
        from reportlab.platypus import Paragraph, Table, TableStyle
        rows = [(a, b) for a, b in rows if b not in (None, "", "—") or a in ("Client", "Période")]
        t = Table([[Paragraph(f"<b>{a}</b>", self.st["sm"]), Paragraph(_esc(b) if b else "—", self.st["sm"])]
                   for a, b in rows], colWidths=[col1 * cm, (17 - col1) * cm])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
                               ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0f4f2")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    def page_deco(self, canvas, doc):
        from reportlab.lib import colors
        from reportlab.lib.units import cm
        canvas.saveState()
        W, H = doc.pagesize
        logo = self.company.get("company_logo")
        x = 2 * cm
        if logo and Path(logo).exists():
            try:
                im = Image.open(logo)
                ratio = im.size[0] / im.size[1]
                h = 1.1 * cm
                canvas.drawImage(logo, x, H - 1.55 * cm, width=h * ratio, height=h, mask="auto")
                x += h * ratio + 0.4 * cm
            except Exception:
                pass
        canvas.setFont("Helvetica-Bold", 9.5)
        canvas.setFillColor(self.color)
        if self.company.get("company_name"):
            canvas.drawString(x, H - 0.95 * cm, self.company["company_name"])
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.grey)
        info = " · ".join(v for v in (self.company.get("company_address"), self.company.get("company_contact")) if v)
        if info:
            canvas.drawString(x, H - 1.35 * cm, info[:120])
        canvas.drawRightString(W - 2 * cm, H - 0.95 * cm, self.title[:90])
        canvas.setStrokeColor(self.color)
        canvas.setLineWidth(1.2)
        canvas.line(2 * cm, H - 1.7 * cm, W - 2 * cm, H - 1.7 * cm)
        canvas.setFont("Helvetica", 8)
        foot = f"Généré par PhotoMaster le {datetime.now():%d/%m/%Y}"
        if self.company.get("report_author"):
            foot += f" — {self.company['report_author']}"
        canvas.drawString(2 * cm, 1.2 * cm, foot)
        canvas.drawRightString(W - 2 * cm, 1.2 * cm, f"Page {doc.page}")
        canvas.restoreState()

    def build(self, dest, story):
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import cm
        from reportlab.platypus import SimpleDocTemplate
        doc = SimpleDocTemplate(str(dest), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                                topMargin=2.3 * cm, bottomMargin=2 * cm, title=self.title,
                                author=self.company.get("company_name") or "PhotoMaster")
        try:
            doc.build(story, onFirstPage=self.page_deco, onLaterPages=self.page_deco)
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)
        return Path(dest)

    # --- blocs photos ---------------------------------------------------------------------------
    def caption(self, p, number=None, extra_tags=True):
        lines = []
        head = f"<b>{number}.</b> " if number is not None else ""
        if p["taken_at"]:
            head += datetime.fromisoformat(p["taken_at"]).strftime("%d/%m/%Y %H:%M")
        if p["phase"]:
            head += f" — <b>{_esc(p['phase'])}</b>"
        lines.append(head)
        if p["note"]:
            lines.append(_esc(p["note"]).replace("\n", "<br/>"))
        if extra_tags:
            tags = ", ".join(t["name"] for t in self.lib.db.photo_tags(p["id"]))
            if tags:
                lines.append(f"<font color='#666666'>{_esc(tags)}</font>")
        lines.append(f"<font color='#999999' size='7'>{_esc(p['filename'])}</font>")
        return "<br/>".join(lines)

    def photo_blocks(self, ids, per_page, stamp, chantier_name=None, numbers=None):
        """Photos avec légende : 1 ou 2 par page en pleine largeur, 4 ou 6 en grille."""
        from reportlab.lib.units import cm
        from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle
        db = self.lib.db
        out = []
        if per_page in (1, 2):
            max_w, max_h = 17 * cm, (23.0 * cm / per_page) - 2.4 * cm
            for i, pid in enumerate(ids):
                p = db.photo(pid)
                f = self.photo_file(pid, stamp, chantier_name, max_side=2000 if per_page == 1 else 1600)
                if not f or p is None:
                    continue
                n = (numbers or {}).get(pid, i + 1)
                out.append(KeepTogether([self.rl_image(f, max_w, max_h), Spacer(1, 3),
                                         Paragraph(self.caption(p, n), self.st["cap"]), Spacer(1, 12)]))
            return out
        cols = 2
        rows_per_page = per_page // cols
        cell_w, cell_h = 8.3 * cm, (22.5 * cm / rows_per_page) - 2.3 * cm
        cells = []
        for i, pid in enumerate(ids):
            p = db.photo(pid)
            f = self.photo_file(pid, stamp, chantier_name, max_side=1100)
            if not f or p is None:
                continue
            n = (numbers or {}).get(pid, i + 1)
            cells.append([self.rl_image(f, cell_w, cell_h), Spacer(1, 2),
                          Paragraph(self.caption(p, n, extra_tags=False), self.st["cap"])])
        for r in range(0, len(cells), cols):
            row = cells[r:r + cols] + [""] * (cols - len(cells[r:r + cols]))
            t = Table([row], colWidths=[8.5 * cm] * cols)
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
            out.append(t)
        return out

    def plans_section(self, chantier_id, photo_ids, numbers):
        from reportlab.lib.units import cm
        from reportlab.platypus import KeepTogether, Paragraph, Spacer
        out = []
        for pl in self.lib.db.q("SELECT * FROM plans WHERE chantier_id=? ORDER BY id", (chantier_id,)):
            try:
                img = plans.render_with_pins(self.lib, pl["id"], numbers, show_reserves=True,
                                             only_photos=set(photo_ids))
            except Exception:
                continue
            img.thumbnail((2400, 2400))
            fp = self.pil_file(img)
            out.append(KeepTogether([Paragraph(f"Plan : {_esc(pl['name'])}", self.st["h3"]),
                                     self.rl_image((fp, img.size[0], img.size[1]), 17 * cm, 20 * cm),
                                     Spacer(1, 6)]))
        return out


_DJV = None


def _dejavu() -> bool:
    """Police avec les symboles ✔ ✘ (DejaVu fournie avec matplotlib/reportlab si présente)."""
    global _DJV
    if _DJV is not None:
        return _DJV
    _DJV = False
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from .annotations import _FONT_CANDIDATES
        from PIL import ImageFont
        for f in ["DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/seguisym.ttf",
                  "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "C:/Windows/Fonts/arialuni.ttf"]:
            try:
                path = ImageFont.truetype(f, 10).path
                pdfmetrics.registerFont(TTFont("DejaVu", path))
                _DJV = True
                break
            except Exception:
                continue
    except Exception:
        pass
    return _DJV


def _company_from(app_settings) -> dict:
    if app_settings is None:
        return {}
    keys = ("company_name", "company_address", "company_contact", "company_logo", "report_color", "report_author",
            "map_source", "map_cadastre")
    return {k: app_settings.get(k) for k in keys}


# =============================================================================== rapport chantier
def build_report(lib, chantier_id: int, dest, template: str = "visite", per_page: int = 2,
                 photo_ids: list[int] | None = None, stamp: bool = True, include_map: bool = True,
                 include_plans: bool = True, company: dict | None = None, visit_notes: str = "",
                 anonymize: bool = False, include_checklist: bool = True) -> Path:
    from reportlab.platypus import PageBreak, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from .chantiers import static_map

    db = lib.db
    c = db.q1("SELECT * FROM chantiers WHERE id=?", (chantier_id,))
    if c is None:
        raise ValueError("Chantier introuvable")
    title = TEMPLATES.get(template, "Rapport")
    B = _Builder(lib, company, f"{title} — {c['name']}", anonymize=anonymize)
    st = B.st
    if photo_ids:
        marks = ",".join("?" * len(photo_ids))
        ids = [r[0] for r in db.q(f"SELECT id FROM photos WHERE id IN ({marks}) ORDER BY taken_ts", photo_ids)]
    else:
        ids = [r[0] for r in db.q("""SELECT id FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0
                                     ORDER BY taken_ts""", (chantier_id,))]
    numbers = {pid: i + 1 for i, pid in enumerate(ids)}

    story = [Paragraph(title, st["kicker"]), Paragraph(_esc(c["name"]), st["h1"])]
    periode = " → ".join(_fmt_date(x) for x in (c["start_date"], c["end_date"]) if x) or "—"
    info = [("Client", c["client"]), ("Maître d'ouvrage", c["maitre_ouvrage"]), ("Maître d'œuvre", c["maitre_oeuvre"]),
            ("Adresse", ", ".join(x for x in (c["address"], c["city"]) if x)), ("Période", periode),
            ("Ouvrage", c["ouvrage"]), ("Matériaux", c["materiaux"]), ("Référence", c["reference"]),
            ("Photos", str(len(ids)))]
    if template == "reception":
        info.insert(5, ("Date de réception", _fmt_date(c["reception_date"]) if c["reception_date"] else
                        datetime.now().strftime("%d/%m/%Y")))
    if template == "visite":
        info.insert(5, ("Date de la visite", datetime.now().strftime("%d/%m/%Y")))
    if c["lat"] is not None:
        info.append(("Coordonnées GPS", f"{c['lat']:.5f}, {c['lon']:.5f}"))
    story += [Spacer(1, 4), B.info_table(info)]
    if c["description"]:
        story += [Spacer(1, 8), Paragraph(_esc(c["description"]).replace("\n", "<br/>"), st["n"])]
    if visit_notes:
        story += [Paragraph("Observations", st["h2"]), Paragraph(_esc(visit_notes).replace("\n", "<br/>"), st["n"])]

    # réserves (résumé)
    rs = reserves_mod.for_chantier(lib, chantier_id)
    if rs and template in ("visite", "reception"):
        story.append(Paragraph("Réserves", st["h2"]))
        hdr = ["N°", "Réserve", "Localisation", "Responsable", "Échéance", "Statut"]
        data = [hdr] + [[f"R{r['num']}", Paragraph(_esc(r["title"]), st["sm"]), Paragraph(_esc(r["location"]), st["sm"]),
                         Paragraph(_esc(r["responsable"]), st["sm"]), _fmt_date(r["due_date"]),
                         Paragraph(("Levée le " + _fmt_date(r["lifted_date"])) if r["status"] == "levée" else "Ouverte",
                                   st["sm"])]
                        for r in rs]
        t = Table(data, colWidths=[1.1 * cm, 5.4 * cm, 3.2 * cm, 3 * cm, 2 * cm, 2.3 * cm], repeatRows=1)
        style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")),
                 ("BACKGROUND", (0, 0), (-1, 0), B.color), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                 ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("VALIGN", (0, 0), (-1, -1), "TOP")]
        for i, r in enumerate(rs, start=1):
            style.append(("BACKGROUND", (5, i), (5, i),
                          colors.HexColor("#e8f5e9") if r["status"] == "levée" else colors.HexColor("#ffebee")))
        t.setStyle(TableStyle(style))
        n_open = sum(1 for r in rs if r["status"] != "levée")
        story += [t, Spacer(1, 4), Paragraph(f"{len(rs)} réserve(s), dont {n_open} ouverte(s).", st["sm"])]

    # photos obligatoires
    from . import checklists
    its = checklists.items(lib, chantier_id)
    if include_checklist and its and template in ("visite", "reception", "doe"):
        done, total = checklists.completion(lib, chantier_id)
        story.append(Paragraph(f"Photos obligatoires — {done}/{total}", st["h2"]))
        sym = ("✔", "✘") if _dejavu() else ("oui", "non")
        data = [["", "Étape", "Phase", "Photo(s)"]]
        for it in its:
            ph = checklists.item_photos(lib, it["id"])
            nums = ", ".join(str(numbers[p]) for p in ph if p in numbers) or ("—" if not ph else "hors rapport")
            data.append([sym[0] if ph else sym[1], Paragraph(_esc(it["title"]), st["sm"]), it["phase"] or "", nums])
        t = Table(data, colWidths=[1.0 * cm, 9.8 * cm, 2.4 * cm, 3.8 * cm], repeatRows=1)
        stl = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
               ("BACKGROUND", (0, 0), (-1, 0), B.color), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
               ("FONTNAME", (0, 1), (0, -1), "DejaVu" if _dejavu() else "Helvetica")]
        for i, it in enumerate(its, start=1):
            ok = bool(checklists.item_photos(lib, it["id"]))
            stl.append(("TEXTCOLOR", (0, i), (0, i), colors.HexColor("#2e7d32") if ok else colors.HexColor("#c62828")))
        t.setStyle(TableStyle(stl))
        story.append(t)
        if done < total and template in ("reception", "doe"):
            story.append(Paragraph(f"<font color='#c62828'>Attention : {total - done} photo(s) obligatoire(s) "
                                   "manquante(s).</font>", st["sm"]))

    # plan de situation
    lat, lon = c["lat"], c["lon"]
    if lat is None:
        r = db.q1(f"SELECT lat, lon FROM photos WHERE chantier_id=? AND lat IS NOT NULL LIMIT 1", (chantier_id,))
        if r:
            lat, lon = r[0], r[1]
    if include_map and lat is not None and template != "reception":
        m = static_map(lat, lon, source=(company or {}).get("map_source") or "osm",
                       cadastre=bool((company or {}).get("map_cadastre")), radius_m=c["radius_m"])
        story.append(Paragraph("Plan de situation", st["h2"]))
        if m is not None:
            fp = B.pil_file(m)
            story.append(B.rl_image((fp, m.size[0], m.size[1]), 17 * cm, 9 * cm))
        else:
            story.append(Paragraph(f"Carte indisponible hors connexion — position : {lat:.5f}, {lon:.5f}", st["sm"]))

    if include_plans:
        pl = B.plans_section(chantier_id, ids, numbers)
        if pl:
            story += [PageBreak(), Paragraph("Plans", st["h2"])] + pl

    # --- corps selon le modèle
    if template == "reception":
        for r in rs:
            story += [PageBreak() if r is rs[0] else Spacer(1, 14),
                      Paragraph(f"R{r['num']} — {_esc(r['title'])}", st["h2"])]
            det = [("Localisation", r["location"]), ("Responsable", r["responsable"]),
                   ("Constatée le", _fmt_date(r["created_date"])), ("Échéance", _fmt_date(r["due_date"]) if r["due_date"] else None),
                   ("Statut", ("Levée le " + _fmt_date(r["lifted_date"])) if r["status"] == "levée" else "Ouverte")]
            story.append(B.info_table(det, 3.5))
            if r["description"]:
                story.append(Paragraph(_esc(r["description"]).replace("\n", "<br/>"), st["sm"]))
            before = reserves_mod.photos(lib, r["id"], "constat")
            after = reserves_mod.photos(lib, r["id"], "levee")
            if before or after:
                cells = []
                for label, lst in (("Constat", before[:1]), ("Après reprise", after[:1])):
                    if lst:
                        f = B.photo_file(lst[0], stamp, c["name"], max_side=1100)
                        cells.append([Paragraph(f"<b>{label}</b>", st["sm"]), B.rl_image(f, 8.2 * cm, 7 * cm)] if f else [""])
                    else:
                        cells.append([Paragraph(f"<b>{label}</b><br/><i>pas de photo</i>", st["sm"])])
                t = Table([cells], colWidths=[8.5 * cm, 8.5 * cm])
                t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
                story += [Spacer(1, 4), t]
                extra = before[1:] + after[1:]
                if extra:
                    story += B.photo_blocks(extra, 4, stamp, c["name"])
        # signatures
        story += [Spacer(1, 18), Paragraph("Signatures", st["h2"])]
        sig = Table([["Le maître d'ouvrage", "Le maître d'œuvre", "L'entreprise"], ["\n\n\n\n", "", ""]],
                    colWidths=[5.6 * cm] * 3, rowHeights=[0.7 * cm, 3 * cm])
        sig.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9),
                                 ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0f4f2"))]))
        story.append(sig)
    elif template == "doe":
        story.append(PageBreak())
        by_phase: dict = {}
        for pid in ids:
            by_phase.setdefault(db.scalar("SELECT phase FROM photos WHERE id=?", (pid,)), []).append(pid)
        for ph in PHASE_ORDER:
            lst = by_phase.get(ph)
            if not lst:
                continue
            story.append(Paragraph(ph or "Autres photos", st["h2"]))
            story += B.photo_blocks(lst, per_page, stamp, c["name"], numbers)
    else:  # visite
        story += [PageBreak(), Paragraph("Photos", st["h2"])]
        story += B.photo_blocks(ids, per_page, stamp, c["name"], numbers)
    return B.build(dest, story)


# =============================================================================== book de références
def pick_best(lib, chantier_id: int, n: int = 4) -> list[int]:
    """Meilleures photos : favoris et notes d'abord, puis note de qualité ; phase « Après » privilégiée."""
    rows = lib.db.q("""SELECT id FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0 AND media_type='photo'
                       ORDER BY favorite DESC, rating DESC, (phase='Après') DESC, COALESCE(quality_score, 0) DESC,
                       taken_ts DESC LIMIT ?""", (chantier_id, n))
    return [r[0] for r in rows]


def build_book(lib, chantier_ids: list[int], dest, company: dict | None = None, title: str = "Nos références",
               subtitle: str = "", photos_per_ref: int = 4, anonymize: bool = True, use_edits: bool = True) -> Path:
    from reportlab.lib.units import cm
    from reportlab.platypus import PageBreak, Paragraph, Spacer, Table, TableStyle
    B = _Builder(lib, company, title, anonymize=anonymize, use_edits=use_edits)
    st = B.st
    db = lib.db
    rows = [db.q1("SELECT * FROM chantiers WHERE id=?", (cid,)) for cid in chantier_ids]
    rows = [r for r in rows if r is not None]
    rows.sort(key=lambda r: (r["end_date"] or r["start_date"] or ""), reverse=True)

    # couverture
    story = [Spacer(1, 3 * cm), Paragraph(_esc(title), st["h1"])]
    if subtitle:
        story.append(Paragraph(_esc(subtitle), st["n"]))
    if (company or {}).get("company_name"):
        story += [Spacer(1, 10), Paragraph(_esc(company["company_name"]), st["h3"])]
    covers = [pick_best(lib, r["id"], 1) for r in rows[:6]]
    thumbs = []
    for lst in covers:
        if lst:
            f = B.photo_file(lst[0], False, max_side=900)
            if f:
                thumbs.append(B.rl_image(f, 5.4 * cm, 4 * cm))
    if thumbs:
        grid = [thumbs[i:i + 3] + [""] * (3 - len(thumbs[i:i + 3])) for i in range(0, len(thumbs), 3)]
        t = Table(grid, colWidths=[5.7 * cm] * 3)
        t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
        story += [Spacer(1, 1.2 * cm), t]
    # sommaire
    story += [Spacer(1, 1 * cm), Paragraph("Sommaire", st["h2"])]
    for i, r in enumerate(rows, start=1):
        year = (r["end_date"] or r["start_date"] or "")[:4]
        story.append(Paragraph(f"{i}. <b>{_esc(r['name'])}</b> — {_esc(r['ouvrage'] or '')} "
                               f"{_esc(r['city'] or '')} {year}", st["sm"]))

    for r in rows:
        story.append(PageBreak())
        year = (r["end_date"] or r["start_date"] or "")[:4]
        story += [Paragraph(" · ".join(x for x in (r["ouvrage"], year) if x), st["kicker"]),
                  Paragraph(_esc(r["name"]), st["h1"])]
        best = pick_best(lib, r["id"], photos_per_ref)
        if best:
            f = B.photo_file(best[0], False, max_side=2000)
            if f:
                story.append(B.rl_image(f, 17 * cm, 10.5 * cm))
            small = [B.photo_file(pid, False, max_side=900) for pid in best[1:]]
            small = [B.rl_image(f, 5.4 * cm, 4 * cm) for f in small if f]
            if small:
                t = Table([small + [""] * (3 - len(small))], colWidths=[5.7 * cm] * 3)
                t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 6)]))
                story.append(t)
        story.append(Spacer(1, 8))
        info = [("Client", r["client"]), ("Maître d'ouvrage", r["maitre_ouvrage"]), ("Maître d'œuvre", r["maitre_oeuvre"]),
                ("Lieu", ", ".join(x for x in (r["city"],) if x)),
                ("Période", " → ".join(_fmt_date(x) for x in (r["start_date"], r["end_date"]) if x)),
                ("Ouvrage", r["ouvrage"]), ("Matériaux", r["materiaux"]), ("Montant", r["montant"])]
        story.append(B.info_table(info, 3.6))
        if r["description"]:
            story += [Spacer(1, 6), Paragraph(_esc(r["description"]).replace("\n", "<br/>"), st["n"])]
    return B.build(dest, story)
