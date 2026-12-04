"""Règles automatiques : « toute photo qui correspond à <recherche> → <action> ».

Exemple : « Gabions 2026 » → ajouter à l'album « Références gabions ».
La condition est une recherche enregistrée (phrase + filtres), l'action est sans danger
(album, étiquette, chantier, favori, phase) : une règle ne supprime jamais rien.
"""
from __future__ import annotations

import time
from datetime import datetime

from .search import FilterState, SearchEngine

ACTIONS = {
    "album": "Ajouter à l'album",
    "tag": "Ajouter l'étiquette",
    "chantier": "Rattacher au chantier",
    "favorite": "Marquer comme favori",
    "phase": "Définir la phase",
}


def describe(rule) -> str:
    f = FilterState.from_json(rule["filter_json"])
    cond = f.text or "filtres enregistrés"
    return f"{cond} → {ACTIONS.get(rule['action'], rule['action'])} {rule['action_value'] or ''}".strip()


def apply_rule(lib, rule) -> int:
    f = FilterState.from_json(rule["filter_json"])
    ids = SearchEngine(lib).run(f).ids
    db = lib.db
    act, val = rule["action"], rule["action_value"]
    if not ids:
        n = 0
    elif act == "album":
        r = db.q1("SELECT id FROM albums WHERE name=?", (val,))
        aid = r[0] if r else db.x("INSERT INTO albums(name, created_at) VALUES(?,?)", (val, time.time())).lastrowid
        before = db.scalar("SELECT COUNT(*) FROM album_photos WHERE album_id=?", (aid,), 0)
        db.xm("INSERT OR IGNORE INTO album_photos(album_id, photo_id, added_at) VALUES(?,?,?)",
              [(aid, i, time.time()) for i in ids])
        n = db.scalar("SELECT COUNT(*) FROM album_photos WHERE album_id=?", (aid,), 0) - before
    elif act == "tag":
        tid = db.tag_id(val, lib.taxonomy.category_of(val))
        blocked = {r[0] for r in db.q("SELECT photo_id FROM photo_tags WHERE tag_id=?", (tid,))}
        todo = [i for i in ids if i not in blocked]
        db.xm("INSERT OR IGNORE INTO photo_tags(photo_id, tag_id, score, source) VALUES(?,?,1.0,'manual')",
              [(i, tid) for i in todo])
        n = len(todo)
    elif act == "chantier":
        cid = db.scalar("SELECT id FROM chantiers WHERE name=?", (val,))
        if cid is None:
            return 0
        todo = [r[0] for r in db.q(f"SELECT id FROM photos WHERE chantier_id IS NULL AND id IN ({','.join('?' * len(ids))})", ids)]
        db.set_many(todo, chantier_id=cid, chantier_manual=1)
        n = len(todo)
    elif act == "favorite":
        todo = [r[0] for r in db.q(f"SELECT id FROM photos WHERE favorite=0 AND id IN ({','.join('?' * len(ids))})", ids)]
        db.set_many(todo, favorite=1)
        n = len(todo)
    elif act == "phase":
        todo = [r[0] for r in db.q(f"SELECT id FROM photos WHERE phase IS NULL AND id IN ({','.join('?' * len(ids))})", ids)]
        db.set_many(todo, phase=val)
        n = len(todo)
    else:
        n = 0
    db.x("UPDATE rules SET last_run=?, last_count=? WHERE id=?", (time.time(), n, rule["id"]))
    return n


def run_all(lib) -> int:
    total = 0
    for r in lib.db.q("SELECT * FROM rules WHERE enabled=1"):
        try:
            total += apply_rule(lib, r)
        except Exception:
            pass
    return total


def add_rule(lib, name: str, f: FilterState, action: str, value: str | None) -> int:
    return lib.db.x("INSERT INTO rules(name, filter_json, action, action_value, enabled) VALUES(?,?,?,?,1)",
                    (name, f.to_json(), action, value)).lastrowid


def save_search(lib, name: str, f: FilterState):
    lib.db.x("INSERT OR REPLACE INTO saved_searches(name, filter_json, created_at) VALUES(?,?,?)",
             (name, f.to_json(), datetime.now().timestamp()))
