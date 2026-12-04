"""Emplacements des fichiers, réglages de l'application et des bibliothèques.

Organisation sur le disque :

    <données appli>/PhotoMaster/
        app_settings.json          réglages généraux (thème, bibliothèques…)
        models/                    modèles IA téléchargés (CLIP)
        libraries/
            Famille/
                database.sqlite    base intelligente
                settings.json      dossiers surveillés, seuils…
                taxonomy.json      catégories modifiables
                thumbnails/        miniatures
                faces/             vignettes de visages
                cache/             index IA
            Chantiers/
                …

Les photos originales ne sont jamais déplacées ni modifiées.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

from . import APP_NAME


def app_data_dir() -> Path:
    override = os.environ.get("PHOTOMASTER_HOME")
    if override:
        p = Path(override)
    elif sys.platform == "win32":
        p = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_NAME
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        p = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def resource_dir() -> Path:
    """Dossier des ressources embarquées (fonctionne aussi une fois empaqueté)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "photomaster" / "assets"
    return Path(__file__).resolve().parent / "assets"


def models_dir() -> Path:
    p = app_data_dir() / "models"
    p.mkdir(parents=True, exist_ok=True)
    return p


IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".jpe", ".png", ".tif", ".tiff", ".bmp", ".webp", ".gif",
    ".heic", ".heif",
}
RAW_EXTENSIONS = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf", ".pef", ".srw"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mts", ".m2ts", ".3gp", ".mkv"}
ALL_EXTENSIONS = IMAGE_EXTENSIONS | RAW_EXTENSIONS | VIDEO_EXTENSIONS

DEFAULT_APP_SETTINGS = {
    "theme": "system",            # system | light | dark
    "thumb_size": 170,
    "current_library": "Famille",
    "libraries": [],              # [{"name":..., "path":..., "kind": "famille"|"chantier"}]
    "rescan_minutes": 15,
    "slideshow_seconds": 4,
    # identité de l'entreprise pour les rapports PDF
    "company_name": "",
    "company_address": "",
    "company_contact": "",
    "company_logo": "",
    "report_color": "#1f4e3d",
    "report_author": "",
    "map_source": "ign_ortho",     # plan de situation : osm | ign_ortho | ign_plan | ign_1950 | esri
    "map_cadastre": True,
    # sauvegarde automatique
    "backup_dir": "",
    "backup_every_days": 7,
    "backup_mirror": False,       # copie aussi les photos originales (miroir incrémental)
    "backup_last": 0,
    "integrity_every_days": 30,
    "integrity_last": 0,
    "path_maps": {},              # bibliothèque partagée : {chemin bibliothèque: [[ancien préfixe, nouveau]]}
    "llm_model": "",
    # v3.1
    "performance": "auto",        # auto | normal | leger (IA légère pour les ordinateurs anciens)
    "redaction_engine": "local",  # local | gemini (compte rendu ; seul le texte est envoyé)
    "gemini_key": "",
    "gemini_model": "gemini-2.5-flash",
    "update_check": True,
    "update_source": "didail84/photomaster",   # dépôt GitHub, ou adresse d'un relais.json (NAS)
    "update_last": 0,
    "update_skip": "",
    "reception_port": 8765,
    "profiles": [],               # [{"name","kind": adulte|enfant,"pin","libraries":[...],"simple":bool}]
    "profile_pin_admin": "",      # code pour quitter le mode simple / changer de profil
}

DEFAULT_LIBRARY_SETTINGS = {
    "folders": [],
    "ai_content": True,           # étiquetage + recherche par le sens (CLIP)
    "ai_faces": True,             # reconnaissance de visages
    "ai_description": False,      # description en phrase (désactivée par défaut)
    "tag_threshold": 0.12,        # probabilité minimale pour une étiquette auto
    "tag_max": 5,
    "search_threshold": 0.20,     # similarité minimale texte→image
    "similar_threshold": 0.70,    # similarité minimale image→image
    "dup_phash_distance": 6,      # quasi-doublons (0 = identique, 64 = tout)
    "dup_clip_similarity": 0.95,
    "blur_threshold": 60.0,
    "dark_threshold": 45.0,
    "bright_threshold": 215.0,
    "face_min_score": 0.85,
    "face_match": 0.42,           # seuil de rattachement d'un visage à une personne
    "face_cluster": 0.48,         # seuil de regroupement de visages inconnus
    "chantier_date_margin_days": 7,
    # v2
    "ocr_mode": "documents",      # off | documents | all
    "geo_neighbors": True,        # position estimée d'après les photos voisines dans le temps
    "geo_neighbor_minutes": 15,
    "burst_seconds": 3,
    "xmp_mode": "off",            # off | sidecar | embed
    "folders_seen": [],           # dossiers déjà importés une première fois (boîte de réception)
    "rules_auto": True,
    # v3
    "voice_from_folders": True,   # importer les mémos vocaux trouvés dans les dossiers surveillés
    "voice_minutes": 10,
    "checklist_auto": True,
    # v3.1
    "species": [],                # espèces végétales proposées (liste importée de L'Herbier de France)
}


def _read_json(path: Path, default: dict) -> dict:
    data = copy.deepcopy(default)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data.update(json.load(f))
    except (OSError, ValueError):
        pass
    return data


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


class AppSettings:
    def __init__(self):
        self.path = app_data_dir() / "app_settings.json"
        self.data = _read_json(self.path, DEFAULT_APP_SETTINGS)
        if not self.data["libraries"]:
            base = app_data_dir() / "libraries"
            self.data["libraries"] = [
                {"name": "Famille", "path": str(base / "Famille"), "kind": "famille"},
                {"name": "Chantiers", "path": str(base / "Chantiers"), "kind": "chantier"},
            ]
            self.save()

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v
        self.save()

    def get(self, k, default=None):
        return self.data.get(k, default)

    def save(self):
        _write_json(self.path, self.data)

    def library_entry(self, name: str) -> dict | None:
        for lib in self.data["libraries"]:
            if lib["name"] == name:
                return lib
        return None

    def add_library(self, name: str, kind: str, path: str | None = None) -> dict:
        if self.library_entry(name):
            raise ValueError(f"La bibliothèque « {name} » existe déjà.")
        path = path or str(app_data_dir() / "libraries" / name)
        entry = {"name": name, "path": path, "kind": kind}
        self.data["libraries"].append(entry)
        self.save()
        return entry


class LibrarySettings:
    def __init__(self, library_dir: Path):
        self.path = library_dir / "settings.json"
        self.data = _read_json(self.path, DEFAULT_LIBRARY_SETTINGS)

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v
        self.save()

    def get(self, k, default=None):
        return self.data.get(k, default)

    def save(self):
        _write_json(self.path, self.data)
