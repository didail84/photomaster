"""Chantiers : rattachement automatique des photos et rapport photo PDF."""
from __future__ import annotations

import io
import math
import os
import tempfile
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw

from . import imaging
from .geo import haversine_m
from .library import Library

PHASES = ["", "Avant", "Pendant", "Après", "Réserve", "Remarque"]


def _parse_date(s: str | None, end=False) -> float | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s[:10])
        if end:
            d = d + timedelta(days=1) - timedelta(seconds=1)
        return d.timestamp()
    except ValueError:
        return None


def auto_assign(lib: Library) -> int:
    """Rattache les photos aux chantiers (dossier lié, ou position GPS + période)."""
    db = lib.db
    margin = float(lib.settings.get("chantier_date_margin_days", 7)) * 86400
    db.x("UPDATE photos SET chantier_id=NULL WHERE chantier_manual=0 AND chantier_id IS NOT NULL", commit=False)
    assigned = 0
    for c in db.q("SELECT * FROM chantiers ORDER BY id"):
        ids = set()
        if c["folder"]:
            prefix = str(Path(c["folder"])).rstrip("/\\") + os.sep
            ids |= {r["id"] for r in db.q("""SELECT id FROM photos WHERE chantier_manual=0 AND chantier_id IS NULL
                                               AND substr(path,1,?)=?""", (len(prefix), prefix))}
        if c["lat"] is not None and c["lon"] is not None:
            radius = float(c["radius_m"] or 300)
            dlat = radius / 111_000
            dlon = radius / (111_000 * max(0.1, math.cos(math.radians(c["lat"]))))
            t0 = _parse_date(c["start_date"])
            t1 = _parse_date(c["end_date"], end=True)
            rows = db.q("""SELECT id, lat, lon, taken_ts FROM photos
                           WHERE chantier_manual=0 AND chantier_id IS NULL AND lat BETWEEN ? AND ?
                           AND lon BETWEEN ? AND ?""",
                        (c["lat"] - dlat, c["lat"] + dlat, c["lon"] - dlon, c["lon"] + dlon))
            for r in rows:
                if haversine_m(c["lat"], c["lon"], r["lat"], r["lon"]) > radius:
                    continue
                ts = r["taken_ts"]
                if ts is not None:
                    if t0 is not None and ts < t0 - margin:
                        continue
                    if t1 is not None and ts > t1 + margin:
                        continue
                ids.add(r["id"])
        db.xm("UPDATE photos SET chantier_id=? WHERE id=?", [(c["id"], i) for i in ids], commit=False)
        assigned += len(ids)
    db.commit()
    return assigned


def set_manual(lib: Library, photo_ids, chantier_id: int | None):
    lib.db.set_many(photo_ids, chantier_id=chantier_id, chantier_manual=1 if chantier_id else 0)


# ---------------------------------------------------------------------------- carte OSM
def _tile_xy(lat, lon, z):
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


IGN = "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"
TILE_SOURCES = {
    "osm": ("https://tile.openstreetmap.org/{z}/{x}/{y}.png", "© contributeurs OpenStreetMap"),
    "ign_ortho": (IGN + "&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&FORMAT=image/jpeg", "© IGN — photographies aériennes"),
    "ign_plan": (IGN + "&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&FORMAT=image/png", "© IGN — Plan IGN"),
    "ign_1950": (IGN + "&LAYER=ORTHOIMAGERY.ORTHOPHOTOS.1950-1965&STYLE=BDORTHOHISTORIQUE&FORMAT=image/png",
                 "© IGN — photographies aériennes 1950-1965"),
    "esri": ("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", "Imagerie © Esri"),
}
CADASTRE = IGN + "&LAYER=CADASTRALPARCELS.PARCELLAIRE_EXPRESS&STYLE=PCI%20vecteur&FORMAT=image/png"
MAP_SOURCE_LABELS = {"osm": "Plan OpenStreetMap", "ign_ortho": "Photo aérienne IGN", "ign_plan": "Plan IGN",
                     "ign_1950": "Photo aérienne ancienne IGN (1950-1965)", "esri": "Satellite Esri"}


def _tile(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "PhotoMaster/3.0 (rapport chantier)"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return Image.open(io.BytesIO(r.read())).convert("RGBA")


def static_map(lat: float, lon: float, zoom: int = 16, size=(900, 520), source: str = "osm",
               cadastre: bool = False, radius_m: float | None = None) -> Image.Image | None:
    """Plan de situation (OSM, photo aérienne ou plan IGN, cadastre en option). Nécessite Internet."""
    tmpl, credit = TILE_SOURCES.get(source, TILE_SOURCES["osm"])
    try:
        fx, fy = _tile_xy(lat, lon, zoom)
        tx, ty = int(fx), int(fy)
        canvas = Image.new("RGBA", (256 * 5, 256 * 5), (230, 230, 230, 255))
        for dx in range(-2, 3):
            for dy in range(-2, 3):
                t = _tile(tmpl.format(z=zoom, x=tx + dx, y=ty + dy))
                canvas.paste(t, ((dx + 2) * 256, (dy + 2) * 256))
                if cadastre:
                    try:
                        c = _tile(CADASTRE.format(z=zoom, x=tx + dx, y=ty + dy))
                        canvas.alpha_composite(c, ((dx + 2) * 256, (dy + 2) * 256))
                    except Exception:
                        pass
        px = (fx - tx + 2) * 256
        py = (fy - ty + 2) * 256
        w, h = size
        left, top = int(px - w / 2), int(py - h / 2)
        img = canvas.crop((left, top, left + w, top + h)).convert("RGB")
        d = ImageDraw.Draw(img)
        cx, cy = w / 2, h / 2
        if radius_m:
            m_per_px = 156543.03392 * math.cos(math.radians(lat)) / (2 ** zoom)
            r = radius_m / m_per_px
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(230, 81, 0), width=3)
        d.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), fill=(211, 47, 47), outline="white", width=3)
        txt = credit + (" · cadastre © DGFiP / IGN" if cadastre else "")
        d.rectangle((0, h - 22, len(txt) * 7 + 12, h), fill=(255, 255, 255))
        d.text((6, h - 18), txt, fill=(60, 60, 60))
        return img
    except Exception:
        if source != "osm":
            return static_map(lat, lon, zoom, size, "osm", False, radius_m)
        return None


# ---------------------------------------------------------------------------- rapport PDF
def build_report(lib, chantier_id: int, dest, per_page: int = 2, photo_ids=None, include_map: bool = True,
                 template: str = "visite", company: dict | None = None, stamp: bool = True, **kw):
    """Compatibilité : voir reports.build_report (modèles visite / réception / fin de chantier)."""
    from .reports import build_report as _build
    return _build(lib, chantier_id, dest, template=template, per_page=per_page, photo_ids=photo_ids,
                  stamp=stamp, include_map=include_map, company=company, **kw)
