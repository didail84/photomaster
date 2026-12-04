"""Météo réelle d'un jour à un endroit (Open-Meteo, gratuit, sans compte), mise en cache dans la base.

Archive (jours de plus de 6 jours) : https://archive-api.open-meteo.com/v1/archive
Jours récents : https://api.open-meteo.com/v1/forecast (start_date / end_date)
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

DAILY = ["weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "rain_sum", "snowfall_sum",
         "wind_speed_10m_max", "wind_gusts_10m_max", "precipitation_hours"]

WMO = {0: "Ensoleillé", 1: "Plutôt ensoleillé", 2: "Partiellement nuageux", 3: "Couvert", 45: "Brouillard",
       48: "Brouillard givrant", 51: "Bruine légère", 53: "Bruine", 55: "Bruine forte", 56: "Bruine verglaçante",
       57: "Bruine verglaçante forte", 61: "Pluie faible", 63: "Pluie", 65: "Forte pluie", 66: "Pluie verglaçante",
       67: "Pluie verglaçante forte", 71: "Neige faible", 73: "Neige", 75: "Forte neige", 77: "Grains de neige",
       80: "Averses", 81: "Averses", 82: "Fortes averses", 85: "Averses de neige", 86: "Fortes averses de neige",
       95: "Orage", 96: "Orage avec grêle", 99: "Orage avec forte grêle"}
ICONS = {0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️", 45: "🌫️", 48: "🌫️", 61: "🌧️", 63: "🌧️", 65: "🌧️", 80: "🌦️", 81: "🌦️",
         82: "⛈️", 71: "🌨️", 73: "🌨️", 75: "❄️", 95: "⛈️", 96: "⛈️", 99: "⛈️"}

# seuils indicatifs d'intempérie (réglables dans le journal) : pluie, neige, vent, gel
SEUIL_PLUIE_MM = 10.0
SEUIL_VENT_KMH = 60.0
SEUIL_GEL_C = -5.0

_fetcher = None   # remplaçable pour les tests : fn(url) -> dict


def _get(url: str) -> dict:
    if _fetcher is not None:
        return _fetcher(url)
    req = urllib.request.Request(url, headers={"User-Agent": "PhotoMaster/3 (journal de chantier)"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))


def _key(lat, lon):
    return round(lat, 2), round(lon, 2)


def fetch_range(lib, lat: float, lon: float, d0: str, d1: str) -> dict[str, dict]:
    """Météo quotidienne entre d0 et d1 (AAAA-MM-JJ), depuis le cache ou Internet."""
    db = lib.db
    la, lo = _key(lat, lon)
    days = []
    cur = date.fromisoformat(d0)
    end = date.fromisoformat(d1)
    while cur <= end:
        days.append(cur.isoformat())
        cur += timedelta(days=1)
    out = {}
    cached = {r["day"]: json.loads(r["data"]) for r in db.q(
        f"SELECT day, data FROM weather WHERE lat_r=? AND lon_r=? AND day IN ({','.join('?' * len(days))})",
        (la, lo, *days))} if days else {}
    out.update(cached)
    missing = [d for d in days if d not in cached and d <= date.today().isoformat()]
    if not missing:
        return out
    a, b = min(missing), max(missing)
    recent = date.fromisoformat(b) >= date.today() - timedelta(days=6)
    base = "https://api.open-meteo.com/v1/forecast" if recent else "https://archive-api.open-meteo.com/v1/archive"
    if recent and date.fromisoformat(a) < date.today() - timedelta(days=85):
        base = "https://archive-api.open-meteo.com/v1/archive"
    q = urllib.parse.urlencode({"latitude": la, "longitude": lo, "start_date": a, "end_date": b,
                                "daily": ",".join(DAILY), "timezone": "Europe/Paris"})
    data = _get(f"{base}?{q}")
    daily = data.get("daily") or {}
    times = daily.get("time") or []
    now = time.time()
    for i, d in enumerate(times):
        rec = {k: (daily.get(k) or [None] * len(times))[i] for k in DAILY}
        if all(v is None for v in rec.values()):
            continue
        out[d] = rec
        # les jours récents peuvent encore être corrigés : on ne les garde pas définitivement
        if date.fromisoformat(d) < date.today() - timedelta(days=6):
            db.x("INSERT OR REPLACE INTO weather(lat_r, lon_r, day, data, fetched_at) VALUES(?,?,?,?,?)",
                 (la, lo, d, json.dumps(rec), now), commit=False)
    db.commit()
    return out


def day(lib, lat, lon, d: str) -> dict | None:
    try:
        return fetch_range(lib, lat, lon, d, d).get(d)
    except Exception:
        return None


def describe(rec: dict | None, icons: bool = True) -> str:
    if not rec:
        return "Météo indisponible"
    code = rec.get("weather_code")
    parts = [f"{ICONS.get(code, '') if icons else ''} {WMO.get(code, '')}".strip()]
    tmin, tmax = rec.get("temperature_2m_min"), rec.get("temperature_2m_max")
    if tmin is not None and tmax is not None:
        parts.append(f"{tmin:.0f} / {tmax:.0f} °C")
    p = rec.get("precipitation_sum")
    if p:
        parts.append(f"pluie {p:.1f} mm")
    sn = rec.get("snowfall_sum")
    if sn:
        parts.append(f"neige {sn:.1f} cm")
    w = rec.get("wind_gusts_10m_max") or rec.get("wind_speed_10m_max")
    if w:
        parts.append(f"rafales {w:.0f} km/h")
    return " · ".join(x for x in parts if x)


def is_bad_weather(rec: dict | None) -> tuple[bool, str]:
    """Jour d'intempérie probable (indicatif : la décision reste celle du chef de chantier)."""
    if not rec:
        return False, ""
    reasons = []
    if (rec.get("precipitation_sum") or 0) >= SEUIL_PLUIE_MM:
        reasons.append(f"pluie {rec['precipitation_sum']:.0f} mm")
    if (rec.get("snowfall_sum") or 0) > 0.5:
        reasons.append("neige")
    if (rec.get("wind_gusts_10m_max") or 0) >= SEUIL_VENT_KMH:
        reasons.append(f"vent {rec['wind_gusts_10m_max']:.0f} km/h")
    if rec.get("temperature_2m_max") is not None and rec["temperature_2m_max"] <= SEUIL_GEL_C:
        reasons.append("gel")
    if rec.get("weather_code") in (95, 96, 99):
        reasons.append("orage")
    return bool(reasons), ", ".join(reasons)
