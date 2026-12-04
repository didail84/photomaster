"""Passerelle avec les autres logiciels (Relief3D, devis global, AquaSol, Excel…).

- « Dossier chantier » : chantier.json (format PhotoMaster, documenté dans le README) + photos + plans
  + photos.csv, lisible par n'importe quel logiciel.
- « Photos pour la 3D » (photogrammétrie, Relief3D) : originaux pleine résolution avec leurs métadonnées,
  + positions.csv (nom, latitude, longitude, altitude).
- Import d'une fiche chantier (JSON) venant d'un autre logiciel (devis, étude…).
"""
from __future__ import annotations

import csv
import json
import shutil
import time
import zipfile
from datetime import datetime
from pathlib import Path

from . import annotations, checklists, imaging, reserves

FORMAT = "photomaster-chantier/1"
CHANTIER_FIELDS = ["name", "client", "maitre_ouvrage", "maitre_oeuvre", "address", "city", "lat", "lon", "radius_m",
                   "start_date", "end_date", "reception_date", "ouvrage", "materiaux", "reference", "montant",
                   "description", "status"]


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in " -_." else "_" for c in name).strip() or "chantier"


def chantier_dict(lib, cid: int, photo_names: dict[int, str] | None = None) -> dict:
    db = lib.db
    c = db.q1("SELECT * FROM chantiers WHERE id=?", (cid,))
    photos = []
    for p in db.q("""SELECT * FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0 ORDER BY taken_ts""", (cid,)):
        photos.append({
            "fichier": (photo_names or {}).get(p["id"], p["filename"]), "original": p["path"],
            "date": p["taken_at"], "lat": p["lat"], "lon": p["lon"], "altitude": p["alt"],
            "position": p["geo_source"] or ("exif" if p["lat"] is not None else None),
            "phase": p["phase"], "note": p["note"], "repere": p["repere"], "source": p["source"],
            "etiquettes": [t["name"] for t in db.photo_tags(p["id"])], "texte_lu": p["ocr_text"],
            "type": p["media_type"], "annotee": annotations.has(lib, p["id"]),
        })
    res = []
    for r in reserves.for_chantier(lib, cid):
        res.append({"numero": r["num"], "titre": r["title"], "description": r["description"],
                    "localisation": r["location"], "responsable": r["responsable"], "statut": r["status"],
                    "constatee": r["created_date"], "echeance": r["due_date"], "levee": r["lifted_date"]})
    ck = [{"etape": it["title"], "phase": it["phase"], "faite": bool(checklists.item_photos(lib, it["id"]))}
          for it in checklists.items(lib, cid)]
    jr = [dict(r) for r in db.q("SELECT day, notes, effectif, engins, livraisons, intemperie, heures_perdues "
                                "FROM journal WHERE chantier_id=? ORDER BY day", (cid,))]
    return {"format": FORMAT, "exporte_le": datetime.now().isoformat(timespec="seconds"),
            "chantier": {k: c[k] for k in CHANTIER_FIELDS}, "photos": photos, "reserves": res,
            "photos_obligatoires": ck, "journal": jr}


