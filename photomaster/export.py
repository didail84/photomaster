"""Export d'une sélection, sauvegarde et restauration de la base."""
from __future__ import annotations

import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from . import imaging
from .library import Library


def _unique(dest: Path) -> Path:
    if not dest.exists():
        return dest
    i = 2
    while True:
        cand = dest.with_name(f"{dest.stem}_{i}{dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


def export_photos(lib: Library, ids, folder: str | Path, max_side: int | None = None, quality: int = 88,
                  rename_by_date: bool = False, progress=lambda *a: None, use_annotated: bool = False,
                  stamp: bool = False, anonymize: bool = False) -> tuple[int, list[str]]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    done, errors = 0, []
    for i, pid in enumerate(ids):
        p = lib.db.photo(pid)
        if p is None:
            continue
        src = Path(lib.real_path(p["path"]))
        stem = src.stem
        if rename_by_date and p["taken_at"]:
            stem = datetime.fromisoformat(p["taken_at"]).strftime("%Y-%m-%d_%H%M%S") + "_" + src.stem
        from . import annotations
        annotated = use_annotated and annotations.annotated_path(lib, pid).exists()
        if annotated or stamp or anonymize:
            try:
                from .reports import stamp_image, stamp_text
                img = imaging.open_image(annotations.best_path(lib, pid, prefer_annotated=use_annotated),
                                         max_side=max_side or 100000)
                if anonymize:
                    from .privacy import anonymize as _anon
                    img, _ = _anon(img)
                if stamp:
                    ch = lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (p["chantier_id"],)) if p["chantier_id"] else None
                    img = stamp_image(img, stamp_text(p, ch))
                img.save(_unique(folder / f"{stem}{'_annote' if annotated else ''}.jpg"), "JPEG", quality=quality)
                done += 1
            except Exception as e:
                errors.append(f"{src.name} : {e}")
            progress("Export", i + 1, len(ids))
            continue
        try:
            if p["media_type"] == "video":
                shutil.copy2(src, _unique(folder / f"{stem}{src.suffix}"))
            elif max_side is None and src.suffix.lower() not in (".heic", ".heif") and \
                    src.suffix.lower() not in {".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf"}:
                shutil.copy2(src, _unique(folder / f"{stem}{src.suffix}"))
            else:
                img = imaging.open_image(src, max_side=max_side or 100000)
                dest = _unique(folder / f"{stem}.jpg")
                exif = None
                try:
                    from PIL import Image
                    with Image.open(src) as im:
                        ex = im.getexif()
                        if ex:
                            ex[0x0112] = 1  # orientation déjà appliquée
                            exif = ex.tobytes()
                except Exception:
                    pass
                if exif:
                    img.save(dest, "JPEG", quality=quality, optimize=True, exif=exif)
                else:
                    img.save(dest, "JPEG", quality=quality, optimize=True)
            done += 1
        except Exception as e:
            errors.append(f"{src.name} : {e}")
        progress("Export", i + 1, len(ids))
    return done, errors


def backup(lib: Library, dest: str | Path, include_faces: bool = True) -> Path:
    """Sauvegarde : base (copie cohérente), réglages, taxonomie et vignettes de visages."""
    dest = Path(dest)
    tmp = lib.dir / "cache" / "backup.sqlite"
    if tmp.exists():
        tmp.unlink()
    src = sqlite3.connect(str(lib.dir / "database.sqlite"))
    out = sqlite3.connect(str(tmp))
    with out:
        src.backup(out)
    src.close()
    out.close()
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(tmp, "database.sqlite")
        for name in ("settings.json", "taxonomy.json"):
            p = lib.dir / name
            if p.exists():
                z.write(p, name)
        if include_faces:
            for f in (lib.dir / "faces").rglob("*.jpg"):
                z.write(f, str(f.relative_to(lib.dir)).replace("\\", "/"))
        z.writestr("photomaster_backup.txt", f"PhotoMaster — bibliothèque {lib.name}\n{datetime.now().isoformat()}\n")
    tmp.unlink()
    return dest


def restore(library_dir: str | Path, archive: str | Path):
    """Remplace la base de la bibliothèque (à fermer avant) par celle de la sauvegarde."""
    library_dir = Path(library_dir)
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        if "database.sqlite" not in names:
            raise ValueError("Ce fichier n'est pas une sauvegarde PhotoMaster.")
        for suffix in ("", "-wal", "-shm"):
            p = library_dir / f"database.sqlite{suffix}"
            if p.exists():
                p.unlink()
        for n in names:
            if n == "photomaster_backup.txt" or n.endswith("/"):
                continue
            target = (library_dir / n).resolve()
            if not str(target).startswith(str(library_dir.resolve())):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    # les miniatures sont régénérées (les identifiants de la sauvegarde peuvent différer)
    shutil.rmtree(library_dir / "thumbnails", ignore_errors=True)
    (library_dir / "thumbnails").mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(library_dir / "database.sqlite"))
    with con:
        con.execute("UPDATE photos SET stage=0")
    con.close()
