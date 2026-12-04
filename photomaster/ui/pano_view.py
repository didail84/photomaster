"""Visionneuse de photos 360° (équirectangulaires) avec Pannellum, hors ligne."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from ..config import resource_dir

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="{css}"><script src="{js}"></script>
<style>html,body,#p{{margin:0;height:100%;background:#000}}</style></head>
<body><div id="p"></div><script>
pannellum.viewer('p', {{type:'equirectangular', panorama:{img}, autoLoad:true, showZoomCtrl:true,
  showFullscreenCtrl:true, compass:false, hfov:100, autoRotate:-2,
  strings:{{loadButtonLabel:'Cliquer pour charger', loadingLabel:'Chargement…',
    noWebGLMsg:"La vue 360° a besoin de l'accélération graphique (WebGL), indisponible sur ce poste.<br>Mettez à jour le pilote de la carte graphique, ou utilisez « Ouvrir » pour voir la photo à plat.",
    genericWebGLError:"Erreur d'affichage 3D (WebGL) : mettez à jour le pilote graphique.",
    textureSizeError:"Cette photo est trop grande pour la carte graphique de ce poste.",
    unknownError:"Erreur inconnue."}}}});
</script></body></html>"""


class PanoDialog(QDialog):
    def __init__(self, lib, pid: int, parent=None):
        super().__init__(parent, Qt.Window)
        p = lib.db.photo(pid)
        self.setWindowTitle(f"Vue 360° — {p['filename']}  (glisser pour tourner, molette pour zoomer)")
        self.resize(1300, 820)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        try:
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except Exception:
            v.addWidget(QLabel("La vue 360° nécessite le module QtWebEngine."))
            return
        a = resource_dir() / "pannellum"
        html = PAGE.format(css=QUrl.fromLocalFile(str(a / "pannellum.css")).toString(),
                           js=QUrl.fromLocalFile(str(a / "pannellum.js")).toString(),
                           img=json.dumps(QUrl.fromLocalFile(lib.real_path(p["path"])).toString()))
        self._tmp = Path(tempfile.mkdtemp(prefix="pm_pano_")) / "pano.html"
        self._tmp.write_text(html, encoding="utf-8")
        self.web = QWebEngineView()
        s = self.web.settings()
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        self.web.setUrl(QUrl.fromLocalFile(str(self._tmp)))
        v.addWidget(self.web)
