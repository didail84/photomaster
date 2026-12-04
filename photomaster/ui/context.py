"""État partagé de l'application : bibliothèque ouverte, filtres, résultats."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from ..config import AppSettings
from ..library import Library
from ..search import FilterState, SearchEngine, SearchResult, MOIS_AFF
from .thumbs import ThumbCache

VIEW_LABELS = {"private": "🔒 Photos privées", "recovered": "🛟 Récupérées", "species": "🌿 Avec espèce",
               "damaged": "⚠️ Fichiers abîmés", "edited": "🎨 Retouchées", "pano": "🌐 Photos 360°",
               "voice": "🎙 Avec note vocale", "inbox": "📥 À trier", "rejected": "Corbeille", "missing": "Introuvables", "recent": "Ajoutées récemment",
               "nodate": "Sans date fiable", "nogps": "Sans position GPS", "nochantier": "Sans chantier"}
QUALITY_LABELS = {"blur": "Floues", "dark": "Trop sombres", "bright": "Surexposées"}
PLACE_FIELDS = {"place_city": "Commune", "place_dept": "Département", "place_region": "Région",
                "place_country": "Pays", "place_poi": "Lieu"}


class AppContext(QObject):
    library_changed = Signal()
    data_changed = Signal()          # contenu de la base modifié (étiquettes, favoris…)
    results_changed = Signal()
    status = Signal(str)

    def __init__(self):
        super().__init__()
        self.app_settings = AppSettings()
        self.lib: Library | None = None
        self.engine: SearchEngine | None = None
        self.filter = FilterState()
        self.order = "date_desc"
        self.result = SearchResult([], {}, [])
        self.thumbs = ThumbCache()
        self.profile: dict | None = None      # profil de la famille en cours (None = pas de profils)

    @property
    def is_child(self) -> bool:
        from .. import profiles
        return profiles.is_child(self.profile)

    @property
    def can_modify(self) -> bool:
        return not self.is_child and not (self.lib is not None and self.lib.read_only)

    # ------------------------------------------------------------------ bibliothèque
    def open_library(self, name: str, read_only: bool = False):
        """Peut lever LibraryLocked (bibliothèque partagée déjà ouverte en écriture sur un autre poste)."""
        entry = self.app_settings.library_entry(name) or self.app_settings["libraries"][0]
        if self.is_child:
            read_only = True          # profil enfant : consultation seulement
        pm = (self.app_settings.get("path_maps") or {}).get(entry["path"], [])
        new = Library(entry["name"], entry["path"], entry.get("kind", "famille"), read_only=read_only,
                      shared=bool(entry.get("shared")), path_map=pm)
        if self.lib is not None:
            self.lib.close()
        self.lib = new
        self.engine = SearchEngine(self.lib)
        self.app_settings["current_library"] = entry["name"]
        self.filter = FilterState(hide_private=self.is_child)
        self.thumbs.invalidate()
        self.library_changed.emit()
        self.search()

    # ------------------------------------------------------------------ filtres
    def set_filter(self, f: FilterState):
        if self.is_child:
            f.hide_private = True
        self.filter = f
        self.search()

    def update_filter(self, **kw):
        f = self.filter.copy()
        for k, v in kw.items():
            setattr(f, k, v)
        self.set_filter(f)

    def clear_filter(self, keep_text=False):
        f = FilterState()
        if keep_text:
            f.text = self.filter.text
        self.set_filter(f)

    def search(self):
        if self.engine is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.result = self.engine.run(self.filter, self.order)
        except Exception as e:  # une recherche ne doit jamais planter l'appli
            self.result = SearchResult([], {}, [f"erreur de recherche : {e}"])
        finally:
            QApplication.restoreOverrideCursor()
        self.results_changed.emit()

    def notify_data(self):
        self.data_changed.emit()

    # ------------------------------------------------------------------ puces de filtres
    def chips(self) -> list[tuple[str, str, object]]:
        """[(attribut, libellé, valeur)] des filtres actifs, pour les puces cliquables."""
        f, db = self.filter, self.lib.db if self.lib else None
        out = []
        if f.text:
            out.append(("text", f"🔎 « {f.text} »", None))
        if f.similar_to is not None or f.similar_vec is not None:
            out.append(("similar", f"🖼️ Similaires à {f.similar_label or 'une photo'}", None))
        if f.view != "all":
            out.append(("view", VIEW_LABELS.get(f.view, f.view), None))
        for pid in f.person_ids:
            r = db.q1("SELECT id, name FROM persons WHERE id=?", (pid,)) if db else None
            out.append(("person_ids", f"👤 {(r['name'] if r and r['name'] else f'Personne n°{pid}')}", pid))
        for tid in f.tag_ids:
            n = db.scalar("SELECT name FROM tags WHERE id=?", (tid,)) if db else tid
            out.append(("tag_ids", f"🏷️ {n}", tid))
        for c in f.categories:
            out.append(("categories", f"🗂️ {c}", c))
        if f.year:
            lab = f"📅 {f.year}" + (f" {MOIS_AFF[f.month]}" if f.month else "")
            out.append(("year", lab, None))
        if f.months and not f.year:
            out.append(("months", "📅 " + ", ".join(MOIS_AFF[m] for m in f.months), None))
        if f.day:
            out.append(("day", f"📅 {datetime.fromisoformat(f.day).strftime('%d/%m/%Y')}", None))
        if f.date_from or f.date_to:
            a = datetime.fromtimestamp(f.date_from).strftime("%d/%m/%Y") if f.date_from else "…"
            b = datetime.fromtimestamp(f.date_to).strftime("%d/%m/%Y") if f.date_to else "…"
            out.append(("dates", f"📅 {a} → {b}", None))
        if f.place:
            out.append(("place", f"📍 {f.place[1]}", None))
        if f.bbox:
            out.append(("bbox", "🗺️ Zone sur la carte", None))
        if f.chantier_id:
            n = db.scalar("SELECT name FROM chantiers WHERE id=?", (f.chantier_id,)) if db else f.chantier_id
            out.append(("chantier_id", f"🏗️ {n}", None))
        if f.work_only:
            out.append(("work_only", "🏗️ Photos de chantier", None))
        if f.album_id:
            n = db.scalar("SELECT name FROM albums WHERE id=?", (f.album_id,)) if db else f.album_id
            out.append(("album_id", f"🗂️ Album {n}", None))
        if f.camera:
            out.append(("camera", f"📷 {f.camera}", None))
        if f.favorite:
            out.append(("favorite", "⭐ Favoris", None))
        if f.rating_min:
            out.append(("rating_min", "★" * f.rating_min + " et plus", None))
        if f.color:
            out.append(("color", f"🎨 {f.color}", None))
        if f.quality:
            out.append(("quality", QUALITY_LABELS[f.quality], None))
        if f.phase:
            out.append(("phase", f"Phase : {f.phase}", None))
        if f.media:
            out.append(("media", {"video": "🎬 Vidéos", "photo": "📷 Photos seulement", "drone": "🚁 Drone"}[f.media], None))
        if f.annotated:
            out.append(("annotated", "✏️ Annotées", None))
        if f.has_reserve:
            out.append(("has_reserve", "⚠️ Liées à une réserve", None))
        if f.source:
            from ..sources import label
            out.append(("source", label(f.source), None))
        if f.copies:
            out.append(("copies", "♊ Copies dont l'original existe", None))
        if f.species_id:
            r = db.q1("SELECT nom, latin, invasive FROM species WHERE id=?", (f.species_id,)) if db else None
            out.append(("species_id", ("⚠ " if r and r["invasive"] else "🌿 ") + ((r["nom"] or r["latin"]) if r else "?"),
                        None))
        if f.repere:
            out.append(("repere", f"📍 Point de vue « {f.repere} »", None))
        return out

    def remove_chip(self, attr: str, value=None):
        f = self.filter.copy()
        if attr in ("person_ids", "tag_ids", "categories"):
            lst = getattr(f, attr)
            if value in lst:
                lst.remove(value)
        elif attr == "similar":
            f.similar_to = None
            f.similar_vec = None
            f.similar_label = ""
        elif attr == "view":
            f.view = "all"
        elif attr == "year":
            f.year = None
            f.month = None
        elif attr == "months":
            f.months = []
        elif attr == "dates":
            f.date_from = f.date_to = None
        elif attr == "text":
            f.text = ""
        elif attr in ("favorite", "work_only", "annotated", "has_reserve", "copies"):
            setattr(f, attr, False)
        elif attr == "rating_min":
            f.rating_min = 0
        else:
            setattr(f, attr, None)
        self.set_filter(f)
