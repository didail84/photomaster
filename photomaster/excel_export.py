"""Exports Excel (.xlsx) et CSV : liste des photos d'un chantier, récapitulatif de tous les chantiers."""
from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from . import checklists, journal, pointage, sources

GREEN = "1F4E3D"


def _rows_photos(lib, cid: int) -> tuple[list[str], list[list]]:
    db = lib.db
    head = ["Fichier", "Date", "Heure", "Phase", "Provenance", "Commune", "Latitude", "Longitude",
            "Étapes obligatoires", "Étiquettes", "Espèces", "Réserves", "Note", "Favori", "Copie de", "Chemin"]
    steps, tags, spec, res = {}, {}, {}, {}
    for r in db.q("""SELECT cp.photo_id, i.title FROM checklist_photos cp JOIN checklist_items i ON i.id=cp.item_id
                     WHERE i.chantier_id=?""", (cid,)):
        steps.setdefault(r[0], []).append(r[1])
    for r in db.q("""SELECT pt.photo_id, t.name FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id
                     JOIN photos p ON p.id=pt.photo_id WHERE p.chantier_id=? AND pt.source<>'removed'""", (cid,)):
        tags.setdefault(r[0], []).append(r[1])
    for r in db.q("""SELECT ps.photo_id, s.nom, s.latin, s.invasive FROM photo_species ps
                     JOIN species s ON s.id=ps.species_id JOIN photos p ON p.id=ps.photo_id
                     WHERE p.chantier_id=?""", (cid,)):
        spec.setdefault(r[0], []).append((r[1] or r[2]) + (" (invasive)" if r[3] else ""))
    for r in db.q("""SELECT rp.photo_id, r.num, r.title, rp.kind FROM reserve_photos rp
                     JOIN reserves r ON r.id=rp.reserve_id WHERE r.chantier_id=?""", (cid,)):
        res.setdefault(r[0], []).append(f"R{r[1]} {r[2]} ({r[3] or 'constat'})")
    names = {r[0]: r[1] for r in db.q("SELECT id, filename FROM photos WHERE chantier_id=?", (cid,))}
    rows = []
    for p in db.q("""SELECT * FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0
                     ORDER BY taken_ts""", (cid,)):
        dt = None
        if p["taken_at"]:
            try:
                dt = datetime.fromisoformat(p["taken_at"][:19])
            except ValueError:
                dt = None
        rows.append([p["filename"], dt.date() if dt else "", dt.strftime("%H:%M") if dt else "", p["phase"] or "",
                     sources.label(p["source"]) if p["source"] else "", p["place_city"] or "", p["lat"], p["lon"],
                     " ; ".join(steps.get(p["id"], [])), ", ".join(tags.get(p["id"], [])),
                     ", ".join(spec.get(p["id"], [])), " ; ".join(res.get(p["id"], [])), p["note"] or "",
                     "oui" if p["favorite"] else "", names.get(p["copy_of"], "") if p["copy_of"] else "",
                     lib.real_path(p["path"])])
    return head, rows


def _rows_recap(lib) -> tuple[list[str], list[list]]:
    db = lib.db
    head = ["Chantier", "Client", "Commune", "Ouvrage", "Statut", "Début", "Fin", "Photos", "Première photo",
            "Dernière photo", "Photos obligatoires", "Réserves ouvertes", "Réserves levées", "Jours d'intempérie",
            "Heures perdues", "Heures pointées", "Personnes", "Notes vocales", "Montant"]
    rows = []
    for c in db.q("SELECT * FROM chantiers ORDER BY COALESCE(start_date,'') DESC, name"):
        cid = c["id"]
        n, first, last = db.q1("""SELECT COUNT(*), MIN(substr(taken_at,1,10)), MAX(substr(taken_at,1,10)) FROM photos
                                  WHERE chantier_id=? AND missing=0 AND is_rejected=0""", (cid,))
        done, tot = checklists.completion(lib, cid)
        ro = db.scalar("SELECT COUNT(*) FROM reserves WHERE chantier_id=? AND status<>'levée'", (cid,), 0)
        rl = db.scalar("SELECT COUNT(*) FROM reserves WHERE chantier_id=? AND status='levée'", (cid,), 0)
        ji = db.scalar("SELECT COUNT(*) FROM journal WHERE chantier_id=? AND intemperie=1", (cid,), 0)
        hp = db.scalar("SELECT COALESCE(SUM(heures_perdues),0) FROM journal WHERE chantier_id=?", (cid,), 0)
        t = pointage.totals(lib, cid)
        nv = db.scalar("SELECT COUNT(*) FROM voice_notes WHERE chantier_id=?", (cid,), 0)

        def d(s):
            try:
                return datetime.strptime(s[:10], "%Y-%m-%d").date() if s else ""
            except ValueError:
                return s
        rows.append([c["name"], c["client"] or "", c["city"] or "", c["ouvrage"] or "", c["status"] or "",
                     d(c["start_date"]), d(c["end_date"]), n, d(first), d(last),
                     f"{done}/{tot}" if tot else "", ro, rl, ji, hp or 0, t["heures"], t["personnes"], nv,
                     c["montant"] or ""])
    return head, rows


