"""Lecture du texte présent sur les photos (OCR local, RapidOCR / ONNX, modèles inclus).

Bons de livraison, étiquettes de tuyaux, panneaux de chantier, plaques, fiches produits…
deviennent trouvables par la recherche.
"""
from __future__ import annotations

import re
import threading

import numpy as np

from . import imaging

DOC_TAGS = ("Document", "Capture d'écran", "Canalisations")


class OcrEngine:
    _inst = None
    _lock = threading.Lock()

    def __init__(self):
        self.engine = None
        self.error = None
        self._run_lock = threading.Lock()
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore
            self.engine = RapidOCR()
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"

    @classmethod
    def get(cls) -> "OcrEngine":
        with cls._lock:
            if cls._inst is None:
                cls._inst = OcrEngine()
            return cls._inst

    def available(self) -> bool:
        return self.engine is not None

    def read(self, path: str, max_side: int = 1600) -> str:
        if not self.engine:
            return ""
        img = imaging.open_image(path, max_side=max_side)
        with self._run_lock:
            res, _ = self.engine(np.asarray(img))
        if not res:
            return ""
        lines = []
        for box, text, score in res:
            try:
                if float(score) < 0.6:
                    continue
            except (TypeError, ValueError):
                pass
            t = re.sub(r"\s+", " ", str(text)).strip()
            if len(t) >= 2:
                lines.append(t)
        return "\n".join(lines)


def candidates(lib, mode: str):
    """Photos à lire : toutes, ou seulement celles qui ressemblent à des documents."""
    db = lib.db
    base = "p.stage>=1 AND p.error IS NULL AND p.missing=0 AND p.ocr_done=0 AND p.media_type='photo'"
    if mode == "all":
        return [r[0] for r in db.q(f"SELECT p.id FROM photos p WHERE {base} ORDER BY p.id")]
    if mode == "documents":
        has_clip = db.scalar("SELECT COUNT(*) FROM embeddings WHERE clip IS NOT NULL", default=0) > 0
        if not has_clip:
            # sans IA de contenu : repérage rapide du texte sur la miniature (voir run)
            return [r[0] for r in db.q(f"SELECT p.id FROM photos p WHERE {base} ORDER BY p.id")]
        marks = ",".join("?" * len(DOC_TAGS))
        return [r[0] for r in db.q(f"""SELECT DISTINCT p.id FROM photos p JOIN photo_tags pt ON pt.photo_id=p.id
                                       JOIN tags t ON t.id=pt.tag_id WHERE {base} AND pt.source<>'removed'
                                       AND t.name IN ({marks})""", DOC_TAGS)]
    return []


def run(lib, progress=lambda *a: None, cancel=lambda: False, ids=None) -> int:
    mode = lib.settings.get("ocr_mode", "documents")
    if ids is None:
        if mode == "off":
            return 0
        ids = candidates(lib, mode)
    if not ids:
        return 0
    eng = OcrEngine.get()
    if not eng.available():
        return 0
    db = lib.db
    quick = mode == "documents" and db.scalar("SELECT COUNT(*) FROM embeddings WHERE clip IS NOT NULL", default=0) == 0
    for i, pid in enumerate(ids):
        if cancel():
            break
        p = db.photo(pid)
        try:
            txt = ""
            # repérage rapide sur la miniature : on ne lit en détail que s'il y a vraiment du texte
            if not quick or len(eng.read(str(lib.thumb_path(pid)), max_side=400).replace("\n", "")) >= 8:
                txt = eng.read(p["path"])
        except Exception:
            txt = ""
        db.update_photo(pid, commit=(i % 10 == 0), ocr_text=txt or None, ocr_done=1)
        progress("Lecture du texte des photos", i + 1, len(ids))
    db.commit()
    return len(ids)
