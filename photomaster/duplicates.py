"""Doublons exacts, quasi-doublons (rafales, recadrages, recompressions) et photos ratées."""
from __future__ import annotations

from typing import Callable

import numpy as np

from .library import Library


class UnionFind:
    def __init__(self):
        self.p = {}

    def find(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra

    def groups(self):
        g = {}
        for k in list(self.p):
            g.setdefault(self.find(k), []).append(k)
        return [v for v in g.values() if len(v) > 1]


def _popcount64(x: np.ndarray) -> np.ndarray:
    if hasattr(np, "bitwise_count"):
        return np.bitwise_count(x)
    b = x.view(np.uint8).reshape(*x.shape, 8)
    table = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)
    return table[b].sum(axis=-1)


def best_of(lib: Library, ids: list[int]) -> int:
    """Photo à garder : l'original (appareil, téléphone) plutôt qu'une copie WhatsApp ou une capture,
    puis la date EXIF d'origine, la plus grande, la plus nette, la plus lourde."""
    from .sources import SOURCE_RANK
    rows = lib.db.q(f"""SELECT id, width, height, blur, size, source, date_source FROM photos
                        WHERE id IN ({','.join('?' * len(ids))})""", ids)
    rows = sorted(rows, key=lambda r: (-SOURCE_RANK.get(r["source"] or "inconnue", 5),
                                       1 if r["date_source"] == "exif" else 0,
                                       (r["width"] or 0) * (r["height"] or 0), r["blur"] or 0, r["size"] or 0),
                  reverse=True)
    return rows[0]["id"] if rows else ids[0]


COPY_SOURCES = ("whatsapp", "messagerie", "reseau", "mail", "telechargement", "capture", "inconnue", "retouche")


def link_copies(lib: Library, max_dist: int | None = None, progress=lambda *a: None, cancel=lambda: False) -> dict:
    """Retrouve l'original des photos reçues (WhatsApp, messageries, e-mail, téléchargements…).

    Une copie WhatsApp est recompressée, réduite et privée de sa date et de son GPS : on la compare
    à toute la bibliothèque par empreinte visuelle (pHash), puis on reprend la date et la position
    de l'original. Seules les photos pas encore vérifiées sont traitées (rapide à chaque import).
    """
    from .sources import SOURCE_RANK
    db = lib.db
    max_dist = int(lib.settings.get("dup_phash_distance", 6) if max_dist is None else max_dist)
    marks = ",".join("?" * len(COPY_SOURCES))
    todo = db.q(f"""SELECT id, phash, source, width, height FROM photos WHERE copy_checked=0 AND phash IS NOT NULL
                    AND missing=0 AND media_type='photo' AND source IN ({marks})""", COPY_SOURCES)
    if not todo:
        return {"checked": 0, "linked": 0}
    ref = db.q("""SELECT id, phash, source, width, height, date_source FROM photos WHERE phash IS NOT NULL
                  AND missing=0 AND media_type='photo'""")
    if not ref:
        return {"checked": 0, "linked": 0}
    rid = np.array([r["id"] for r in ref])
    rh = np.array([r["phash"] for r in ref], dtype=np.int64).view(np.uint64)
    rrank = np.array([SOURCE_RANK.get(r["source"] or "inconnue", 5) for r in ref])
    rpix = np.array([(r["width"] or 0) * (r["height"] or 0) for r in ref])
    rexif = np.array([1 if r["date_source"] == "exif" else 0 for r in ref])
    linked = 0
    for k, t in enumerate(todo):
        if cancel():
            break
        h = np.array([t["phash"]], dtype=np.int64).view(np.uint64)[0]
        d = _popcount64(rh ^ h)
        my_rank = SOURCE_RANK.get(t["source"] or "inconnue", 5)
        my_pix = (t["width"] or 0) * (t["height"] or 0)
        # candidat original : visuellement identique, meilleure provenance ou plus grande résolution
        ok = (d <= max_dist) & (rid != t["id"]) & ((rrank < my_rank) | ((rrank == my_rank) & (rpix > my_pix)))
        idx = np.nonzero(ok)[0]
        orig = None
        if len(idx):
            best = sorted(idx, key=lambda i: (d[i], rrank[i], -rexif[i], -rpix[i]))[0]
            orig = int(rid[best])
        db.update_photo(t["id"], commit=False, copy_checked=1, copy_of=orig)
        if orig:
            linked += 1
            inherit_from_original(lib, t["id"], orig, commit=False)
        if k % 200 == 0:
            progress("Recherche des originaux des photos reçues", k + 1, len(todo))
    db.commit()
    return {"checked": len(todo), "linked": linked}


def inherit_from_original(lib: Library, copy_id: int, orig_id: int, commit=True):
    """La copie reprend la date et la position GPS réelles de l'original."""
    db = lib.db
    c, o = db.photo(copy_id), db.photo(orig_id)
    if c is None or o is None:
        return
    fields = {}
    if c["date_source"] != "exif" and o["date_source"] == "exif" and o["taken_at"]:
        fields.update(taken_at=o["taken_at"], taken_ts=o["taken_ts"], date_source="original")
    if c["lat"] is None and o["lat"] is not None:
        fields.update(lat=o["lat"], lon=o["lon"], alt=o["alt"], geo_source="original",
                      place_city=o["place_city"], place_dept=o["place_dept"], place_region=o["place_region"],
                      place_country=o["place_country"], place_poi=o["place_poi"])
    if not c["chantier_id"] and o["chantier_id"]:
        fields.update(chantier_id=o["chantier_id"], chantier_manual=0)
    if fields:
        db.update_photo(copy_id, commit=commit, **fields)