def _rows_reserves(lib):
    head = ["Chantier", "N°", "Intitulé", "Localisation", "Responsable", "Statut", "Créée le", "Échéance", "Levée le",
            "Description"]
    rows = [[r["cname"], r["num"], r["title"] or "", r["location"] or "", r["responsable"] or "", r["status"] or "",
             r["created_date"] or "", r["due_date"] or "", r["lifted_date"] or "", r["description"] or ""]
            for r in lib.db.q("""SELECT r.*, c.name AS cname FROM reserves r JOIN chantiers c ON c.id=r.chantier_id
                                  ORDER BY c.name, r.num""")]
    return head, rows


def _rows_journal(lib, cid: int | None = None):
    head = ["Chantier", "Jour", "Effectif", "Engins", "Livraisons", "Intempérie", "Heures perdues", "Notes"]
    rows = []
    chs = lib.db.q("SELECT id, name FROM chantiers" + (" WHERE id=?" if cid else ""), (cid,) if cid else ())
    for c in chs:
        for day in sorted(journal.days(lib, c["id"])):
            e = journal.entry(lib, c["id"], day)
            rows.append([c["name"], datetime.strptime(day, "%Y-%m-%d").date(), e.get("effectif") or "",
                         e.get("engins") or "", e.get("livraisons") or "", "oui" if e.get("intemperie") else "",
                         e.get("heures_perdues") or "", e.get("notes") or ""])
    return head, rows


def _write_xlsx(dest: Path, sheets: list[tuple[str, list, list]], title: str = ""):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    for name, head, rows in sheets:
        ws = wb.create_sheet(name[:31])
        ws.append(head)
        for r in rows:
            ws.append(r)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor=GREEN)
            c.alignment = Alignment(vertical="center", wrap_text=True)
        ws.freeze_panes = "A2"
        if rows:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(head))}{len(rows) + 1}"
        for i, h in enumerate(head, 1):
            width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:300] if i - 1 < len(r)])
            ws.column_dimensions[get_column_letter(i)].width = min(60, max(9, width + 2))
            for cell in ws.iter_cols(min_col=i, max_col=i, min_row=2):
                for x in cell:
                    if hasattr(x.value, "year"):
                        x.number_format = "DD/MM/YYYY"
    if title:
        wb.properties.title = title
    wb.properties.creator = "PhotoMaster"
    wb.save(dest)


def _write_csv(dest: Path, head, rows):
    with open(dest, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(head)
        for r in rows:
            w.writerow([x.strftime("%d/%m/%Y") if hasattr(x, "year") else
                        (str(x).replace(".", ",") if isinstance(x, float) else x) for x in r])


def export_chantier(lib, cid: int, dest) -> Path:
    dest = Path(dest)
    head, rows = _rows_photos(lib, cid)
    name = lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (cid,)) or "Chantier"
    if dest.suffix.lower() == ".csv":
        _write_csv(dest, head, rows)
    else:
        jh, jr = _rows_journal(lib, cid)
        _write_xlsx(dest, [("Photos", head, rows), ("Journal", jh, jr)], title=f"Photos — {name}")
    return dest


def export_recap(lib, dest) -> Path:
    dest = Path(dest)
    head, rows = _rows_recap(lib)
    if dest.suffix.lower() == ".csv":
        _write_csv(dest, head, rows)
    else:
        rh, rr = _rows_reserves(lib)
        jh, jr = _rows_journal(lib)
        _write_xlsx(dest, [("Chantiers", head, rows), ("Réserves", rh, rr), ("Journal", jh, jr)],
                    title="Récapitulatif des chantiers")
    return dest
