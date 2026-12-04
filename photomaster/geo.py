"""Géocodage inverse hors ligne (GPS → commune, département, pays) et lieux remarquables.

Données : GeoNames « cities1000 » (CC-BY 4.0), embarquées dans assets/rg_cities1000.csv.
"""
from __future__ import annotations

import csv
import math
import threading

import numpy as np

from .config import resource_dir

COUNTRIES = {
    "FR": "France", "ES": "Espagne", "IT": "Italie", "CH": "Suisse", "BE": "Belgique",
    "DE": "Allemagne", "GB": "Royaume-Uni", "PT": "Portugal", "AD": "Andorre",
    "LU": "Luxembourg", "MC": "Monaco", "NL": "Pays-Bas", "AT": "Autriche", "US": "États-Unis",
    "CA": "Canada", "MA": "Maroc", "TN": "Tunisie", "GR": "Grèce", "HR": "Croatie", "IE": "Irlande",
    "RE": "La Réunion", "GP": "Guadeloupe", "MQ": "Martinique", "GF": "Guyane", "YT": "Mayotte",
}

# Lieux remarquables (sommets, sites) — rayon en km. L'utilisateur peut en ajouter.
NOTABLE_PLACES = [
    ("Mont Ventoux", 44.1742, 5.2786, 4.0),
    ("Mont Blanc", 45.8326, 6.8652, 5.0),
    ("Aiguille du Midi", 45.8786, 6.8875, 1.5),
    ("Puy de Dôme", 45.7725, 2.9644, 2.5),
    ("Puy de Sancy", 45.5286, 2.8142, 3.0),
    ("Puy Mary", 45.1097, 2.6797, 2.5),
    ("Pic du Midi de Bigorre", 42.9364, 0.1411, 2.5),
    ("Cirque de Gavarnie", 42.6950, -0.0100, 4.0),
    ("Mont Aigoual", 44.1214, 3.5817, 3.0),
    ("Mont Lozère", 44.4264, 3.7428, 4.0),
    ("Mont Mézenc", 44.9161, 4.1911, 2.5),
    ("Mont Canigou", 42.5189, 2.4567, 3.0),
    ("Montagne Sainte-Victoire", 43.5322, 5.6006, 5.0),
    ("Grand Ballon", 47.9014, 7.0981, 2.5),
    ("Mont Saint-Michel", 48.6361, -1.5115, 2.0),
    ("Dune du Pilat", 44.5892, -1.2130, 2.0),
    ("Gorges du Verdon", 43.7500, 6.3500, 12.0),
    ("Dentelles de Montmirail", 44.1600, 5.0600, 3.0),
    ("Gorges de l'Ardèche", 44.3300, 4.4400, 10.0),
    ("Lac d'Annecy", 45.8600, 6.1700, 7.0),
    ("Lac du Bourget", 45.7300, 5.8700, 8.0),
    ("Lac de Serre-Ponçon", 44.5300, 6.3400, 8.0),
]


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _clean_dept(s: str) -> str:
    for pre in ("Departement de la ", "Departement de l'", "Departement des ", "Departement du ",
                "Departement de ", "Département de la ", "Département de l'", "Département des ",
                "Département du ", "Département de "):
        if s.startswith(pre):
            return s[len(pre):]
    return s


class ReverseGeocoder:
    _inst = None
    _lock = threading.Lock()

    def __init__(self):
        self.names, self.admin1, self.admin2, self.cc = [], [], [], []
        pts = []
        path = resource_dir() / "rg_cities1000.csv"
        with open(path, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    lat, lon = float(row["lat"]), float(row["lon"])
                except (TypeError, ValueError):
                    continue
                pts.append((lat, lon))
                self.names.append(row["name"])
                self.admin1.append(row["admin1"])
                self.admin2.append(_clean_dept(row["admin2"]))
                self.cc.append(row["cc"])
        a = np.radians(np.array(pts, dtype=np.float64))
        self.xyz = np.stack([np.cos(a[:, 0]) * np.cos(a[:, 1]),
                             np.cos(a[:, 0]) * np.sin(a[:, 1]),
                             np.sin(a[:, 0])], axis=1).astype(np.float32)

    @classmethod
    def get(cls) -> "ReverseGeocoder":
        with cls._lock:
            if cls._inst is None:
                cls._inst = ReverseGeocoder()
            return cls._inst

    def lookup(self, lat: float, lon: float, custom_places=None) -> dict:
        la, lo = math.radians(lat), math.radians(lon)
        v = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)], dtype=np.float32)
        i = int(np.argmax(self.xyz @ v))
        cc = self.cc[i]
        return {
            "city": self.names[i],
            "dept": self.admin2[i] or None,
            "region": self.admin1[i] or None,
            "country": COUNTRIES.get(cc, cc),
            "poi": nearest_poi(lat, lon, custom_places),
        }


def nearest_poi(lat, lon, custom_places=None) -> str | None:
    """Lieu remarquable ou lieu personnalisé contenant le point."""
    best, best_d = None, None
    for name, plat, plon, radius_m in (custom_places or []):
        d = haversine_m(lat, lon, plat, plon)
        if d <= radius_m and (best_d is None or d < best_d):
            best, best_d = name, d
    if best:
        return best
    for name, plat, plon, rkm in NOTABLE_PLACES:
        d = haversine_m(lat, lon, plat, plon)
        if d <= rkm * 1000 and (best_d is None or d < best_d):
            best, best_d = name, d
    return best
