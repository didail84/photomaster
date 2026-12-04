"""Détection (YuNet) et reconnaissance (SFace) de visages, 100 % local via OpenCV.

Les deux modèles ONNX (≈ 39 Mo) sont fournis dans assets/models.
"""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
from PIL import Image

from ..config import resource_dir, models_dir
from ..db import Database, to_blob, from_blob

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None

DET_FILE = "face_detection_yunet_2023mar.onnx"
REC_FILE = "face_recognition_sface_2021dec.onnx"
DET_URL = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/" + DET_FILE
REC_URL = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/" + REC_FILE


def _model_path(name: str) -> Path | None:
    for base in (resource_dir() / "models", models_dir()):
        p = base / name
        if p.exists() and p.stat().st_size > 10_000:
            return p
    return None


def download_face_models() -> bool:
    import urllib.request
    ok = True
    for name, url in ((DET_FILE, DET_URL), (REC_FILE, REC_URL)):
        if _model_path(name):
            continue
        try:
            urllib.request.urlretrieve(url, models_dir() / name)
        except Exception:
            ok = False
    return ok


class FaceEngine:
    _inst = None
    _cls_lock = threading.Lock()

    def __init__(self):
        self._lock = threading.Lock()
        self.det = self.rec = None
        self.error = None
        if cv2 is None:
            self.error = "OpenCV non installé"
            return
        det, rec = _model_path(DET_FILE), _model_path(REC_FILE)
        if not det or not rec:
            download_face_models()
            det, rec = _model_path(DET_FILE), _model_path(REC_FILE)
        if not det or not rec:
            self.error = "Modèles de visages introuvables"
            return
        try:
            self.det = cv2.FaceDetectorYN.create(str(det), "", (320, 320), 0.7, 0.3, 5000)
            self.rec = cv2.FaceRecognizerSF.create(str(rec), "")
        except Exception as e:
            self.error = str(e)

    @classmethod
    def get(cls) -> "FaceEngine":
        with cls._cls_lock:
            if cls._inst is None:
                cls._inst = FaceEngine()
            return cls._inst

    def available(self) -> bool:
        return self.det is not None and self.rec is not None

    def analyze(self, img: Image.Image, min_score: float = 0.85, max_side: int = 1280):
        """Renvoie [(bbox normalisée (x,y,w,h), score, embedding 128, vignette PIL)]."""
        if not self.available():
            return []
        im = img.copy()
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side))
        arr = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
        h, w = arr.shape[:2]
        out = []
        with self._lock:
            self.det.setInputSize((w, h))
            _, faces = self.det.detect(arr)
            if faces is None:
                return []
            for f in faces:
                score = float(f[14])
                fw, fh = float(f[2]), float(f[3])
                if score < min_score or min(fw, fh) < 28:
                    continue
                try:
                    aligned = self.rec.alignCrop(arr, f)
                    feat = self.rec.feature(aligned).flatten().astype(np.float32)
                except Exception:
                    continue
                feat /= (np.linalg.norm(feat) + 1e-9)
                x, y = float(f[0]), float(f[1])
                # vignette carrée avec marge
                cx, cy, side = x + fw / 2, y + fh / 2, max(fw, fh) * 1.5
                box = (int(max(0, cx - side / 2)), int(max(0, cy - side / 2)),
                       int(min(w, cx + side / 2)), int(min(h, cy + side / 2)))
                crop = im.crop(box).resize((160, 160), Image.LANCZOS)
                bbox = (max(0.0, x / w), max(0.0, y / h), min(1.0, fw / w), min(1.0, fh / h))
                out.append((bbox, score, feat, crop))
        return out


# ---------------------------------------------------------------------- regroupement
def _norm_rows(m: np.ndarray) -> np.ndarray:
    return m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-9)


