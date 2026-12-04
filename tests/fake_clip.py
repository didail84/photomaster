"""Faux moteur CLIP pour les tests (sans téléchargement de modèle).

Images : signature visuelle simple projetée en 512 dimensions.
Textes : vecteur pseudo-aléatoire déterministe par texte.
"""
import hashlib

import numpy as np

from photomaster import imaging

_rng = np.random.default_rng(0)
_PROJ = _rng.standard_normal((192, 512)).astype(np.float32)


class FakeClip:
    def encode_images(self, images):
        out = []
        for im in images:
            v = imaging.basic_vector(im) @ _PROJ
            out.append(v / np.linalg.norm(v))
        return np.vstack(out).astype(np.float32)

    def encode_texts(self, texts):
        out = []
        for t in texts:
            seed = int(hashlib.md5(t.encode()).hexdigest()[:8], 16)
            v = np.random.default_rng(seed).standard_normal(512).astype(np.float32)
            out.append(v / np.linalg.norm(v))
        return np.vstack(out)
