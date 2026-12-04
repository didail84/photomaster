"""Import et analyse des photos, en tâche de fond, avec reprise automatique.

Étapes (colonne photos.stage) :
    0  nouvelle photo repérée
    1  métadonnées, miniature, empreinte, qualité, couleurs, lieu
Puis, indépendamment :
    - vecteur CLIP (table embeddings.clip) et étiquettes (photos.ai_sig)
    - visages (photos.faces_done)
Une analyse interrompue reprend là où elle s'était arrêtée.
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

from . import imaging, media
from .config import ALL_EXTENSIONS
from .db import to_blob
from .geo import ReverseGeocoder
from .library import Library

Progress = Callable[[str, int, int], None]
Cancel = Callable[[], bool]

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def _noop(*a):
    pass


def _never():
    return False


# ============================================================================ scan
def scan_folders(lib: Library, progress: Progress = _noop, cancel: Cancel = _never) -> dict:
    db = lib.db
    known = {r["path"]: (r["id"], r["size"], r["mtime"], r["missing"])
             for r in db.q("SELECT id, path, size, mtime, missing FROM photos")}
    seen: set[str] = set()
    new_rows, changed, reappeared = [], [], []
    from .config import app_data_dir
    excluded = (str(lib.dir), str(app_data_dir()))
    reachable_roots = []
    seen_roots = set(lib.settings.get("folders_seen", []))
    newly_seen = []
    for root in lib.folders():
        if not os.path.isdir(root):
            continue
        first_pass = root not in seen_roots
        if first_pass:
            newly_seen.append(root)
        reachable_roots.append(str(Path(root)).rstrip("/\\") + os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            if cancel():
                return {"new": 0, "changed": 0, "missing": 0, "cancelled": True}
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("@eaDir", "$RECYCLE.BIN")
                           and not os.path.join(dirpath, d).startswith(excluded)]
            for fn in filenames:
                if fn.startswith("._") or fn.startswith("."):
                    continue
                ext = os.path.splitext(fn)[1].lower()
                if ext not in ALL_EXTENSIONS:
                    continue
                full = os.path.join(dirpath, fn)
                if full in seen:
                    continue
                seen.add(full)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                if st.st_size < 1024:
                    continue
                k = known.get(full)
                if k is None:
                    new_rows.append((full, dirpath, fn, ext, st.st_size, st.st_mtime, time.time(),
                                     1 if first_pass else 0))
                else:
                    pid, size, mtime, missing = k
                    if size != st.st_size or abs((mtime or 0) - st.st_mtime) > 1:
                        changed.append((st.st_size, st.st_mtime, pid))
                    elif missing:
                        reappeared.append((pid,))
            progress("Recherche des photos", len(seen), 0)

    db.xm("""INSERT OR IGNORE INTO photos(path, folder, filename, ext, size, mtime, added_at, reviewed, stage)
             VALUES(?,?,?,?,?,?,?,?,0)""", new_rows, commit=False)
    db.xm("""UPDATE photos SET size=?, mtime=?, stage=0, faces_done=0, ai_sig=NULL, missing=0, error=NULL
             WHERE id=?""", changed, commit=False)
    for c in changed:
        pid = c[2]
        db.x("DELETE FROM embeddings WHERE photo_id=?", (pid,), commit=False)
        db.x("DELETE FROM faces WHERE photo_id=?", (pid,), commit=False)
    db.xm("UPDATE photos SET missing=0 WHERE id=?", reappeared, commit=False)
    # photos introuvables : seulement si leur dossier racine est accessible (disque branché)
    gone = [(v[0],) for p, v in known.items()
            if p not in seen and not v[3] and any(p.startswith(r) for r in reachable_roots)]
    # photos hors de tout dossier surveillé
    roots_all = [str(Path(r)).rstrip("/\\") + os.sep for r in lib.folders()]
    gone += [(v[0],) for p, v in known.items() if not any(p.startswith(r) for r in roots_all) and not v[3]]
    db.xm("UPDATE photos SET missing=1 WHERE id=?", gone, commit=False)
    db.commit()
    if newly_seen:
        lib.settings["folders_seen"] = sorted(seen_roots | set(newly_seen))
    return {"new": len(new_rows), "changed": len(changed), "missing": len(gone), "cancelled": False}


# ============================================================================ étape 1
def _process_base(lib: Library, row, custom_places):
    path = row["path"]
    res = {"id": row["id"]}
    try:
        video = media.is_video(path)
        vinfo = {}
        if video:
            img, vinfo = media.video_probe(path)
        else:
            img = imaging.open_image(path, max_side=2048)
        meta = imaging.read_metadata(path, img)
        if video:
            vm = media.mp4_metadata(path)
            if vm["taken"]:
                meta["taken"], meta["date_source"] = vm["taken"], "exif"
            if vm["lat"] is not None:
                meta["lat"], meta["lon"], meta["alt"] = vm["lat"], vm["lon"], vm["alt"]
            meta["width"], meta["height"] = vinfo.get("width"), vinfo.get("height")
        imaging.make_thumbnail(img, lib.thumb_path(row["id"]))
        q = imaging.quality_metrics(img)
        colors, chex = imaging.dominant_colors(img)
        res.update({
            "md5": imaging.file_md5(path),
            "width": meta["width"] or img.size[0], "height": meta["height"] or img.size[1],
            "taken_at": meta["taken"].isoformat(timespec="seconds") if meta["taken"] else None,
            "taken_ts": meta["taken"].timestamp() if meta["taken"] else None,
            "date_source": meta["date_source"],
            "camera_make": meta["camera_make"], "camera_model": meta["camera_model"],
            "lens": meta["lens"], "iso": meta["iso"], "fnumber": meta["fnumber"],
            "exposure": meta["exposure"], "focal": meta["focal"],
            "lat": meta["lat"], "lon": meta["lon"], "alt": meta["alt"],
            "phash": imaging.perceptual_hash(img),
            "blur": q["blur"], "brightness": q["brightness"], "overexposed": q["overexposed"],
            "colors": ",".join(colors), "color_hex": chex,
            "size": meta["size"], "mtime": meta["mtime"],
            "error": None,
            "media_type": "video" if video else "photo",
            "duration": vinfo.get("duration"),
            "geo_source": "exif" if meta["lat"] is not None else None,
        })
        xmp_packet = None
        if not video:
            xmp_packet = media.read_xmp_packet(path)
            res.update(media.drone_info(xmp_packet, meta["camera_make"]))
            w, h = res["width"] or 0, res["height"] or 0
            res["is_pano"] = 1 if ((xmp_packet and "equirectangular" in xmp_packet.lower())
                                   or (h and abs(w / h - 2.0) < 0.02 and w >= 3000)) else 0
            try:
                from . import xmp as xmpmod
                res["_xmp"] = xmpmod.read_existing(path)
            except Exception:
                res["_xmp"] = None
        from . import sources
        res["software"] = meta.get("software")
        res["source"] = sources.detect(path, meta["camera_make"], meta["camera_model"], meta.get("software"),
                                       meta["date_source"] == "exif", video, bool(res.get("is_drone")),
                                       res["width"], res["height"])
        if meta["lat"] is not None:
            try:
                g = ReverseGeocoder.get().lookup(meta["lat"], meta["lon"], custom_places)
                res.update({"place_city": g["city"], "place_dept": g["dept"], "place_region": g["region"],
                            "place_country": g["country"], "place_poi": g["poi"]})
            except Exception:
                pass
        res["_basic"] = imaging.basic_vector(img)
    except Exception as e:
        res["error"] = f"{type(e).__name__}: {e}"[:300]
    return res


def _import_xmp(lib: Library, pid: int, data: dict):
    """Reprend les mots-clés / note / description écrits par un autre logiciel (une seule fois)."""
    db = lib.db
    p = db.q1("SELECT xmp_read, rating, note FROM photos WHERE id=?", (pid,))
    if p is None or p["xmp_read"]:
        return
    tax = lib.taxonomy
    for t in data.get("tags") or []:
        if db.q1("SELECT 1 FROM persons WHERE name=?", (t,)):
            continue            # les noms de personnes sont gérés par la reconnaissance de visages
        tid = db.tag_id(t, tax.category_of(t))
        db.x("INSERT OR IGNORE INTO photo_tags(photo_id, tag_id, score, source) VALUES(?,?,1.0,'manual')",
             (pid, tid), commit=False)
    fields = {"xmp_read": 1}
    if data.get("rating") and not p["rating"]:
        fields["rating"] = data["rating"]
    if data.get("description") and not p["note"]:
        fields["note"] = data["description"]
    db.update_photo(pid, commit=False, **fields)


def run_base(lib: Library, progress: Progress = _noop, cancel: Cancel = _never) -> int:
    db = lib.db
    rows = db.q("SELECT id, path FROM photos WHERE stage=0 AND missing=0 ORDER BY id")
    total = len(rows)
    if not total:
        return 0
    custom = lib.custom_places()
    from . import perf
    from .config import AppSettings
    workers = perf.analysis_workers(AppSettings())
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for start in range(0, total, 32):
            if cancel():
                break
            chunk = rows[start:start + 32]
            for res in ex.map(lambda r: _process_base(lib, r, custom), chunk):
                pid = res.pop("id")
                basic = res.pop("_basic", None)
                xmp_data = res.pop("_xmp", None)
                if res.get("error"):
                    db.update_photo(pid, commit=False, stage=1, error=res["error"])
                else:
                    db.update_photo(pid, commit=False, stage=1, **res)
                    db.set_embedding(pid, basic=basic, commit=False)
                    if xmp_data:
                        _import_xmp(lib, pid, xmp_data)
                done += 1
            db.commit()
            progress("Lecture des photos", done, total)
    return done


# ============================================================================ étape IA contenu
def run_clip(lib: Library, progress: Progress = _noop, cancel: Cancel = _never) -> int:
    from .ai.clip_engine import ClipEngine
    if not lib.settings.get("ai_content", True):
        return 0
    engine = ClipEngine.get()
    if not engine.available():
        return 0
    db = lib.db
    rows = db.q("""SELECT p.id FROM photos p LEFT JOIN embeddings e ON e.photo_id=p.id
                   WHERE p.stage>=1 AND p.error IS NULL AND p.missing=0 AND e.clip IS NULL ORDER BY p.id""")
    total = len(rows)
    if total:
        progress("Chargement du modèle IA (1er lancement : téléchargement)", 0, total)
        if not engine.load():
            return 0
    done = 0
    for start in range(0, total, 32):
        if cancel():
            break
        chunk = rows[start:start + 32]
        imgs, ids = [], []
        for r in chunk:
            tp = lib.thumb_path(r["id"])
            try:
                with Image.open(tp) as im:
                    imgs.append(im.convert("RGB"))
                ids.append(r["id"])
            except Exception:
                continue
        if imgs:
            vecs = engine.encode_images(imgs)
            for pid, v in zip(ids, vecs):
                db.set_embedding(pid, clip=v, commit=False)
                db.update_photo(pid, commit=False, quality_score=None)   # note esthétique à recalculer
            db.commit()
        done += len(chunk)
        progress("Analyse du contenu (IA)", done, total)
    retag(lib, progress, cancel)
    return done


def retag(lib: Library, progress: Progress = _noop, cancel: Cancel = _never, force=False) -> int:
    """(Re)calcule les étiquettes automatiques à partir des vecteurs déjà stockés."""
    from .ai.clip_engine import ClipEngine
    engine = ClipEngine.get()
    db = lib.db
    idx = lib.label_index
    try:
        if not idx.ensure(engine):
            return 0
    except Exception:
        return 0
    sig = idx.signature
    cond = "" if force else "AND (p.ai_sig IS NULL OR p.ai_sig<>?)"
    params = () if force else (sig,)
    rows = db.q(f"""SELECT p.id, e.clip FROM photos p JOIN embeddings e ON e.photo_id=p.id
                    WHERE e.clip IS NOT NULL {cond}""", params)
    total = len(rows)
    thr = float(lib.settings.get("tag_threshold", 0.12))
    mx = int(lib.settings.get("tag_max", 5))
    tag_ids = {}
    for cat, lab in lib.taxonomy.labels():
        tag_ids[lab["name"]] = db.tag_id(lab["name"], cat)
    db.commit()
    done = 0
    for start in range(0, total, 256):
        if cancel():
            break
        chunk = rows[start:start + 256]
        mat = np.vstack([np.frombuffer(r["clip"], dtype=np.float32) for r in chunk])
        results = idx.classify(mat, thr, mx)
        for r, (labels, env) in zip(chunk, results):
            pid = r["id"]
            db.x("DELETE FROM photo_tags WHERE photo_id=? AND source='auto'", (pid,), commit=False)
            blocked = {x[0] for x in db.q("SELECT tag_id FROM photo_tags WHERE photo_id=?", (pid,))}
            for name, cat, p in labels:
                tid = tag_ids.get(name)
                if tid and tid not in blocked:
                    db.x("INSERT OR IGNORE INTO photo_tags(photo_id, tag_id, score, source) VALUES(?,?,?,'auto')",
                         (pid, tid, p), commit=False)
            db.update_photo(pid, commit=False, ai_sig=sig, environment=env)
        db.commit()
        done += len(chunk)
        progress("Classement automatique", done, total)
    # étiquettes supprimées de la taxonomie
    valid = set(tag_ids.values())
    stale = [r["id"] for r in db.q("SELECT id FROM tags WHERE category IS NOT NULL")
             if r["id"] not in valid]
    for tid in stale:
        db.x("DELETE FROM photo_tags WHERE tag_id=? AND source='auto'", (tid,), commit=False)
    db.commit()
    return done


# ============================================================================ visages
def run_faces(lib: Library, progress: Progress = _noop, cancel: Cancel = _never) -> int:
    from .ai.faces import FaceEngine, cluster_faces
    if not lib.settings.get("ai_faces", True):
        return 0
    engine = FaceEngine.get()
    if not engine.available():
        return 0
    db = lib.db
    rows = db.q("""SELECT id, path, media_type FROM photos WHERE stage>=1 AND error IS NULL AND missing=0
                   AND faces_done=0 ORDER BY id""")
    total = len(rows)
    min_score = float(lib.settings.get("face_min_score", 0.85))
    from .ai.aesthetic import eyes_open_count
    done = 0
    for r in rows:
        if cancel():
            break
        try:
            src = str(lib.thumb_path(r["id"])) if r["media_type"] == "video" else r["path"]
            img = imaging.open_image(src, max_side=1280)
            faces = engine.analyze(img, min_score=min_score)
        except Exception:
            faces = []
        db.x("DELETE FROM faces WHERE photo_id=?", (r["id"],), commit=False)
        inserted = []
        for bbox, score, emb, crop in faces:
            fid = db.x("""INSERT INTO faces(photo_id, x, y, w, h, score, embedding) VALUES(?,?,?,?,?,?,?)""",
                       (r["id"], *bbox, score, to_blob(emb)), commit=False).lastrowid
            fp = lib.face_path(fid)
            fp.parent.mkdir(parents=True, exist_ok=True)
            crop.save(fp, "JPEG", quality=88)
            db.x("UPDATE faces SET crop_path=? WHERE id=?", (str(fp), fid), commit=False)
            inserted.append((fid, bbox, score))
        # yeux fermés : visage assez grand et de face, aucun œil ouvert détecté
        closed = 0
        for fid, bbox, score in inserted:
            if bbox[2] >= 0.08 and score >= 0.9:
                n = eyes_open_count(str(lib.face_path(fid)))
                if n == 0:
                    closed = 1
        db.update_photo(r["id"], commit=False, faces_done=1, eyes_closed=closed, quality_score=None)
        done += 1
        if done % 10 == 0 or done == total:
            db.commit()
            progress("Détection des visages", done, total)
    db.commit()
    if total:
        progress("Regroupement des visages", 0, 0)
        cluster_faces(db, float(lib.settings.get("face_match", 0.42)),
                      float(lib.settings.get("face_cluster", 0.48)))
    return done


# ============================================================================ description
def describe_photo(lib: Library, pid: int) -> str:
    db = lib.db
    p = db.photo(pid)
    if p is None:
        return ""
    tags = [t["name"] for t in db.photo_tags(pid)]
    persons = [r["name"] for r in db.q("""SELECT DISTINCT pe.name FROM faces f JOIN persons pe ON pe.id=f.person_id
                                          WHERE f.photo_id=? AND pe.name IS NOT NULL AND pe.hidden=0""", (pid,))]
    sentences = []
    head = ", ".join(tags[:4]) if tags else "Photo"
    if p["environment"]:
        head += f", en {p['environment'].lower()}"
    sentences.append(head)
    if p["place_poi"] or p["place_city"]:
        lieu = p["place_poi"] or p["place_city"]
        if p["place_dept"]:
            lieu += f" ({p['place_dept']})"
        sentences.append(f"Lieu : {lieu}")
    if p["taken_at"] and p["date_source"] != "fichier":
        d = datetime.fromisoformat(p["taken_at"])
        sentences.append(f"Prise le {d.day} {MOIS[d.month - 1]} {d.year}")
    if persons:
        sentences.append("Avec " + (", ".join(persons[:-1]) + " et " + persons[-1] if len(persons) > 1 else persons[0]))
    if p["colors"]:
        sentences.append("Couleurs dominantes : " + p["colors"].replace(",", ", "))
    s = ". ".join(sentences) + "."
    return s[0].upper() + s[1:]


def run_descriptions(lib: Library, progress: Progress = _noop, cancel: Cancel = _never) -> int:
    if not lib.settings.get("ai_description", False):
        return 0
    db = lib.db
    rows = db.q("SELECT id FROM photos WHERE stage>=1 AND missing=0 AND description IS NULL")
    for i, r in enumerate(rows):
        if cancel():
            break
        db.update_photo(r["id"], commit=False, description=describe_photo(lib, r["id"]))
        if i % 200 == 0:
            db.commit()
            progress("Rédaction des descriptions", i, len(rows))
    db.commit()
    return len(rows)


# ============================================================================ tout
def run_extras(lib: Library, progress: Progress = _noop, cancel: Cancel = _never) -> dict:
    """Étapes v2 : note de qualité, position estimée, lecture du texte, règles."""
    from . import geotag, ocr, rules
    from .ai.aesthetic import compute_scores
    from . import sources, duplicates
    out = {}
    out["sources"] = sources.backfill(lib)
    from . import recup, species
    out["recuperees"] = recup.mark_recovered(lib)
    if lib.kind == "chantier" or lib.db.scalar("SELECT COUNT(*) FROM species", default=0):
        species.ensure_base(lib)
    if not cancel():
        progress("Recherche des originaux des photos reçues", 0, 0)
        out["copies"] = duplicates.link_copies(lib, progress=progress, cancel=cancel)
    progress("Note de qualité des photos", 0, 0)
    out["scores"] = compute_scores(lib)
    if not cancel() and lib.settings.get("geo_neighbors", True):
        out["geo_voisines"] = geotag.from_neighbors(lib, float(lib.settings.get("geo_neighbor_minutes", 15)))
    if not cancel():
        out["ocr"] = ocr.run(lib, progress, cancel)
    if not cancel() and lib.settings.get("rules_auto", True):
        out["rules"] = rules.run_all(lib)
    # notes vocales trouvées dans les dossiers surveillés + transcription
    from . import voice, checklists
    if not cancel() and lib.settings.get("voice_from_folders", True):
        files = []
        for root in lib.folders():
            if os.path.isdir(root):
                for dirpath, dirnames, filenames in os.walk(root):
                    dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                    files += [os.path.join(dirpath, f) for f in filenames
                              if os.path.splitext(f)[1].lower() in voice.AUDIO_EXT and not f.startswith(".")]
        if files:
            out["voix"] = voice.import_files(lib, files, float(lib.settings.get("voice_minutes", 10)))
    if not cancel():
        out["transcriptions"] = voice.transcribe_pending(lib, progress, cancel)
    if not cancel() and lib.settings.get("checklist_auto", True):
        n = 0
        for r in lib.db.q("SELECT DISTINCT chantier_id FROM checklist_items"):
            n += checklists.auto_match(lib, r[0])
        out["photos_obligatoires"] = n
    return out


def run_all(lib: Library, progress: Progress = _noop, cancel: Cancel = _never, scan=True) -> dict:
    from .chantiers import auto_assign
    out = {}
    if scan:
        out["scan"] = scan_folders(lib, progress, cancel)
    if not cancel():
        out["base"] = run_base(lib, progress, cancel)
    if not cancel():
        out["clip"] = run_clip(lib, progress, cancel)
    if not cancel():
        out["faces"] = run_faces(lib, progress, cancel)
    if not cancel():
        out["chantiers"] = auto_assign(lib)
    if not cancel():
        out.update(run_extras(lib, progress, cancel))
    if not cancel():
        out["chantiers"] = auto_assign(lib)      # positions estimées, copies datées par leur original…
    if not cancel():
        out["descriptions"] = run_descriptions(lib, progress, cancel)
    return out


def pending_counts(lib: Library) -> dict:
    db = lib.db
    return {
        "base": db.scalar("SELECT COUNT(*) FROM photos WHERE stage=0 AND missing=0", default=0),
        "clip": db.scalar("""SELECT COUNT(*) FROM photos p LEFT JOIN embeddings e ON e.photo_id=p.id
                             WHERE p.stage>=1 AND p.error IS NULL AND p.missing=0 AND e.clip IS NULL""", default=0),
        "faces": db.scalar("""SELECT COUNT(*) FROM photos WHERE stage>=1 AND error IS NULL AND missing=0
                              AND faces_done=0""", default=0),
    }
