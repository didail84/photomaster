"""Export allégé pour la page Claude « PhotoMaster — consultation ».

Un fichier .json contient une sélection de chantiers : fiche, journal (avec météo), réserves,
photos obligatoires, notes vocales transcrites, et des miniatures des photos (JPEG intégrées).
On l'ouvre dans la page Claude depuis n'importe quel PC (ex. PC de travail) sans rien installer.
Aucun original n'est exporté. Les visages et plaques peuvent être floutés à l'export.
"""
from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path

from . import APP_VERSION, checklists, journal, weather

FORMAT = "photomaster-consultation/1"


def _thumb(lib, pid: int, px: int, anonymize: bool) -> str | None:
    from . import imaging
    from .annotations import best_path
    try:
        src = best_path(lib, pid)
        img = imaging.open_image(src, max_side=px)
        if img is None:
            return None
        img = img.convert("RGB")
        if anonymize:
            from . import privacy
            img, _n = privacy.anonymize(img)
        img.thumbnail((px, px))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=72, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def _photos(lib, cid: int, limit: int):
    db = lib.db
    rows = db.q("""SELECT id, filename, taken_at, phase, source, lat, lon, note, favorite, rating, quality_score
                   FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0 AND COALESCE(private,0)=0
                   AND copy_of IS NULL ORDER BY taken_ts""", (cid,))
    rows = [dict(r) for r in rows]
    if len(rows) > limit:
        # on garde les plus utiles : favoris, notées, photos d'étape obligatoire, puis réparties dans le temps
        must = {r["photo_id"] for r in db.q(
            "SELECT cp.photo_id FROM checklist_photos cp JOIN checklist_items i ON i.id=cp.item_id "
            "WHERE i.chantier_id=?", (cid,))}
        must |= {r["photo_id"] for r in db.q(
            "SELECT rp.photo_id FROM reserve_photos rp JOIN reserves r ON r.id=rp.reserve_id WHERE r.chantier_id=?",
            (cid,))}
        keep = [r for r in rows if r["id"] in must or r["favorite"] or (r["rating"] or 0) >= 4]
        rest = [r for r in rows if r not in keep]
        room = max(0, limit - len(keep))
        if room and rest:
            step = len(rest) / room
            keep += [rest[int(i * step)] for i in range(min(room, len(rest)))]
        rows = sorted(keep[:limit], key=lambda r: r["taken_at"] or "")
    return rows


def build(lib, chantier_ids: list[int], thumb_px: int = 480, max_photos: int = 80, anonymize: bool = False,
          progress=None, cancel=None) -> dict:
    db = lib.db
    out = {"format": FORMAT, "app": "PhotoMaster", "version": APP_VERSION,
           "exporte_le": time.strftime("%Y-%m-%dT%H:%M:%S"), "bibliotheque": lib.name, "chantiers": []}
    total = max(1, len(chantier_ids))
    for k, cid in enumerate(chantier_ids):
        c = db.q1("SELECT * FROM chantiers WHERE id=?", (cid,))
        if not c:
            continue
        c = dict(c)
        tags = {}
        for r in db.q("""SELECT pt.photo_id, t.name FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id
                         JOIN photos p ON p.id=pt.photo_id WHERE p.chantier_id=? AND pt.source!='removed'""", (cid,)):
            tags.setdefault(r["photo_id"], []).append(r["name"])
        species = {}
        for r in db.q("""SELECT ps.photo_id, s.nom, s.latin, s.invasive FROM photo_species ps
                         JOIN species s ON s.id=ps.species_id JOIN photos p ON p.id=ps.photo_id
                         WHERE p.chantier_id=?""", (cid,)):
            species.setdefault(r["photo_id"], []).append({"nom": r["nom"], "latin": r["latin"],
                                                         "invasive": bool(r["invasive"])})
        step_of = {}
        items = []
        for it in map(dict, checklists.items(lib, cid)):
            ph = [r["photo_id"] for r in db.q("SELECT photo_id FROM checklist_photos WHERE item_id=?", (it["id"],))]
            for p in ph:
                step_of.setdefault(p, []).append(it["title"])
            items.append({"titre": it["title"], "phase": it.get("phase"), "obligatoire": bool(it.get("required", 1)),
                          "fait": bool(ph), "photos": ph})
        photos = []
        rows = _photos(lib, cid, max_photos)
        for i, r in enumerate(rows):
            if cancel and cancel():
                break
            photos.append({"id": r["id"], "fichier": r["filename"], "date": r["taken_at"], "phase": r["phase"],
                           "provenance": r["source"], "lat": r["lat"], "lon": r["lon"], "note": r["note"],
                           "favori": bool(r["favorite"]), "etiquettes": tags.get(r["id"], []),
                           "especes": species.get(r["id"], []), "etapes": step_of.get(r["id"], []),
                           "img": _thumb(lib, r["id"], thumb_px, anonymize)})
            if progress:
                progress(k * 100 + int(100 * (i + 1) / max(1, len(rows))), total * 100)
        jours = []
        for day in journal.days(lib, cid):
            e = journal.entry(lib, cid, day)
            w = journal.day_weather(lib, cid, day)
            jours.append({"jour": day, "meteo": weather.describe(w, icons=False) if w else "",
                          "intemperie_probable": weather.is_bad_weather(w)[0] if w else False,
                          "effectif": e.get("effectif") or "", "engins": e.get("engins") or "",
                          "livraisons": e.get("livraisons") or "", "intemperie": bool(e.get("intemperie")),
                          "heures_perdues": e.get("heures_perdues"), "notes": e.get("notes") or "",
                          "pointage": [dict(x) for x in db.q(
                              "SELECT salarie, heures, activite FROM pointage WHERE chantier_id=? AND day=?",
                              (cid, day))]})
        reserves = [{"num": r["num"], "titre": r["title"], "description": r["description"],
                     "localisation": r["location"], "responsable": r["responsable"], "statut": r["status"],
                     "creee": r["created_date"], "echeance": r["due_date"], "levee": r["lifted_date"],
                     "photos": [x["photo_id"] for x in db.q("SELECT photo_id FROM reserve_photos WHERE reserve_id=?",
                                                            (r["id"],))]}
                    for r in db.q("SELECT * FROM reserves WHERE chantier_id=? ORDER BY num", (cid,))]
        voix = [{"date": time.strftime("%Y-%m-%d %H:%M", time.localtime(v["recorded_at"])) if v["recorded_at"] else "",
                 "texte": v["transcript"] or "", "photo": v["photo_id"]}
                for v in db.q("SELECT * FROM voice_notes WHERE chantier_id=? ORDER BY recorded_at", (cid,))]
        fiche = {k2: c.get(k2) for k2 in ("name", "client", "address", "city", "lat", "lon", "start_date", "end_date",
                                          "ouvrage", "materiaux", "reference", "description", "status",
                                          "maitre_ouvrage", "maitre_oeuvre", "montant", "reception_date")}
        out["chantiers"].append({"id": cid, "fiche": fiche, "photos": photos, "photos_obligatoires": items,
                                 "journal": jours, "reserves": reserves, "notes_vocales": voix,
                                 "nb_photos_total": db.scalar("SELECT COUNT(*) FROM photos WHERE chantier_id=? AND "
                                                              "missing=0 AND is_rejected=0", (cid,))})
    return out


def export(lib, chantier_ids: list[int], dest, **kw) -> Path:
    data = build(lib, chantier_ids, **kw)
    dest = Path(dest)
    dest.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return dest
