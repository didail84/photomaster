"""Positionner les photos sans GPS.

1. D'après une trace GPX (montre, téléphone, GPS de randonnée…) : la position à l'heure de la photo.
2. D'après les photos voisines : une photo prise quelques minutes avant/après une photo
   géolocalisée (par ex. appareil photo + téléphone le même jour) reçoit sa position.

Les positions calculées sont marquées (geo_source = 'gpx' / 'voisine') et affichées comme
« position estimée ». Les fichiers originaux ne sont pas modifiés.
"""
from __future__ import annotations

import bisect
import re
from datetime import datetime, timezone

from .geo import ReverseGeocoder


def parse_gpx(path: str) -> list[tuple[float, float, float, float | None]]:
    """[(timestamp UTC, lat, lon, alt)] triés."""
    txt = open(path, "r", encoding="utf-8", errors="replace").read()
    pts = []
    for m in re.finditer(r"<(?:\w+:)?trkpt[^>]*?lat=\"([-\d.]+)\"[^>]*?lon=\"([-\d.]+)\"[^>]*>(.*?)</(?:\w+:)?trkpt>",
                         txt, re.S):
        lat, lon, inner = float(m.group(1)), float(m.group(2)), m.group(3)
        t = re.search(r"<(?:\w+:)?time>([^<]+)</", inner)
        if not t:
            continue
        ts = _parse_time(t.group(1))
        if ts is None:
            continue
        e = re.search(r"<(?:\w+:)?ele>([-\d.]+)</", inner)
        pts.append((ts, lat, lon, float(e.group(1)) if e else None))
    # certains fichiers ont lon avant lat
    if not pts:
        for m in re.finditer(r"<(?:\w+:)?trkpt[^>]*?lon=\"([-\d.]+)\"[^>]*?lat=\"([-\d.]+)\"[^>]*>(.*?)</(?:\w+:)?trkpt>",
                             txt, re.S):
            t = re.search(r"<(?:\w+:)?time>([^<]+)</", m.group(3))
            ts = _parse_time(t.group(1)) if t else None
            if ts is not None:
                pts.append((ts, float(m.group(2)), float(m.group(1)), None))
    pts.sort()
    return pts


def _parse_time(s: str) -> float | None:
    s = s.strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        try:
            d = datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def _update_places(lib, ids):
    custom = lib.custom_places()
    geo = ReverseGeocoder.get()
    for pid in ids:
        p = lib.db.photo(pid)
        g = geo.lookup(p["lat"], p["lon"], custom)
        lib.db.update_photo(pid, commit=False, place_city=g["city"], place_dept=g["dept"], place_region=g["region"],
                            place_country=g["country"], place_poi=g["poi"])
    lib.db.commit()


def apply_gpx(lib, gpx_paths: list[str], offset_minutes: float = 0.0, max_gap_minutes: float = 10.0,
              overwrite: bool = False, ids: list[int] | None = None) -> dict:
    """offset_minutes : décalage à ajouter à l'heure de l'appareil pour obtenir l'heure réelle
    (ex. appareil en retard de 2 min → +2). L'heure des photos est l'heure locale de l'ordinateur."""
    pts = []
    for g in gpx_paths:
        pts += parse_gpx(g)
    pts.sort()
    if not pts:
        return {"points": 0, "tagged": 0}
    times = [p[0] for p in pts]
    db = lib.db
    cond = "" if overwrite else "AND (lat IS NULL OR geo_source IN ('gpx','voisine'))"
    rows = db.q(f"SELECT id, taken_ts FROM photos WHERE taken_ts IS NOT NULL AND missing=0 {cond}")
    if ids is not None:
        keep = set(ids)
        rows = [r for r in rows if r["id"] in keep]
    done = []
    for r in rows:
        ts = r["taken_ts"] + offset_minutes * 60      # taken_ts : heure locale interprétée par l'ordinateur
        i = bisect.bisect_left(times, ts)
        if i <= 0 or i >= len(times):
            cand = pts[0] if i <= 0 else pts[-1]
            if abs(cand[0] - ts) > max_gap_minutes * 60:
                continue
            lat, lon, alt = cand[1], cand[2], cand[3]
        else:
            a, b = pts[i - 1], pts[i]
            if min(ts - a[0], b[0] - ts) > max_gap_minutes * 60:
                continue
            k = (ts - a[0]) / max(1e-6, b[0] - a[0])
            lat, lon = a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k
            alt = (a[3] + (b[3] - a[3]) * k) if a[3] is not None and b[3] is not None else None
        db.update_photo(r["id"], commit=False, lat=lat, lon=lon, alt=alt, geo_source="gpx")
        done.append(r["id"])
    db.commit()
    _update_places(lib, done)
    return {"points": len(pts), "tagged": len(done)}


def from_neighbors(lib, minutes: float = 15.0, ids: list[int] | None = None) -> int:
    """Donne aux photos sans GPS la position de la photo géolocalisée la plus proche dans le temps."""
    db = lib.db
    ref = db.q("""SELECT taken_ts, lat, lon FROM photos WHERE lat IS NOT NULL AND taken_ts IS NOT NULL
                  AND (geo_source IS NULL OR geo_source IN ('exif','gpx','manuel')) AND date_source<>'fichier'
                  ORDER BY taken_ts""")
    if not ref:
        return 0
    times = [r[0] for r in ref]
    rows = db.q("""SELECT id, taken_ts FROM photos WHERE lat IS NULL AND taken_ts IS NOT NULL AND missing=0
                   AND date_source<>'fichier'""")
    if ids is not None:
        keep = set(ids)
        rows = [r for r in rows if r["id"] in keep]
    done = []
    lim = minutes * 60
    for r in rows:
        ts = r["taken_ts"]
        i = bisect.bisect_left(times, ts)
        best = None
        for j in (i - 1, i):
            if 0 <= j < len(ref):
                d = abs(times[j] - ts)
                if d <= lim and (best is None or d < best[0]):
                    best = (d, ref[j])
        if best:
            db.update_photo(r["id"], commit=False, lat=best[1][1], lon=best[1][2], geo_source="voisine")
            done.append(r["id"])
    db.commit()
    _update_places(lib, done)
    return len(done)


def set_manual(lib, ids, lat: float, lon: float):
    for pid in ids:
        lib.db.update_photo(pid, commit=False, lat=lat, lon=lon, geo_source="manuel")
    lib.db.commit()
    _update_places(lib, ids)


def clear_estimated(lib) -> int:
    n = lib.db.scalar("SELECT COUNT(*) FROM photos WHERE geo_source IN ('gpx','voisine')", default=0)
    lib.db.x("""UPDATE photos SET lat=NULL, lon=NULL, alt=NULL, geo_source=NULL, place_city=NULL, place_dept=NULL,
                place_region=NULL, place_country=NULL, place_poi=NULL WHERE geo_source IN ('gpx','voisine')""")
    return n