def recompute_person(db: Database, person_id: int, commit=True):
    rows = db.q("SELECT id, embedding, score FROM faces WHERE person_id=? AND ignored=0", (person_id,))
    if not rows:
        db.x("DELETE FROM persons WHERE id=? AND (name IS NULL OR name='')", (person_id,), commit=commit)
        db.x("UPDATE persons SET centroid=NULL, cover_face_id=NULL WHERE id=?", (person_id,), commit=commit)
        return
    m = _norm_rows(np.vstack([from_blob(r["embedding"]) for r in rows]))
    c = m.mean(axis=0)
    c /= (np.linalg.norm(c) + 1e-9)
    cover = db.scalar("SELECT cover_face_id FROM persons WHERE id=?", (person_id,))
    ids = {r["id"] for r in rows}
    if cover not in ids:
        cover = max(rows, key=lambda r: r["score"] or 0)["id"]
    db.x("UPDATE persons SET centroid=?, cover_face_id=? WHERE id=?", (to_blob(c), cover, person_id), commit=commit)


def cluster_faces(db: Database, match_thr: float = 0.42, cluster_thr: float = 0.48) -> dict:
    """Rattache les nouveaux visages aux personnes connues, puis regroupe les inconnus."""
    persons = db.q("SELECT id, centroid FROM persons WHERE centroid IS NOT NULL")
    p_ids = [r["id"] for r in persons]
    p_mat = _norm_rows(np.vstack([from_blob(r["centroid"]) for r in persons])) if persons else None

    faces = db.q("""SELECT id, embedding FROM faces
                    WHERE person_id IS NULL AND ignored=0 AND locked=0 AND embedding IS NOT NULL""")
    if not faces:
        return {"assigned": 0, "new_persons": 0}
    f_ids = [r["id"] for r in faces]
    f_mat = _norm_rows(np.vstack([from_blob(r["embedding"]) for r in faces]))

    touched: set[int] = set()
    assigned = 0
    remaining = list(range(len(f_ids)))
    if p_mat is not None and len(p_ids):
        sims = f_mat @ p_mat.T
        best = sims.argmax(axis=1)
        remaining = []
        upd = []
        for i in range(len(f_ids)):
            if sims[i, best[i]] >= match_thr:
                upd.append((p_ids[best[i]], f_ids[i]))
                touched.add(p_ids[best[i]])
            else:
                remaining.append(i)
        db.xm("UPDATE faces SET person_id=? WHERE id=?", upd, commit=False)
        assigned = len(upd)

    # regroupement « leader » des visages inconnus
    clusters: list[list[int]] = []
    centroids: list[np.ndarray] = []
    for i in remaining:
        v = f_mat[i]
        if centroids:
            s = np.vstack(centroids) @ v
            j = int(s.argmax())
            if s[j] >= cluster_thr:
                clusters[j].append(i)
                c = f_mat[clusters[j]].mean(axis=0)
                centroids[j] = c / (np.linalg.norm(c) + 1e-9)
                continue
        clusters.append([i])
        centroids.append(v.copy())

    new_persons = 0
    now = db.now()
    for members in clusters:
        if len(members) < 2:
            continue
        pid = db.x("INSERT INTO persons(name, hidden, created_at) VALUES(NULL, 0, ?)", (now,), commit=False).lastrowid
        db.xm("UPDATE faces SET person_id=? WHERE id=?", [(pid, f_ids[i]) for i in members], commit=False)
        touched.add(pid)
        new_persons += 1
    for pid in touched:
        recompute_person(db, pid, commit=False)
    db.commit()
    return {"assigned": assigned, "new_persons": new_persons}


def merge_persons(db: Database, keep_id: int, other_id: int):
    if keep_id == other_id:
        return
    keep = db.q1("SELECT name FROM persons WHERE id=?", (keep_id,))
    other = db.q1("SELECT name FROM persons WHERE id=?", (other_id,))
    if not keep or not other:
        return
    db.x("UPDATE faces SET person_id=? WHERE person_id=?", (keep_id, other_id), commit=False)
    if not keep["name"] and other["name"]:
        db.x("UPDATE persons SET name=? WHERE id=?", (other["name"], keep_id), commit=False)
    db.x("DELETE FROM persons WHERE id=?", (other_id,), commit=False)
    recompute_person(db, keep_id, commit=False)
    db.commit()


def person_label(row) -> str:
    return row["name"] if row["name"] else f"Personne n°{row['id']}"
