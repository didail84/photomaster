"""Boîte de réception : nouvelles photos à trier, avec chantier proposé automatiquement.

Les photos importées lors du premier passage d'un dossier sont considérées comme déjà
triées ; celles qui arrivent ensuite (téléphone synchronisé, WhatsApp, carte SD…) arrivent
« À trier ». Le logiciel propose un chantier :
  1. position GPS proche d'un chantier (jusqu'à 3 × son rayon) ;
  2. sinon, chantier des autres photos prises le même jour ;
  3. sinon, chantier majoritaire du même dossier.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime

from .geo import haversine_m


def suggest(lib, pid: int) -> tuple[int | None, str]:
    db = lib.db
    p = db.photo(pid)
    if p is None:
        return None, ""
    if p["chantier_id"]:
        return p["chantier_id"], "déjà rattachée automatiquement"
    if p["lat"] is not None:
        best = None
        for c in db.q("SELECT id, lat, lon, radius_m FROM chantiers WHERE lat IS NOT NULL"):
            d = haversine_m(p["lat"], p["lon"], c["lat"], c["lon"])
            if d <= 3 * (c["radius_m"] or 300) and (best is None or d < best[0]):
                best = (d, c["id"])
        if best:
            return best[1], f"à {best[0]:.0f} m du chantier"
    if p["taken_at"]:
        day = p["taken_at"][:10]
        r = db.q1("""SELECT chantier_id, COUNT(*) n FROM photos WHERE substr(taken_at,1,10)=? AND chantier_id IS NOT NULL
                     AND id<>? GROUP BY chantier_id ORDER BY n DESC LIMIT 1""", (day, pid))
        if r:
            return r[0], "autres photos du même jour"
    r = db.q1("""SELECT chantier_id, COUNT(*) n FROM photos WHERE folder=? AND chantier_id IS NOT NULL AND id<>?
                 GROUP BY chantier_id ORDER BY n DESC LIMIT 1""", (p["folder"], pid))
    if r:
        return r[0], "même dossier"
    return None, ""


def groups(lib) -> list[dict]:
    """Photos à trier, regroupées par jour, avec la suggestion majoritaire du groupe."""
    db = lib.db
    rows = db.q("""SELECT id, taken_at FROM photos WHERE reviewed=0 AND missing=0 AND is_rejected=0 AND stage>=1
                   ORDER BY taken_ts DESC""")
    by_day: dict[str, list[int]] = {}
    for r in rows:
        by_day.setdefault((r["taken_at"] or "????-??-??")[:10], []).append(r["id"])
    out = []
    for day, ids in by_day.items():
        sugg = [suggest(lib, i) for i in ids]
        votes = Counter(s[0] for s in sugg if s[0])
        cid = votes.most_common(1)[0][0] if votes else None
        reason = next((s[1] for s in sugg if s[0] == cid), "") if cid else ""
        try:
            label = datetime.fromisoformat(day).strftime("%d/%m/%Y")
        except ValueError:
            label = "Date inconnue"
        out.append({"day": day, "label": label, "ids": ids, "chantier_id": cid, "reason": reason,
                    "per_photo": {i: s[0] for i, s in zip(ids, sugg)}})
    return out


def validate(lib, ids, chantier_id: int | None):
    from .chantiers import set_manual
    if chantier_id:
        set_manual(lib, ids, chantier_id)
    lib.db.set_many(ids, reviewed=1)


def count(lib) -> int:
    return lib.db.scalar("SELECT COUNT(*) FROM photos WHERE reviewed=0 AND missing=0 AND is_rejected=0 AND stage>=1",
                         default=0)
