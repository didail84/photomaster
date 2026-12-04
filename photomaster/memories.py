"""Souvenirs : « ce jour-là », « il y a un an », et événements détectés automatiquement."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

from .search import MOIS_AFF

BASE = "missing=0 AND is_rejected=0 AND stage>=1 AND taken_ts IS NOT NULL AND date_source<>'fichier'"


def on_this_day(lib, today: datetime | None = None, window: int = 3) -> list[tuple[int, list[int]]]:
    today = today or datetime.now()
    out = []
    rows = lib.db.q(f"SELECT id, taken_at FROM photos WHERE {BASE} ORDER BY taken_ts")
    by_year: dict[int, list[int]] = {}
    for r in rows:
        d = datetime.fromisoformat(r["taken_at"])
        if d.year >= today.year:
            continue
        try:
            same = d.replace(year=today.year)
        except ValueError:      # 29 février
            same = d.replace(year=today.year, day=28)
        if abs((same.date() - today.date()).days) <= window:
            by_year.setdefault(d.year, []).append(r["id"])
    for y in sorted(by_year, reverse=True):
        out.append((today.year - y, by_year[y]))
    return out


def _title(lib, ids, start: datetime, end: datetime) -> str:
    db = lib.db
    marks = ",".join("?" * len(ids))
    places = [r[0] for r in db.q(f"SELECT COALESCE(place_poi, place_city) FROM photos WHERE id IN ({marks})", ids) if r[0]]
    chantier = db.q1(f"""SELECT c.name, COUNT(*) n FROM photos p JOIN chantiers c ON c.id=p.chantier_id
                         WHERE p.id IN ({marks}) GROUP BY c.id ORDER BY n DESC LIMIT 1""", ids)
    where = ""
    if chantier and chantier["n"] >= len(ids) / 2:
        where = f"Chantier {chantier['name']}"
    elif places:
        where = Counter(places).most_common(1)[0][0]
    days = (end.date() - start.date()).days
    if days == 0:
        when = f"{start.day} {MOIS_AFF[start.month]} {start.year}"
        kind = "Journée"
    elif days <= 3 and start.weekday() >= 4:
        when = f"{MOIS_AFF[start.month]} {start.year}"
        kind = "Week-end"
    elif start.month == end.month:
        when = f"du {start.day} au {end.day} {MOIS_AFF[start.month]} {start.year}"
        kind = "Séjour"
    else:
        when = f"du {start.day} {MOIS_AFF[start.month]} au {end.day} {MOIS_AFF[end.month]} {end.year}"
        kind = "Séjour"
    if where.startswith("Chantier"):
        return f"{where} — {when}"
    return f"{kind} à {where} — {when}" if where else f"{kind} — {when}"


def events(lib, gap_hours: float = 6.0, min_photos: int = 12, limit: int = 40) -> list[dict]:
    rows = lib.db.q(f"SELECT id, taken_ts, quality_score FROM photos WHERE {BASE} ORDER BY taken_ts")
    groups, cur = [], []
    for r in rows:
        if cur and r["taken_ts"] - cur[-1]["taken_ts"] > gap_hours * 3600:
            groups.append(cur)
            cur = []
        cur.append(r)
    if cur:
        groups.append(cur)
    out = []
    for g in reversed(groups):
        if len(g) < min_photos:
            continue
        start = datetime.fromtimestamp(g[0]["taken_ts"])
        end = datetime.fromtimestamp(g[-1]["taken_ts"])
        ids = [r["id"] for r in g]
        cover = max(g, key=lambda r: r["quality_score"] or 0)["id"]
        out.append({"title": _title(lib, ids, start, end), "start": g[0]["taken_ts"], "end": g[-1]["taken_ts"],
                    "count": len(g), "cover": cover})
        if len(out) >= limit:
            break
    return out