def export_package(lib, cid: int, dest_dir, resize: int | None = 2048, include_plans: bool = True,
                   use_annotated: bool = True, make_zip: bool = False, progress=lambda *a: None,
                   cancel=lambda: False) -> Path:
    db = lib.db
    c = db.q1("SELECT name FROM chantiers WHERE id=?", (cid,))
    root = Path(dest_dir) / _safe(c["name"])
    if root.exists():
        root = root.with_name(root.name + datetime.now().strftime("_%Y%m%d_%H%M%S"))
    (root / "photos").mkdir(parents=True)
    rows = db.q("SELECT * FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0 ORDER BY taken_ts", (cid,))
    names = {}
    for k, p in enumerate(rows):
        if cancel():
            break
        stem = (datetime.fromisoformat(p["taken_at"]).strftime("%Y-%m-%d_%H%M%S_") if p["taken_at"] else "") + Path(p["filename"]).stem
        try:
            if p["media_type"] == "video" or (resize is None and not (use_annotated and annotations.has(lib, p["id"]))):
                name = stem + Path(p["filename"]).suffix
                shutil.copy2(lib.real_path(p["path"]), root / "photos" / name)
            else:
                img = imaging.open_image(annotations.best_path(lib, p["id"], use_annotated), max_side=resize or 100000)
                name = stem + ".jpg"
                img.save(root / "photos" / name, "JPEG", quality=88)
            names[p["id"]] = name
        except Exception:
            continue
        progress("Export du dossier chantier", k + 1, len(rows))
    if include_plans:
        pl = db.q("SELECT * FROM plans WHERE chantier_id=?", (cid,))
        if pl:
            (root / "plans").mkdir()
            from .plans import render_with_pins
            order = {p["id"]: i + 1 for i, p in enumerate(rows)}
            for r in pl:
                try:
                    render_with_pins(lib, r["id"], order).save(root / "plans" / f"{_safe(r['name'])}.png")
                except Exception:
                    pass
    data = chantier_dict(lib, cid, names)
    (root / "chantier.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(root / "photos.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["fichier", "date", "latitude", "longitude", "phase", "note", "étiquettes", "provenance"])
        for ph in data["photos"]:
            w.writerow([ph["fichier"], ph["date"], ph["lat"], ph["lon"], ph["phase"] or "", ph["note"] or "",
                        ", ".join(ph["etiquettes"]), ph["source"] or ""])
    if make_zip:
        zp = root.with_suffix(".zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in root.rglob("*"):
                if f.is_file():
                    z.write(f, Path(root.name) / f.relative_to(root))
        shutil.rmtree(root, ignore_errors=True)
        return zp
    return root


def export_photogrammetry(lib, ids: list[int], dest_dir, progress=lambda *a: None, cancel=lambda: False) -> Path:
    """Originaux intacts (métadonnées comprises) + positions.csv, pour Relief3D / logiciel de photogrammétrie."""
    db = lib.db
    root = Path(dest_dir)
    root.mkdir(parents=True, exist_ok=True)
    rows = [db.photo(i) for i in ids]
    rows = [r for r in rows if r is not None and r["media_type"] == "photo"]
    with open(root / "positions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["image", "latitude", "longitude", "altitude", "date"])
        for k, p in enumerate(rows):
            if cancel():
                break
            name = f"{k + 1:04d}_{p['filename']}"
            shutil.copy2(lib.real_path(p["path"]), root / name)
            w.writerow([name, p["lat"] or "", p["lon"] or "", p["alt"] if p["alt"] is not None else "", p["taken_at"] or ""])
            progress("Copie des photos pour la 3D", k + 1, len(rows))
    return root


def import_chantier(lib, file: str) -> int:
    """Crée (ou met à jour, même nom) un chantier depuis un JSON : format PhotoMaster, ou objet simple
    {"name": …, "client": …, "lat": …} produit par un autre logiciel."""
    data = json.loads(Path(file).read_text(encoding="utf-8"))
    ch = data.get("chantier", data)
    aliases = {"nom": "name", "commune": "city", "adresse": "address", "latitude": "lat", "longitude": "lon",
               "debut": "start_date", "fin": "end_date", "reference_affaire": "reference", "materiau": "materiaux"}
    vals = {}
    for k, v in ch.items():
        k = aliases.get(k, k)
        if k in CHANTIER_FIELDS and v not in (None, ""):
            vals[k] = v
    if not vals.get("name"):
        raise ValueError("Le fichier ne contient pas de nom de chantier.")
    db = lib.db
    cid = db.scalar("SELECT id FROM chantiers WHERE name=?", (vals["name"],))
    if cid:
        cols = ", ".join(f"{k}=?" for k in vals)
        db.x(f"UPDATE chantiers SET {cols} WHERE id=?", (*vals.values(), cid))
    else:
        vals["created_at"] = time.time()
        cid = db.x(f"INSERT INTO chantiers({', '.join(vals)}) VALUES({','.join('?' * len(vals))})",
                   tuple(vals.values())).lastrowid
    from .chantiers import auto_assign
    auto_assign(lib)
    return cid
