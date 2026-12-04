"""Note de qualité d'une photo et tri des rafales (choisir la meilleure).

La note (0 à 100) combine :
  - la netteté (variance du laplacien),
  - l'exposition (ni trop sombre, ni brûlée),
  - les yeux fermés sur les visages détectés (pénalité),
  - si l'IA est installée : une appréciation esthétique (CLIP, « belle photo » vs « photo ratée »).
"""
from __future__ import annotations

import math
import os

import numpy as np

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None

GOOD = ["une belle photo nette et bien composée", "une photo professionnelle de qualité"]
BAD = ["une photo floue et ratée", "une photo mal cadrée, sombre ou surexposée"]

_eye = None


def eyes_open_count(face_crop_path: str) -> int | None:
    """Nombre d'yeux ouverts détectés sur la vignette du visage (None si indéterminable)."""
    global _eye
    if cv2 is None:
        return None
    if _eye is None:
        _eye = False
        try:
            p = os.path.join(cv2.data.haarcascades, "haarcascade_eye.xml")
            c = cv2.CascadeClassifier(p) if os.path.exists(p) else None
            if c is not None and not c.empty():
                _eye = c
        except Exception:
            pass
    if _eye is False:
        return None
    img = cv2.imread(face_crop_path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    h = img.shape[0]
    top = img[int(h * 0.2):int(h * 0.6), :]
    top = cv2.equalizeHist(top)
    eyes = _eye.detectMultiScale(top, scaleFactor=1.1, minNeighbors=4, minSize=(12, 12))
    return len(eyes)


def base_score(blur, brightness, overexposed, eyes_closed) -> float:
    sharp = min(1.0, math.log1p(max(0.0, blur or 0)) / math.log1p(800))
    expo = 1.0 - min(1.0, abs((brightness or 128) - 125) / 125)
    burn = min(1.0, (overexposed or 0) * 3)
    s = 0.55 * sharp + 0.35 * expo + 0.10 * (1 - burn)
    if eyes_closed:
        s -= 0.25
    return max(0.0, min(1.0, s))


def compute_scores(lib, only_missing: bool = True) -> int:
    db = lib.db
    cond = "AND quality_score IS NULL" if only_missing else ""
    rows = db.q(f"""SELECT id, blur, brightness, overexposed, eyes_closed FROM photos
                    WHERE stage>=1 AND error IS NULL {cond}""")
    if not rows:
        return 0
    aest = {}
    try:
        from .clip_engine import ClipEngine
        eng = ClipEngine.get()
        ids, mat = db.load_matrix("clip", [r["id"] for r in rows])
        if len(ids) and eng.available():
            good = eng.encode_texts(GOOD).mean(axis=0)
            bad = eng.encode_texts(BAD).mean(axis=0)
            delta = mat @ (good - bad)
            # normalisation robuste 0..1
            lo, hi = np.percentile(delta, 5), np.percentile(delta, 95)
            span = max(1e-6, hi - lo)
            for pid, d in zip(ids, delta):
                aest[pid] = float(min(1, max(0, (d - lo) / span)))
    except Exception:
        aest = {}
    upd = []
    for r in rows:
        s = base_score(r["blur"], r["brightness"], r["overexposed"], r["eyes_closed"])
        if r["id"] in aest:
            s = 0.7 * s + 0.3 * aest[r["id"]]
        upd.append((round(s * 100, 1), r["id"]))
    db.xm("UPDATE photos SET quality_score=? WHERE id=?", upd)
    return len(upd)


def bursts(lib, seconds: float = 3.0) -> list[list[int]]:
    """Rafales : photos du même appareil prises à moins de `seconds` d'intervalle."""
    db = lib.db
    rows = db.q("""SELECT id, taken_ts, camera_model, folder FROM photos
                   WHERE missing=0 AND is_rejected=0 AND media_type='photo' AND date_source='exif'
                   AND taken_ts IS NOT NULL ORDER BY camera_model, folder, taken_ts""")
    groups, cur = [], []
    for r in rows:
        if cur and r["camera_model"] == cur[-1]["camera_model"] and r["folder"] == cur[-1]["folder"] \
                and r["taken_ts"] - cur[-1]["taken_ts"] <= seconds:
            cur.append(r)
        else:
            if len(cur) >= 2:
                groups.append([x["id"] for x in cur])
            cur = [r]
    if len(cur) >= 2:
        groups.append([x["id"] for x in cur])
    groups.sort(key=lambda g: -len(g))
    return groups


def best_in(lib, ids: list[int]) -> int:
    rows = lib.db.q(f"SELECT id, quality_score, blur FROM photos WHERE id IN ({','.join('?' * len(ids))})", ids)
    rows = sorted(rows, key=lambda r: ((r["quality_score"] or 0), r["blur"] or 0), reverse=True)
    return rows[0]["id"] if rows else ids[0]
