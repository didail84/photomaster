"""Journal de chantier : une fiche par jour (photos, météo réelle, effectif, engins, livraisons, notes,
intempéries) et export PDF sur une période."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from . import weather

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def day_label(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{JOURS[x.weekday()]} {x.day} {MOIS[x.month - 1]} {x.year}"


def chantier_position(lib, cid):
    c = lib.db.q1("SELECT lat, lon FROM chantiers WHERE id=?", (cid,))
    if c and c["lat"] is not None:
        return c["lat"], c["lon"]
    r = lib.db.q1("SELECT AVG(lat), AVG(lon) FROM photos WHERE chantier_id=? AND lat IS NOT NULL", (cid,))
    if r and r[0] is not None:
        return r[0], r[1]
    return None


def days(lib, cid) -> list[str]:
    """Jours du journal : jours avec photos + jours saisis à la main, du plus récent au plus ancien."""
    db = lib.db
    d1 = {r[0] for r in db.q("""SELECT DISTINCT substr(taken_at,1,10) FROM photos WHERE chantier_id=? AND missing=0
                                AND is_rejected=0 AND taken_at IS NOT NULL AND date_source<>'fichier'""", (cid,))}
    d2 = {r[0] for r in db.q("SELECT day FROM journal WHERE chantier_id=?", (cid,))}
    d3 = {r[0][:10] for r in db.q("SELECT created_date FROM reserves WHERE chantier_id=? AND created_date IS NOT NULL",
                                   (cid,))}
    try:
        d4 = {r[0] for r in db.q("SELECT DISTINCT day FROM pointage WHERE chantier_id=?", (cid,))}
    except Exception:
        d4 = set()
    return sorted(d1 | d2 | d3 | d4, reverse=True)


def entry(lib, cid, d: str) -> dict:
    r = lib.db.q1("SELECT * FROM journal WHERE chantier_id=? AND day=?", (cid, d))
    return dict(r) if r else {"chantier_id": cid, "day": d, "notes": "", "effectif": "", "engins": "", "livraisons": "",
                              "intemperie": 0, "heures_perdues": None}


def save_entry(lib, cid, d: str, **fields):
    e = entry(lib, cid, d)
    e.update(fields)
    lib.db.x("""INSERT OR REPLACE INTO journal(chantier_id, day, notes, effectif, engins, livraisons, intemperie,
                heures_perdues) VALUES(?,?,?,?,?,?,?,?)""",
             (cid, d, e["notes"], e["effectif"], e["engins"], e["livraisons"], int(e["intemperie"] or 0),
              e["heures_perdues"]))


def day_photos(lib, cid, d: str) -> list[int]:
    return [r[0] for r in lib.db.q("""SELECT id FROM photos WHERE chantier_id=? AND substr(taken_at,1,10)=? AND missing=0
                                      AND is_rejected=0 ORDER BY taken_ts""", (cid, d))]


def day_weather(lib, cid, d: str) -> dict | None:
    pos = chantier_position(lib, cid)
    if not pos:
        return None
    return weather.day(lib, pos[0], pos[1], d)


def prefetch_weather(lib, cid, ds: list[str]) -> int:
    pos = chantier_position(lib, cid)
    if not pos or not ds:
        return 0
    try:
        return len(weather.fetch_range(lib, pos[0], pos[1], min(ds), max(ds)))
    except Exception:
        return 0


def build_pdf(lib, cid, dest, d0: str | None = None, d1: str | None = None, company: dict | None = None,
              photos_per_day: int = 4, stamp: bool = True):
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, Spacer, Table, TableStyle
    from .reports import _Builder, _esc

    db = lib.db
    c = db.q1("SELECT * FROM chantiers WHERE id=?", (cid,))
    ds = [d for d in days(lib, cid) if (not d0 or d >= d0) and (not d1 or d <= d1)]
    ds.sort()
    prefetch_weather(lib, cid, ds)
    B = _Builder(lib, company, f"Journal de chantier — {c['name']}")
    st = B.st
    story = [Paragraph("Journal de chantier", st["kicker"]), Paragraph(_esc(c["name"]), st["h1"])]
    per = f"du {day_label(ds[0])} au {day_label(ds[-1])}" if ds else "aucun jour"
    story.append(Paragraph(f"{_esc(c['client'] or '')} — {_esc(c['city'] or '')} — {per}", st["n"]))

    # récapitulatif
    rows = [["Jour", "Météo", "Effectif", "Intempérie", "Photos"]]
    n_bad, h_lost = 0, 0.0
    for d in ds:
        e = entry(lib, cid, d)
        w = day_weather(lib, cid, d)
        bad = bool(e["intemperie"])
        n_bad += bad
        h_lost += float(e["heures_perdues"] or 0)
        rows.append([Paragraph(day_label(d), st["sm"]), Paragraph(_esc(weather.describe(w, icons=False)), st["sm"]),
                     Paragraph(_esc(e["effectif"] or ""), st["sm"]),
                     ("Oui" + (f" ({e['heures_perdues']:g} h)" if e["heures_perdues"] else "")) if bad else "",
                     str(len(day_photos(lib, cid, d)))])
    t = Table(rows, colWidths=[4.2 * cm, 6.3 * cm, 2.8 * cm, 2.3 * cm, 1.4 * cm], repeatRows=1)
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")), ("BACKGROUND", (0, 0), (-1, 0), B.color),
             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
             ("VALIGN", (0, 0), (-1, -1), "TOP")]
    for i, d in enumerate(ds, start=1):
        if entry(lib, cid, d)["intemperie"]:
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff3e0")))
    t.setStyle(TableStyle(style))
    story += [Spacer(1, 8), Paragraph("Récapitulatif", st["h2"]), t, Spacer(1, 4),
              Paragraph(f"{len(ds)} jour(s) — {n_bad} jour(s) d'intempérie déclaré(s)"
                        + (f", {h_lost:g} heure(s) perdue(s)" if h_lost else "") + ". Météo : Open-Meteo.", st["sm"])]

    for d in ds:
        e = entry(lib, cid, d)
        w = day_weather(lib, cid, d)
        story += [PageBreak(), Paragraph(day_label(d).capitalize(), st["h2"])]
        info = [("Météo", weather.describe(w, icons=False)), ("Effectif", e["effectif"]), ("Engins / matériel", e["engins"]),
                ("Livraisons", e["livraisons"]),
                ("Intempérie", ("Oui" + (f" — {e['heures_perdues']:g} h perdues" if e["heures_perdues"] else ""))
                 if e["intemperie"] else "Non")]
        story.append(B.info_table(info, 3.8))
        if e["notes"]:
            story += [Spacer(1, 4), Paragraph(_esc(e["notes"]).replace("\n", "<br/>"), st["n"])]
        res = db.q("SELECT num, title, status FROM reserves WHERE chantier_id=? AND (created_date=? OR lifted_date=?)",
                   (cid, d, d))
        for r in res:
            story.append(Paragraph(f"• Réserve R{r['num']} — {_esc(r['title'])} "
                                   f"({'levée' if r['status'] == 'levée' else 'constatée'})", st["sm"]))
        vn = db.q("""SELECT v.transcript FROM voice_notes v WHERE v.chantier_id=? AND v.transcript IS NOT NULL
                     AND date(v.recorded_at, 'unixepoch', 'localtime')=?""", (cid, d))
        for v in vn:
            story.append(Paragraph(f"<i>Note vocale :</i> « {_esc(v[0])} »", st["sm"]))
        ids = day_photos(lib, cid, d)
        if ids:
            story.append(Spacer(1, 6))
            story += B.photo_blocks(ids[:photos_per_day * 3], 4, stamp, c["name"])
            if len(ids) > photos_per_day * 3:
                story.append(Paragraph(f"… et {len(ids) - photos_per_day * 3} autre(s) photo(s).", st["tiny"]))
    return B.build(dest, story)