def copies_with_original(lib: Library) -> list[list[int]]:
    """[[original, copie, copie…]] : photos reçues dont l'original est déjà dans la bibliothèque."""
    rows = lib.db.q("""SELECT c.id, c.copy_of FROM photos c JOIN photos o ON o.id=c.copy_of
                       WHERE c.copy_of IS NOT NULL AND c.missing=0 AND c.is_rejected=0 AND o.missing=0
                       AND o.is_rejected=0 ORDER BY c.copy_of""")
    groups: dict[int, list[int]] = {}
    for r in rows:
        groups.setdefault(r["copy_of"], []).append(r["id"])
    return [[o] + cs for o, cs in groups.items()]


def exact_duplicates(lib: Library) -> list[list[int]]:
    db = lib.db
    rows = db.q("""SELECT md5, GROUP_CONCAT(id) AS ids FROM photos
                   WHERE md5 IS NOT NULL AND missing=0 AND is_rejected=0
                   GROUP BY md5 HAVING COUNT(*)>1""")
    return [sorted(int(x) for x in r["ids"].split(",")) for r in rows]


def near_duplicates(lib: Library, progress: Callable[[str, int, int], None] = lambda *a: None,
                    cancel: Callable[[], bool] = lambda: False) -> list[list[int]]:
    db = lib.db
    max_dist = int(lib.settings.get("dup_phash_distance", 6))
    clip_thr = float(lib.settings.get("dup_clip_similarity", 0.95))
    rows = db.q("""SELECT id, phash, md5 FROM photos WHERE phash IS NOT NULL AND missing=0 AND is_rejected=0
                   ORDER BY id""")
    uf = UnionFind()
    exact = {}
    for r in rows:
        exact.setdefault(r["md5"], []).append(r["id"])
    if rows:
        ids = np.array([r["id"] for r in rows])
        h = np.array([r["phash"] for r in rows], dtype=np.int64).view(np.uint64)
        n = len(h)
        block = 128
        for s in range(0, n, block):
            if cancel():
                return []
            part = h[s:s + block]
            d = _popcount64(part[:, None] ^ h[None, :])
            ii, jj = np.nonzero(d <= max_dist)
            for a, b in zip(ii, jj):
                a += s
                if a < b:
                    uf.union(int(ids[a]), int(ids[b]))
            progress("Recherche des quasi-doublons", min(n, s + block), n)
    # renfort par l'IA (même scène, cadrage différent)
    cids, mat = db.load_matrix("clip")
    if len(cids) > 1:
        n = len(cids)
        block = 256
        for s in range(0, n, block):
            if cancel():
                return []
            sims = mat[s:s + block] @ mat.T
            ii, jj = np.nonzero(sims >= clip_thr)
            for a, b in zip(ii, jj):
                a += s
                if a < b:
                    uf.union(int(cids[a]), int(cids[b]))
            progress("Comparaison visuelle (IA)", min(n, s + block), n)
    groups = uf.groups()
    # on exclut les groupes qui ne sont que des doublons exacts (onglet dédié)
    md5_of = {r["id"]: r["md5"] for r in rows}
    out = []
    for g in groups:
        if len({md5_of.get(i) for i in g}) > 1:
            out.append(sorted(g))
    out.sort(key=lambda g: -len(g))
    return out


def quality_lists(lib: Library) -> dict[str, list[int]]:
    db = lib.db
    s = lib.settings
    base = "missing=0 AND is_rejected=0 AND quality_ok=0 AND stage>=1 AND error IS NULL AND media_type='photo'"
    return {
        "blur": [r[0] for r in db.q(f"SELECT id FROM photos WHERE {base} AND blur < ? ORDER BY blur", (s["blur_threshold"],))],
        "dark": [r[0] for r in db.q(f"SELECT id FROM photos WHERE {base} AND brightness < ? ORDER BY brightness", (s["dark_threshold"],))],
        "bright": [r[0] for r in db.q(f"SELECT id FROM photos WHERE {base} AND (brightness > ? OR overexposed > 0.25) ORDER BY brightness DESC", (s["bright_threshold"],))],
    }


def reject(lib: Library, ids, reason: str):
    lib.db.set_many(ids, is_rejected=1, rejected_reason=reason)


def restore(lib: Library, ids):
    lib.db.set_many(ids, is_rejected=0, rejected_reason=None)


def empty_trash(lib: Library, ids) -> tuple[int, list[str]]:
    """Envoie les fichiers dans la corbeille du système (récupérables), puis les oublie."""
    from send2trash import send2trash
    errors = []
    done = 0
    for pid in ids:
        p = lib.db.photo(pid)
        if p is None:
            continue
        try:
            send2trash(p["path"])
        except Exception as e:
            errors.append(f"{p['filename']} : {e}")
            continue
        lib.db.x("DELETE FROM photos WHERE id=?", (pid,), commit=False)
        try:
            lib.thumb_path(pid).unlink(missing_ok=True)
        except Exception:
            pass
        done += 1
    lib.db.commit()
    return done, errors
