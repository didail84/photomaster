"""Compréhension du contenu des photos avec CLIP, 100 % local.

- Encodeur d'images : clip-ViT-B-32
- Encodeur de texte : clip-ViT-B-32-multilingual-v1 (comprend le français)

Les deux produisent des vecteurs dans le même espace : on peut comparer une photo
à une autre photo, à une phrase ou à une étiquette. Les modèles sont téléchargés
une seule fois (≈ 1,1 Go) dans le dossier « models » puis fonctionnent hors ligne.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np

from ..config import models_dir

IMAGE_MODEL = "clip-ViT-B-32"
TEXT_MODEL = "sentence-transformers/clip-ViT-B-32-multilingual-v1"


class ClipEngine:
    _inst: "ClipEngine | None" = None
    _cls_lock = threading.Lock()

    def __init__(self):
        self._img = None
        self._txt = None
        self._lock = threading.Lock()
        self.error: str | None = None
        self.backend = None  # remplaçable (tests)

    @classmethod
    def get(cls) -> "ClipEngine":
        with cls._cls_lock:
            if cls._inst is None:
                cls._inst = ClipEngine()
            return cls._inst

    # ------------------------------------------------------------------ disponibilité
    @staticmethod
    def installed() -> bool:
        try:
            import importlib.util
            return importlib.util.find_spec("sentence_transformers") is not None
        except Exception:
            return False

    def available(self) -> bool:
        if self.backend is not None:
            return True
        return self.installed() and self.error is None

    def is_loaded(self) -> bool:
        return self.backend is not None or (self._img is not None and self._txt is not None)

    def load(self) -> bool:
        """Charge (et télécharge au premier lancement) les modèles. Renvoie False en cas d'échec."""
        if self.backend is not None:
            return True
        with self._lock:
            if self._img is not None and self._txt is not None:
                return True
            try:
                os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
                cache = str(models_dir())
                os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", cache)
                os.environ.setdefault("HF_HOME", str(Path(cache) / "hf"))
                from sentence_transformers import SentenceTransformer  # type: ignore
                self._img = SentenceTransformer(IMAGE_MODEL, cache_folder=cache, device="cpu")
                self._txt = SentenceTransformer(TEXT_MODEL, cache_folder=cache, device="cpu")
                self.error = None
                return True
            except Exception as e:  # pas installé, pas de réseau au 1er lancement…
                self._img = self._txt = None
                self.error = f"{type(e).__name__}: {e}"
                return False

    def reset_error(self):
        self.error = None

    # ------------------------------------------------------------------ encodage
    def encode_images(self, images) -> np.ndarray:
        if self.backend is not None:
            return self.backend.encode_images(images)
        if not self.load():
            raise RuntimeError(self.error or "CLIP indisponible")
        v = self._img.encode(list(images), batch_size=16, convert_to_numpy=True,
                             normalize_embeddings=True, show_progress_bar=False)
        return v.astype(np.float32)

    def encode_texts(self, texts) -> np.ndarray:
        if self.backend is not None:
            return self.backend.encode_texts(texts)
        if not self.load():
            raise RuntimeError(self.error or "CLIP indisponible")
        v = self._txt.encode(list(texts), batch_size=32, convert_to_numpy=True,
                             normalize_embeddings=True, show_progress_bar=False)
        return v.astype(np.float32)


# ---------------------------------------------------------------------- étiquetage zéro-shot
class LabelIndex:
    """Vecteurs des étiquettes de la taxonomie (moyenne des descriptions), mis en cache."""

    def __init__(self, taxonomy, cache_dir: Path):
        self.taxonomy = taxonomy
        self.cache_dir = Path(cache_dir)
        self.names: list[str] = []
        self.categories: list[str] = []
        self.matrix: np.ndarray | None = None
        self.env_names: list[str] = []
        self.env_matrix: np.ndarray | None = None
        self.signature = None

    def ensure(self, engine: ClipEngine) -> bool:
        sig = self.taxonomy.signature()
        if self.matrix is not None and self.signature == sig:
            return True
        from ..taxonomy import ENVIRONMENT_PROMPTS
        path = self.cache_dir / f"labels_{sig}.npz"
        labels = self.taxonomy.labels()
        names = [l["name"] for _, l in labels]
        cats = [c for c, _ in labels]
        if path.exists():
            try:
                d = np.load(path, allow_pickle=False)
                if list(d["names"]) == names:
                    self.matrix, self.env_matrix = d["matrix"], d["env"]
                    self.names, self.categories = names, cats
                    self.env_names = list(ENVIRONMENT_PROMPTS)
                    self.signature = sig
                    return True
            except Exception:
                pass
        if not engine.available():
            return False
        rows = []
        for _, lab in labels:
            prompts = lab.get("prompts") or [lab["name"]]
            v = engine.encode_texts(prompts).mean(axis=0)
            rows.append(v / (np.linalg.norm(v) + 1e-9))
        env_rows = []
        for _, prompts in ENVIRONMENT_PROMPTS.items():
            v = engine.encode_texts(prompts).mean(axis=0)
            env_rows.append(v / (np.linalg.norm(v) + 1e-9))
        self.matrix = np.vstack(rows).astype(np.float32) if rows else np.zeros((0, 512), np.float32)
        self.env_matrix = np.vstack(env_rows).astype(np.float32)
        self.names, self.categories = names, cats
        self.env_names = list(ENVIRONMENT_PROMPTS)
        self.signature = sig
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            np.savez(path, names=np.array(names), matrix=self.matrix, env=self.env_matrix)
        except Exception:
            pass
        return True

    def classify(self, img_vecs: np.ndarray, threshold: float, max_labels: int):
        """Pour chaque image : [(étiquette, catégorie, probabilité)], environnement."""
        out = []
        if self.matrix is None or len(self.names) == 0:
            return [([], None) for _ in range(len(img_vecs))]
        sims = img_vecs @ self.matrix.T                    # N × L
        logits = sims * 100.0
        logits -= logits.max(axis=1, keepdims=True)
        probs = np.exp(logits)
        probs /= probs.sum(axis=1, keepdims=True)
        env_sims = img_vecs @ self.env_matrix.T
        for i in range(len(img_vecs)):
            order = np.argsort(-probs[i])
            chosen = []
            for rank, j in enumerate(order[:max_labels]):
                p = float(probs[i, j])
                if p >= threshold or (rank == 0 and p >= threshold / 2 and sims[i, j] > 0.2):
                    chosen.append((self.names[j], self.categories[j], round(p, 3)))
            env = self.env_names[int(np.argmax(env_sims[i]))]
            out.append((chosen, env))
        return out
