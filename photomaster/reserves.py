"""Réserves de chantier : constat photo, responsable, échéance, levée avec photo."""
from __future__ import annotations

from datetime import date

STATUSES = ["ouverte", "levée"]


def next_num(lib, chantier_id: int) -> int:
    return (lib.db.scalar("SELECT MAX(num) FROM reserves WHERE chantier_id=?", (chantier_id,), 0) or 0) + 1


def create(lib, chantier_id: int, title: str, description: str = "", location: str = "", responsable: str = "",
           due_date: str | None = None, photo_ids=(), created_date: str | None = None) -> int:
    db = lib.db
    rid = db.x("""INSERT INTO reserves(chantier_id, num, title, description, location, responsable, status,
                  created_date, due_date) VALUES(?,?,?,?,?,?,'ouverte',?,?)""",
               (chantier_id, next_num(lib, chantier_id), title, description, location, responsable,
                created_date or date.today().isoformat(), due_date)).lastrowid
    add_photos(lib, rid, photo_ids, "constat")
    return rid


def update(lib, rid: int, **fields):
    if fields:
        cols = ", ".join(f"{k}=?" for k in fields)
        lib.db.x(f"UPDATE reserves SET {cols} WHERE id=?", (*fields.values(), rid))


def add_photos(lib, rid: int, photo_ids, kind: str):
    lib.db.xm("INSERT OR REPLACE INTO reserve_photos(reserve_id, photo_id, kind) VALUES(?,?,?)",
              [(rid, p, kind) for p in photo_ids])


def remove_photo(lib, rid: int, photo_id: int):
    lib.db.x("DELETE FROM reserve_photos WHERE reserve_id=? AND photo_id=?", (rid, photo_id))


def lift(lib, rid: int, photo_ids=(), when: str | None = None):
    update(lib, rid, status="levée", lifted_date=when or date.today().isoformat())
    add_photos(lib, rid, photo_ids, "levee")


def reopen(lib, rid: int):
    update(lib, rid, status="ouverte", lifted_date=None)


def delete(lib, rid: int):
    lib.db.x("DELETE FROM reserves WHERE id=?", (rid,))


def photos(lib, rid: int, kind: str | None = None) -> list[int]:
    if kind:
        return [r[0] for r in lib.db.q("""SELECT rp.photo_id FROM reserve_photos rp JOIN photos p ON p.id=rp.photo_id
                                           WHERE rp.reserve_id=? AND rp.kind=? ORDER BY p.taken_ts""", (rid, kind))]
    return [r[0] for r in lib.db.q("SELECT photo_id FROM reserve_photos WHERE reserve_id=?", (rid,))]


def for_chantier(lib, chantier_id: int):
    return lib.db.q("SELECT * FROM reserves WHERE chantier_id=? ORDER BY num", (chantier_id,))


def summary(lib, chantier_id: int) -> tuple[int, int]:
    rows = for_chantier(lib, chantier_id)
    return len(rows), sum(1 for r in rows if r["status"] != "levée")
