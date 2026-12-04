"""Onglet Carte : photos géolocalisées regroupées, chantiers, sélection d'une zone."""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..config import resource_dir

try:
    from PySide6.QtWebChannel import QWebChannel
    from PySide6.QtWebEngineCore import QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    WEB_OK = True
except Exception:  # pragma: no cover
    WEB_OK = False


class Bridge(QObject):
    zone = Signal(float, float, float, float)
    open_photo = Signal(int)
    show_ids = Signal(list)
    page_ready = Signal()

    @Slot()
    def ready(self):
        self.page_ready.emit()

    @Slot(float, float, float, float)
    def zoneSelected(self, s, w, n, e):
        self.zone.emit(s, w, n, e)

    placed_sig = Signal(float, float)

    @Slot(float, float)
    def placed(self, lat, lon):
        self.placed_sig.emit(lat, lon)

    @Slot(int)
    def openPhoto(self, pid):
        self.open_photo.emit(pid)

    @Slot(str)
    def showIds(self, js):
        try:
            self.show_ids.emit([int(x) for x in json.loads(js)])
        except Exception:
            pass


class MapView(QWidget):
    open_photo = Signal(int, list)
    zone_selected = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.dirty = True
        self.fit_next = True
        self._ready = False
        self._to_place = []
        self._pending_focus = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 4, 8, 4)
        self.info = QLabel()
        bar.addWidget(self.info, 1)
        z = QPushButton("⬚ Filtrer par zone (dessiner)")
        z.setObjectName("primary")
        z.clicked.connect(self.start_zone)
        bar.addWidget(z)
        c = QPushButton("Effacer la zone")
        c.clicked.connect(self.clear_zone)
        bar.addWidget(c)
        f = QPushButton("Recentrer")
        f.clicked.connect(lambda: self._push(fit=True))
        bar.addWidget(f)
        v.addLayout(bar)
        if not WEB_OK:
            lab = QLabel("La carte nécessite le module QtWebEngine (inclus dans PySide6).")
            v.addWidget(lab)
            self.web = None
            return
        self.web = QWebEngineView()
        s = self.web.settings()
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        self.bridge = Bridge()
        self.bridge.page_ready.connect(self._on_ready)
        self.bridge.zone.connect(self._on_zone)
        self.bridge.open_photo.connect(lambda pid: self.open_photo.emit(pid, self._current_ids))
        self.bridge.show_ids.connect(self._on_show_ids)
        self.bridge.placed_sig.connect(self._on_placed)
        self.channel = QWebChannel(self.web.page())
        self.channel.registerObject("bridge", self.bridge)
        self.web.page().setWebChannel(self.channel)
        self.web.setUrl(QUrl.fromLocalFile(str(resource_dir() / "map.html")))
        v.addWidget(self.web, 1)
        self._current_ids = []
        ctx.results_changed.connect(self._mark_dirty)
        ctx.library_changed.connect(lambda: setattr(self, "fit_next", True))

    def _mark_dirty(self):
        self.dirty = True
        if self.isVisible():
            self._push(fit=self.fit_next)

    def showEvent(self, e):
        super().showEvent(e)
        if self.dirty:
            self._push(fit=self.fit_next and self._pending_focus is None)
        if self._pending_focus and self._ready:
            self.focus(*self._pending_focus)

    def _on_ready(self):
        self._ready = True
        self._push(fit=self._pending_focus is None)
        if self._pending_focus:
            self.focus(*self._pending_focus)

    # --- positionnement manuel et vue satellite -------------------------------------
    def place_photos(self, ids):
        if not self.web:
            return
        self._to_place = list(ids)
        self.info.setText(f"📍 Cliquez sur la carte à l'endroit où les {len(ids)} photo(s) ont été prises…")
        self.web.page().runJavaScript("startPlace();")

    def _on_placed(self, lat, lon):
        if not self._to_place:
            return
        from .. import geotag
        geotag.set_manual(self.ctx.lib, self._to_place, lat, lon)
        n = len(self._to_place)
        self._to_place = []
        self.ctx.notify_data()
        self.dirty = True
        self._push()
        self.info.setText(f"{n} photo(s) positionnée(s) en {lat:.5f}, {lon:.5f} (position placée à la main).")

    def focus(self, lat, lon, zoom=17, satellite=True):
        if not self.web or not self._ready:
            self._pending_focus = (lat, lon, zoom, satellite)
            return
        self._pending_focus = None
        self.fit_next = False
        self.web.page().runJavaScript(f"focusOn({lat}, {lon}, {zoom}, {'true' if satellite else 'false'});")

    def _push(self, fit=False):
        if not self.web or not self._ready or not self.ctx.lib:
            return
        lib = self.ctx.lib
        ids = set(self.ctx.result.ids)
        rows = [r for r in lib.db.q("SELECT id, lat, lon, filename FROM photos WHERE lat IS NOT NULL") if r[0] in ids]
        self._current_ids = [r[0] for r in rows]
        data = [[r[0], round(r[1], 6), round(r[2], 6), QUrl.fromLocalFile(str(lib.thumb_path(r[0]))).toString(),
                 r[3]] for r in rows]
        ch = [{"lat": r["lat"], "lon": r["lon"], "r": r["radius_m"] or 300, "name": r["name"]}
              for r in lib.db.q("SELECT * FROM chantiers WHERE lat IS NOT NULL")]
        self.web.page().runJavaScript(f"setPhotos({json.dumps(data)}, {'true' if fit else 'false'});"
                                      f"setChantiers({json.dumps(ch)});")
        n_total = len(ids)
        self.info.setText(f"{len(rows)} photo(s) géolocalisée(s) sur {n_total} dans la sélection · "
                          "clic sur une vignette = ouvrir · clic droit sur un groupe = voir ces photos")
        self.dirty = False
        self.fit_next = False

    def start_zone(self):
        if self.web:
            self.web.page().runJavaScript("startZone();")

    def clear_zone(self):
        if self.web:
            self.web.page().runJavaScript("clearZone();")
        if self.ctx.filter.bbox:
            self.ctx.update_filter(bbox=None)

    def _on_zone(self, s, w, n, e):
        f = self.ctx.filter.copy()
        f.bbox = (s, w, n, e)
        f.place = None
        self.ctx.set_filter(f)
        self.zone_selected.emit()

    def _on_show_ids(self, ids):
        if ids:
            p = self.ctx.lib.db.q1(f"SELECT MIN(lat), MIN(lon), MAX(lat), MAX(lon) FROM photos WHERE id IN "
                                   f"({','.join('?' * len(ids))})", ids)
            pad = 0.0005
            self.ctx.update_filter(bbox=(p[0] - pad, p[1] - pad, p[2] + pad, p[3] + pad))
            self.zone_selected.emit()
