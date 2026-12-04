"""Import des photos récupérées par RecupMaster (ou PhotoRec).

RecupMaster / PhotoRec rendent des fichiers renommés (recup_dir.1/f1234567.jpg), sans dossier d'origine,
souvent mélangés à des milliers d'images inutiles (icônes, vignettes, images de sites web).

PhotoMaster :
  1. ignore les images trop petites (vignettes, icônes : moins de 600 pixels par défaut) ;
  2. ignore ce qui est déjà dans la bibliothèque (même fichier, ou même image recompressée) ;
  3. copie le reste dans « <destination>/AAAA/AAAA-MM/ » d'après la date de prise de vue, avec un nom
     lisible (2025-06-04_093012_iPhone 12.jpg), ou dans « Sans date » ;
  4. ajoute ce dossier à la bibliothèque. La provenance (téléphone, appareil photo, WhatsApp…) est retrouvée
     comme pour les autres photos, à partir des informations restées dans le fichier, et la photo est marquée
     « récupérée » avec le nom du fichier d'origine.
Les fichiers récupérés ne sont jamais supprimés ni modifiés.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from . import imaging
from .config import ALL_EXTENSIONS, VIDEO_EXTENSIONS

MAP_FILE = ".photomaster_recup.json"


def _clean(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s or "").strip()[:40]


def scan(src) -> list[Path]:
    out = []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for f in filenames:
            if not f.startswith(".") and os.path.splitext(f)[1].lower() in ALL_EXTENSIONS:
                out.append(Path(dirpath) / f)
    return sorted(out)


def import_folder(lib, src, dest, min_side: int = 600, near_dup: int = 4, progress=None, cancel=None) -> dict:
    src, dest = Path(src), Path(dest)
    if dest.resolve() == src.resolve() or src.resolve() in dest.resolve().parents:
        raise ValueError("Choisissez une destination en dehors du dossier récupéré.")
    dest.mkdir(parents=True, exist_ok=True)
    db = lib.db
    known_md5 = {r[0] for r in db.q("SELECT md5 FROM photos WHERE md5 IS NOT NULL")}
    hashes = [int(r[0]) & 0xFFFFFFFFFFFFFFFF for r in db.q("SELECT phash FROM photos WHERE phash IS NOT NULL")]
    mp = dest / MAP_FILE
    mapping = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    copied_md5 = {v.get("md5") for v in mapping.values()}
    files = scan(src)
    stats = {"trouves": len(files), "copies": 0, "petites": 0, "deja": 0, "illisibles": 0, "sans_date": 0}
    import numpy as np
    harr = np.array(hashes, dtype=np.uint64) if hashes else None
    for i, f in enumerate(files):
        if cancel and cancel():
            break
        if progress:
            progress(i + 1, len(files))
        try:
            md5 = imaging.file_md5(f)
        except OSError:
            stats["illisibles"] += 1
            continue
        if md5 in known_md5 or md5 in copied_md5:
            stats["deja"] += 1
            continue
        is_video = f.suffix.lower() in VIDEO_EXTENSIONS
        taken, model = None, ""
        if not is_video:
            try:
                img = imaging.open_image(f, max_side=1024)
                full = imaging.read_metadata(f)
            except Exception:
                stats["illisibles"] += 1
                continue
            w, h = full.get("width") or img.width, full.get("height") or img.height
            if max(w or 0, h or 0) < min_side:
                stats["petites"] += 1
                continue
            ph = imaging.perceptual_hash(img)
            if ph is not None and harr is not None and len(harr):
                d = np.unpackbits(np.bitwise_xor(harr, np.uint64(ph & 0xFFFFFFFFFFFFFFFF)).view(np.uint8)
                                  .reshape(-1, 8), axis=1).sum(1)
                if int(d.min()) <= near_dup:
                    stats["deja"] += 1
                    continue
            taken = full.get("taken") if full.get("date_source") in ("exif", "nom") else None
            model = full.get("camera_model") or ""
            if ph is not None:
                harr = np.append(harr, np.uint64(ph & 0xFFFFFFFFFFFFFFFF)) if harr is not None else \
                    np.array([ph & 0xFFFFFFFFFFFFFFFF], dtype=np.uint64)
        else:
            if f.stat().st_size < 200_000:
                stats["petites"] += 1
                continue
        if taken:
            sub = dest / f"{taken:%Y}" / f"{taken:%Y-%m}"
            base = f"{taken:%Y-%m-%d_%H%M%S}" + (f"_{_clean(model)}" if model else "")
        else:
            sub = dest / "Sans date"
            base = f.stem
            stats["sans_date"] += 1
        sub.mkdir(parents=True, exist_ok=True)
        target = sub / f"{base}{f.suffix.lower()}"
        k = 1
        while target.exists():
            target = sub / f"{base}_{k}{f.suffix.lower()}"
            k += 1
        shutil.copy2(f, target)
        mapping[str(target)] = {"origine": str(f), "md5": md5}
        copied_md5.add(md5)
        stats["copies"] += 1
    mp.write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding="utf-8")
    lib.add_folder(str(dest))
    return stats


def mark_recovered(lib) -> int:
    """Après l'analyse : marque « récupérée » les photos venues d'un import RecupMaster."""
    n = 0
    for root in lib.folders():
        mp = Path(root) / MAP_FILE
        if not mp.exists():
            continue
        try:
            mapping = json.loads(mp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for path, info in mapping.items():
            cur = lib.db.x("UPDATE photos SET recovered_from=? WHERE path=? AND recovered_from IS NULL",
                                 (Path(info.get("origine", "")).name or "?", str(Path(path))))
            n += cur.rowcount or 0
    return n
