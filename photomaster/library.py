"""Une bibliothèque = une base + ses réglages + ses dossiers de cache."""
from __future__ import annotations

from pathlib import Path

from .config import LibrarySettings
from .db import Database
from .taxonomy import Taxonomy


LOCK_NAME = ".photomaster.lock"
LOCK_STALE = 15 * 60          # un verrou non rafraîchi depuis 15 min est considéré comme abandonné


class LibraryLocked(Exception):
    def __init__(self, info: dict):
        super().__init__(f"Bibliothèque ouverte sur {info.get('host')} par {info.get('user')}")
        self.info = info


def _me() -> dict:
    import getpass
    import os
    import socket
    try:
        user = getpass.getuser()
    except Exception:
        user = "?"
    return {"host": socket.gethostname(), "user": user, "pid": os.getpid()}


class Library:
    def __init__(self, name: str, path: str | Path, kind: str = "famille", read_only: bool = False,
                 shared: bool = False, path_map: list | None = None):
        self.name = name
        self.kind = kind
        self.dir = Path(path)
        self.read_only = read_only
        self.shared = shared
        self.path_map = [(str(a), str(b)) for a, b in (path_map or []) if a]
        if not read_only:
            for sub in ("thumbnails", "faces", "cache"):
                (self.dir / sub).mkdir(parents=True, exist_ok=True)
            if shared:
                self.acquire_lock()
        self.settings = LibrarySettings(self.dir)
        if read_only:
            self.settings.save = lambda: None
        self.taxonomy = Taxonomy(self.dir) if not read_only else _ReadOnlyTaxonomy(self.dir)
        self.db = Database(self.dir / "database.sqlite", read_only=read_only, shared=shared)
        self._label_index = None

    # --- bibliothèque partagée (NAS) : un seul poste modifie, les autres consultent ----------------
    @property
    def lock_file(self) -> Path:
        return self.dir / LOCK_NAME

    def lock_info(self) -> dict | None:
        import json
        try:
            return json.loads(self.lock_file.read_text(encoding="utf-8"))
        except Exception:
            return None

    def acquire_lock(self):
        import json
        import time
        info = self.lock_info()
        me = _me()
        if info and (info.get("host"), info.get("pid")) != (me["host"], me["pid"]) \
                and time.time() - float(info.get("time", 0)) < LOCK_STALE:
            raise LibraryLocked(info)
        me["time"] = time.time()
        self.lock_file.write_text(json.dumps(me), encoding="utf-8")

    def heartbeat(self):
        if self.shared and not self.read_only:
            try:
                self.acquire_lock()
            except Exception:
                pass

    def release_lock(self):
        if self.shared and not self.read_only:
            info = self.lock_info()
            me = _me()
            if info and (info.get("host"), info.get("pid")) == (me["host"], me["pid"]):
                try:
                    self.lock_file.unlink()
                except OSError:
                    pass

    def real_path(self, path: str | None) -> str | None:
        r"""Chemin d'un original sur ce poste (le NAS peut être monté différemment : \\NAS\photos, /Volumes/photos…)."""
        if not path or not self.path_map:
            return path
        for a, b in self.path_map:
            if path.startswith(a):
                rest = path[len(a):]
                sep = "\\" if "\\" in b and "/" not in b else "/"
                return b.rstrip("/\\") + sep + rest.lstrip("/\\").replace("\\" if sep == "/" else "/", sep)
        return path

    @property
    def thumbs_dir(self) -> Path:
        return self.dir / "thumbnails"

    @property
    def faces_dir(self) -> Path:
        return self.dir / "faces"

    @property
    def cache_dir(self) -> Path:
        return self.dir / "cache"

    def thumb_path(self, pid: int) -> Path:
        return self.thumbs_dir / f"{pid // 1000:04d}" / f"{pid}.jpg"

    def face_path(self, fid: int) -> Path:
        return self.faces_dir / f"{fid // 1000:04d}" / f"{fid}.jpg"

    @property
    def label_index(self):
        if self._label_index is None:
            from .ai.clip_engine import LabelIndex
            self._label_index = LabelIndex(self.taxonomy, self.cache_dir)
        return self._label_index

    def custom_places(self):
        return [(r["name"], r["lat"], r["lon"], r["radius_m"] or 2000)
                for r in self.db.q("SELECT * FROM lieux WHERE lat IS NOT NULL")]

    # dossiers surveillés -------------------------------------------------------
    def folders(self) -> list[str]:
        return list(self.settings.get("folders", []))

    def add_folder(self, path: str):
        f = self.folders()
        path = str(Path(path))
        if path not in f:
            f.append(path)
            self.settings["folders"] = f

    def remove_folder(self, path: str, forget_photos: bool = True):
        f = [x for x in self.folders() if x != path]
        self.settings["folders"] = f
        if forget_photos:
            import os
            prefix = str(Path(path)).rstrip("/\\") + os.sep
            # on ne retire que les photos qui ne sont pas couvertes par un autre dossier
            others = [str(Path(x)).rstrip("/\\") + os.sep for x in f]
            ids = [r["id"] for r in self.db.q("SELECT id, path FROM photos WHERE substr(path, 1, ?) = ?",
                                               (len(prefix), prefix))
                   if not any(r["path"].startswith(o) for o in others)]
            self.db.xm("DELETE FROM photos WHERE id=?", [(i,) for i in ids])

    def close(self):
        self.db.close()
        self.release_lock()


class _ReadOnlyTaxonomy(Taxonomy):
    def __init__(self, library_dir):
        self.path = Path(library_dir) / "taxonomy.json"
        try:
            import json
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            from .taxonomy import DEFAULT_TAXONOMY
            import copy
            self.data = copy.deepcopy(DEFAULT_TAXONOMY)

    def save(self):
        pass
