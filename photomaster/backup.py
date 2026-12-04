"""Sauvegarde automatique programmée et contrôle d'intégrité des photos.

- Sauvegarde de la base (étiquettes, personnes, chantiers, réserves…) dans un dossier choisi
  (disque externe, NAS), avec les 10 dernières versions conservées.
- Miroir des photos originales (option) : copie incrémentale des fichiers nouveaux ou modifiés.
- Contrôle d'intégrité : chaque photo est relue et son empreinte comparée à celle de l'import ; une photo
  dont le contenu a changé sans que sa date de modification change est probablement abîmée (disque
  défaillant), une photo illisible est signalée.
"""
from __future__ import annotations

import os
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import imaging
from .export import backup as backup_db

KEEP = 10


def due(app_settings, key_last: str, key_every: str) -> bool:
    every = float(app_settings.get(key_every, 0) or 0)
    if every <= 0:
        return False
    return time.time() - float(app_settings.get(key_last, 0) or 0) >= every * 86400


def run_backup(lib, dest_dir: str, mirror: bool = False, progress=lambda *a: None, cancel=lambda: False) -> dict:
    dest = Path(dest_dir) / "PhotoMaster-sauvegardes" / lib.name
    dest.mkdir(parents=True, exist_ok=True)
    progress("Sauvegarde de la base", 0, 0)
    z = backup_db(lib, dest / f"{lib.name}_{datetime.now():%Y-%m-%d_%H%M}.zip")
    olds = sorted(dest.glob(f"{lib.name}_*.zip"))
    for f in olds[:-KEEP]:
        try:
            f.unlink()
        except OSError:
            pass
    out = {"base": str(z), "copied": 0, "skipped": 0, "errors": []}
    if mirror:
        out.update(mirror_originals(lib, Path(dest_dir) / "PhotoMaster-sauvegardes" / f"{lib.name} - photos",
                                    progress, cancel))
    return out


def mirror_originals(lib, dest: Path, progress=lambda *a: None, cancel=lambda: False) -> dict:
    """Copie incrémentale : seuls les fichiers absents ou modifiés sont copiés ; rien n'est jamais supprimé."""
    roots = [Path(r) for r in lib.folders()]
    rows = lib.db.q("SELECT path, size, mtime FROM photos WHERE missing=0")
    copied = skipped = 0
    errors = []
    for k, r in enumerate(rows):
        if cancel():
            break
        src = Path(r["path"])
        root = next((x for x in roots if str(src).startswith(str(x))), None)
        if root is None:
            continue
        target = dest / root.name / src.relative_to(root)
        try:
            if target.exists() and target.stat().st_size == r["size"] and abs(target.stat().st_mtime - (r["mtime"] or 0)) < 2:
                skipped += 1
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, target)
                copied += 1
        except Exception as e:
            errors.append(f"{src.name} : {e}")
        if k % 50 == 0:
            progress("Copie des photos originales", k + 1, len(rows))
    return {"copied": copied, "skipped": skipped, "errors": errors}


def check_integrity(lib, progress=lambda *a: None, cancel=lambda: False, ids=None) -> dict:
    db = lib.db
    rows = db.q("SELECT id, path, size, mtime, md5, media_type FROM photos WHERE missing=0 AND md5 IS NOT NULL")
    if ids is not None:
        keep = set(ids)
        rows = [r for r in rows if r["id"] in keep]
    res = {"ok": 0, "corrompue": [], "illisible": [], "modifiee": 0}
    for k, r in enumerate(rows):
        if cancel():
            break
        try:
            st = os.stat(r["path"])
        except OSError:
            continue
        status = "ok"
        if st.st_size != r["size"] or abs(st.st_mtime - (r["mtime"] or 0)) > 1:
            res["modifiee"] += 1          # modifiée normalement : sera réanalysée au prochain passage
            continue
        try:
            if imaging.file_md5(r["path"]) != r["md5"]:
                status = "corrompue"
            elif r["media_type"] == "photo":
                imaging.open_image(r["path"], max_side=256)
        except Exception:
            status = "illisible"
        db.update_photo(r["id"], commit=False, integrity=f"{status}|{datetime.now():%Y-%m-%d}")
        if status == "ok":
            res["ok"] += 1
        else:
            res[status].append(r["id"])
        if k % 25 == 0:
            db.commit()
            progress("Contrôle d'intégrité des photos", k + 1, len(rows))
    db.commit()
    return res
