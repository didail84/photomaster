"""Fenêtres de la version 3.1 : diagnostic, mises à jour, réception Wi-Fi, export pour la page Claude,
espèces végétales, pointage, photos récupérées, profils et mode simple, désinstallation, réglages."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QRadioButton, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QToolButton, QVBoxLayout, QWidget)

from .. import APP_NAME, APP_VERSION
from .thumbs import pil_to_qimage
from .workers import FuncWorker

# Page Claude « PhotoMaster — consultation » (mode réduit, lit l'export .json)
CLAUDE_PAGE_URL = "https://claude.ai/artifact/6s9hh5HvTKTJTbi1F5qomB"


def _wrap(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    return lab


def _hint(text: str) -> QLabel:
    lab = _wrap(text)
    lab.setObjectName("understood")
    return lab


# ============================================================================================ diagnostic
class DiagnosticDialog(QDialog):
    COLORS = {"ok": "#2e7d5b", "erreur": "#c0392b", "absent": "#7a869a", "info": "#b45309"}

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Vérifier mon installation")
        self.resize(980, 620)
        v = QVBoxLayout(self)
        v.addWidget(_wrap("PhotoMaster vérifie chaque fonction sur cet ordinateur : Internet, météo, cartes, modèles "
                          "d'IA, micro, affichage 3D (vue 360°), vidéo… Si quelque chose ne marche pas, copiez le "
                          "rapport et envoyez-le."))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["", "Fonction", "Résultat et conseil"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setWordWrap(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        v.addWidget(self.table, 1)
        self.state = _hint("Vérification en cours…")
        v.addWidget(self.state)
        row = QHBoxLayout()
        self.again = QPushButton("Recommencer")
        self.again.clicked.connect(self.run)
        cp = QPushButton("Copier le rapport")
        cp.clicked.connect(self.copy)
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        row.addWidget(self.again)
        row.addStretch()
        row.addWidget(cp)
        row.addWidget(close)
        v.addLayout(row)
        self.results: list[dict] = []
        self._web = None
        QTimer.singleShot(50, self.run)

    def _add(self, r: dict):
        from ..diagnostic import ICONS
        i = self.table.rowCount()
        self.table.insertRow(i)
        ic = QTableWidgetItem(ICONS.get(r["etat"], "?"))
        ic.setForeground(QColor(self.COLORS.get(r["etat"], "#000")))
        f = ic.font()
        f.setBold(True)
        f.setPointSize(f.pointSize() + 3)
        ic.setFont(f)
        ic.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(i, 0, ic)
        self.table.setItem(i, 1, QTableWidgetItem(r["nom"]))
        txt = r["detail"] + (f"\n→ {r['conseil']}" if r.get("conseil") and r["etat"] != "ok" else "")
        self.table.setItem(i, 2, QTableWidgetItem(txt))
        self.table.resizeRowToContents(i)
        self.results.append(r)

    def run(self):
        from .. import diagnostic
        self.table.setRowCount(0)
        self.results = []
        self.again.setEnabled(False)
        self.state.setText("Vérification en cours (jusqu'à 30 secondes)…")
        app = self.ctx.app_settings
        self._w = FuncWorker(lambda progress, cancel: diagnostic.run(app, lambda a, b: progress("", a, b), cancel))
        self._w.finished_ok.connect(self._core_done)
        self._w.failed.connect(lambda e: (self.state.setText("Erreur : " + e.strip().splitlines()[-1]),
                                          self.again.setEnabled(True)))
        self._w.start()

    def _core_done(self, res):
        for r in res:
            self._add(r)
        self._ui_tests()

    def _ui_tests(self):
        from ..diagnostic import R
        # micro (testé dans un processus à part : un pilote audio défaillant ne doit pas fermer PhotoMaster)
        ok, info = probe_microphones()
        if ok is None:
            self._add(R("Micro (notes vocales)", "erreur", "le système audio ne répond pas ou plante",
                        "Vérifiez le son de l'ordinateur (pilote audio). Les mémos enregistrés avec le téléphone "
                        "peuvent toujours être importés."))
        elif ok:
            self._add(R("Micro (notes vocales)", "ok", info))
        else:
            self._add(R("Micro (notes vocales)", "erreur", "aucun micro détecté",
                        "Branchez un micro ou un casque, ou importez les mémos enregistrés avec le téléphone. "
                        "Sur Mac : Réglages Système ▸ Confidentialité ▸ Micro ▸ autoriser PhotoMaster."))
        # affichage 3D (vue 360°)
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except Exception:
            self._add(R("Affichage 3D (vue 360°)", "erreur", "QtWebEngine absent", "Relancez l'installation."))
            return self._finish()
        self._web = QWebEngineView()
        self._web.resize(10, 10)
        self._web.setHtml("<html><body><script>var c=document.createElement('canvas');"
                          "document.title=(c.getContext('webgl')||c.getContext('experimental-webgl'))?'webgl-ok':'webgl-non';"
                          "</script></body></html>")
        self._web_timer = QTimer(self)
        self._web_timer.setSingleShot(True)
        self._web_timer.timeout.connect(self._web_result)
        self._web.titleChanged.connect(lambda _t: self._web_timer.start(10))
        QTimer.singleShot(8000, self._web_result)

    def _web_result(self):
        from ..diagnostic import R
        if self._web is None:
            return
        t = self._web.title()
        if t == "webgl-ok":
            self._add(R("Affichage 3D (vue 360°)", "ok", "WebGL disponible"))
        else:
            self._add(R("Affichage 3D (vue 360°)", "erreur", "WebGL indisponible",
                        "Mettez à jour le pilote de la carte graphique. Les photos 360° restent visibles à plat."))
        self._web.deleteLater()
        self._web = None
        self._finish()

    def _finish(self):
        bad = sum(1 for r in self.results if r["etat"] == "erreur")
        self.state.setText("Tout fonctionne ✔" if not bad else f"{bad} point(s) à regarder : voir les conseils.")
        self.again.setEnabled(True)

    def copy(self):
        from ..diagnostic import as_text
        QApplication.clipboard().setText(as_text(self.results))
        self.state.setText("Rapport copié : collez-le dans un message (Ctrl+V).")


MIC_PROBE = ("import sys\nfrom PySide6.QtCore import QCoreApplication\nfrom PySide6.QtMultimedia import QMediaDevices\n"
             "a = QCoreApplication(sys.argv)\nm = QMediaDevices.audioInputs()\n"
             "print('MICS:' + ' | '.join(x.description() for x in m[:2]) if m else 'MICS:')\n")


_AUDIO_OUT_OK = None


def audio_output_safe() -> bool:
    """La sortie son peut-elle être ouverte sans risque ? (testé une fois, dans un processus à part)"""
    global _AUDIO_OUT_OK
    if _AUDIO_OUT_OK is None:
        if os.environ.get("PHOTOMASTER_NO_AUDIO"):
            _AUDIO_OUT_OK = False
        elif getattr(sys, "frozen", False):
            _AUDIO_OUT_OK = True
        else:
            code = ("import sys\nfrom PySide6.QtCore import QCoreApplication\nfrom PySide6.QtMultimedia import "
                    "QAudioOutput, QMediaDevices\na = QCoreApplication(sys.argv)\nQMediaDevices.audioOutputs()\n"
                    "o = QAudioOutput()\nprint('AUDIO-OK')\n")
            try:
                env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
                r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20, env=env)
                _AUDIO_OUT_OK = r.returncode == 0 and "AUDIO-OK" in r.stdout
            except (OSError, subprocess.TimeoutExpired):
                _AUDIO_OUT_OK = False
    return _AUDIO_OUT_OK


def probe_microphones() -> tuple[bool | None, str]:
    """(True, noms) si un micro existe, (False, '') sinon, (None, raison) si l'audio plante ou ne répond pas."""
    if getattr(sys, "frozen", False):
        try:
            from PySide6.QtMultimedia import QMediaDevices
            m = QMediaDevices.audioInputs()
            return (bool(m), ", ".join(x.description() for x in m[:2]))
        except Exception as e:
            return None, str(e)
    try:
        env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
        r = subprocess.run([sys.executable, "-c", MIC_PROBE], capture_output=True, text=True, timeout=20, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    line = next((x for x in r.stdout.splitlines() if x.startswith("MICS:")), None)
    if r.returncode != 0 or line is None:
        return None, f"code {r.returncode}"
    names = line[5:].strip()
    return (bool(names), names)


# ============================================================================================ mises à jour
def check_updates(win, ctx, manual: bool = False):
    from .. import updates
    app = ctx.app_settings
    w = FuncWorker(lambda progress, cancel: updates.check(app, force=manual))
    win._update_worker = w

    def done(info):
        if info.get("skipped"):
            return
        if not info.get("available"):
            if manual:
                QMessageBox.information(win, "Mises à jour", f"{APP_NAME} {APP_VERSION} est à jour.")
            return
        box = QMessageBox(win)
        box.setWindowTitle("Nouvelle version")
        box.setIcon(QMessageBox.Information)
        notes = (info.get("notes") or "").strip()
        box.setText(f"{APP_NAME} {info['version']} est disponible (vous avez la {APP_VERSION}).")
        box.setInformativeText((notes[:600] + ("…" if len(notes) > 600 else "") + "\n\n" if notes else "")
                               + "Téléchargez le kit d'installation puis lancez « Installer » : vos bibliothèques "
                                 "sont conservées. Si vous utilisez Relais, il s'en occupe.")
        go = box.addButton("Ouvrir la page de téléchargement", QMessageBox.AcceptRole)
        later = box.addButton("Plus tard", QMessageBox.RejectRole)
        skip = box.addButton("Ignorer cette version", QMessageBox.DestructiveRole)
        box.setDefaultButton(go)
        box.exec()
        if box.clickedButton() is go:
            QDesktopServices.openUrl(QUrl(info["url"]))
        elif box.clickedButton() is skip:
            app.data["update_skip"] = info["version"]
            app.save()
        del later

    def failed(err):
        if manual:
            QMessageBox.information(win, "Mises à jour", "Impossible de vérifier les mises à jour :\n"
                                    + err.strip().splitlines()[-1][:300] + "\n\nVérifiez Internet, ou la source dans "
                                    "Réglages ▸ Mises à jour.")

    w.finished_ok.connect(done)
    w.failed.connect(failed)
    w.start()


# ============================================================================================ réception Wi-Fi
class _Bridge(QObject):
    received = Signal(dict)


class ReceptionDialog(QDialog):
    def __init__(self, ctx, parent=None, on_close=None):
        super().__init__(parent)
        from .. import reception
        self.ctx = ctx
        self.on_close = on_close
        self.count = 0
        self.setWindowTitle("Recevoir des photos du téléphone (Wi-Fi)")
        self.resize(760, 640)
        v = QVBoxLayout(self)
        v.addWidget(_wrap("<b>1.</b> Le téléphone et l'ordinateur doivent être sur le <b>même Wi-Fi</b>.<br>"
                          "<b>2.</b> Scannez le code avec l'appareil photo du téléphone, ou tapez l'adresse dans "
                          "Safari / Chrome.<br><b>3.</b> Touchez « Choisir des photos ou vidéos » : elles arrivent ici "
                          "avec leur date d'origine, sans passer par WhatsApp."))
        row = QHBoxLayout()
        self.qr = QLabel()
        self.qr.setFixedSize(260, 260)
        self.qr.setAlignment(Qt.AlignCenter)
        self.qr.setStyleSheet("background:white; border:1px solid #ccc;")
        row.addWidget(self.qr)
        right = QVBoxLayout()
        self.url = QLabel()
        self.url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.url.setWordWrap(True)
        fnt = QFont()
        fnt.setPointSize(15)
        fnt.setBold(True)
        self.url.setFont(fnt)
        right.addWidget(self.url)
        self.dest = _hint("")
        right.addWidget(self.dest)
        self.counter = QLabel("Aucune photo reçue pour l'instant.")
        f2 = QFont()
        f2.setPointSize(13)
        self.counter.setFont(f2)
        right.addWidget(self.counter)
        right.addStretch()
        row.addLayout(right, 1)
        v.addLayout(row)
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        v.addWidget(_hint("Sécurité : seul un téléphone qui a scanné ce code peut envoyer, et rien ne peut être lu "
                          "sur l'ordinateur. Le service s'arrête quand vous fermez cette fenêtre. La première fois, "
                          "autorisez PhotoMaster si le pare-feu le demande. Selon l'iPhone, la position GPS peut être "
                          "retirée par le téléphone."))
        bb = QHBoxLayout()
        bb.addStretch()
        close = QPushButton("Terminer et analyser les photos reçues")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        bb.addWidget(close)
        v.addLayout(bb)
        self.bridge = _Bridge()
        self.bridge.received.connect(self._on_file)
        dest = reception.dest_for(ctx.lib)
        self.server = reception.Server(dest, ctx.lib.name, int(ctx.app_settings.get("reception_port", 8765)),
                                       on_file=lambda rec: self.bridge.received.emit(rec))
        try:
            url = self.server.start()
        except OSError as e:
            self.server = None
            self.url.setText("Impossible de démarrer la réception.")
            self.dest.setText(f"{e}\n→ Le port {ctx.app_settings.get('reception_port', 8765)} est peut-être déjà "
                              "utilisé : changez-le dans Réglages ▸ Ordinateur et IA.")
            return
        if not reception.local_ip():
            self.dest.setText("⚠ Aucun réseau local détecté : connectez l'ordinateur au Wi-Fi ou à la box.")
        self.url.setText(url)
        self.dest.setText(f"Les fichiers sont rangés dans : {dest}")
        img = reception.qr_image(url, box=6)
        if img is not None:
            self.qr.setPixmap(QPixmap.fromImage(pil_to_qimage(img)).scaled(250, 250, Qt.KeepAspectRatio,
                                                                           Qt.SmoothTransformation))
        else:
            self.qr.setText("(QR code indisponible :\ntapez l'adresse)")
        if not ctx.lib.read_only and str(dest) not in ctx.lib.folders():
            dest.mkdir(parents=True, exist_ok=True)
            ctx.lib.add_folder(str(dest))

    def _on_file(self, rec):
        self.count += 1
        size = rec["size"] / 1024 ** 2
        self.list.insertItem(0, f"✔ {rec['name']}  ({size:.1f} Mo)")
        self.counter.setText(f"{self.count} fichier(s) reçu(s)")

    def done(self, r):
        if self.server is not None:
            self.server.stop()
            self.server = None
        if self.on_close:
            self.on_close(self.count)
        super().done(r)


# ============================================================================================ export page Claude
class ClaudeExportDialog(QDialog):
    def __init__(self, ctx, parent=None, preselect: int | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Exporter pour la page Claude (consultation sans installation)")
        self.resize(640, 600)
        v = QVBoxLayout(self)
        v.addWidget(_wrap("Crée un fichier <b>.json</b> à ouvrir dans la page Claude « PhotoMaster — consultation » "
                          "depuis n'importe quel ordinateur (par exemple le PC du travail), sans rien installer : "
                          "fiches, journal avec météo, photos obligatoires, réserves, notes vocales et miniatures. "
                          "Les originaux ne sont pas exportés ; les photos privées non plus."))
        self.list = QListWidget()
        for r in ctx.lib.db.q("SELECT id, name, city FROM chantiers ORDER BY COALESCE(start_date,'') DESC, name"):
            it = QListWidgetItem(r["name"] + (f" — {r['city']}" if r["city"] else ""))
            it.setData(Qt.UserRole, r["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if (preselect is None or r["id"] == preselect) and
                             (preselect is not None or self.list.count() < 5) else Qt.Unchecked)
            self.list.addItem(it)
        v.addWidget(self.list, 1)
        f = QFormLayout()
        self.maxp = QSpinBox()
        self.maxp.setRange(5, 400)
        self.maxp.setValue(80)
        self.maxp.setSuffix(" photos par chantier au plus")
        f.addRow("Photos :", self.maxp)
        self.size = QComboBox()
        for px, lab in ((320, "Petites (fichier léger)"), (480, "Moyennes — recommandé"), (720, "Grandes")):
            self.size.addItem(lab, px)
        self.size.setCurrentIndex(1)
        f.addRow("Miniatures :", self.size)
        self.anon = QCheckBox("Flouter les visages et les plaques d'immatriculation")
        self.anon.setChecked(True)
        f.addRow("", self.anon)
        v.addLayout(f)
        link = QLabel(f"<a href='{CLAUDE_PAGE_URL}'>Ouvrir la page Claude « PhotoMaster — consultation »</a>")
        link.setOpenExternalLinks(True)
        v.addWidget(link)
        self.state = _hint("")
        v.addWidget(self.state)
        bb = QDialogButtonBox()
        self.go = bb.addButton("Exporter…", QDialogButtonBox.AcceptRole)
        bb.addButton("Fermer", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.export)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def ids(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]

    def export(self):
        ids = self.ids()
        if not ids:
            QMessageBox.information(self, "Export", "Cochez au moins un chantier.")
            return
        from datetime import date
        dest, _ = QFileDialog.getSaveFileName(self, "Enregistrer l'export", str(
            Path.home() / f"PhotoMaster consultation {date.today():%Y-%m-%d}.json"), "Export PhotoMaster (*.json)")
        if not dest:
            return
        from .. import claude_pack
        lib = self.ctx.lib
        kw = dict(thumb_px=self.size.currentData(), max_photos=self.maxp.value(), anonymize=self.anon.isChecked())
        self.go.setEnabled(False)
        self.state.setText("Préparation des miniatures…")
        self._w = FuncWorker(lambda progress, cancel: claude_pack.export(
            lib, ids, dest, progress=lambda a, b: progress("", a, b), cancel=cancel, **kw), lib=lib)
        self._w.progress.connect(lambda _s, a, b: self.state.setText(f"Préparation des miniatures… {a * 100 // max(1, b)} %"))
        self._w.finished_ok.connect(lambda p: (self.go.setEnabled(True), self.state.setText(
            f"✔ Export enregistré ({Path(p).stat().st_size / 1024 ** 2:.1f} Mo) : {p}\nDans la page Claude, cliquez "
            "« Ouvrir un export PhotoMaster » et choisissez ce fichier (clé USB, e-mail, Drive…).")))
        self._w.failed.connect(lambda e: (self.go.setEnabled(True), self.state.setText("Erreur : " + e.strip().splitlines()[-1])))
        self._w.start()


# ============================================================================================ espèces
class SpeciesDialog(QDialog):
    """Associer des espèces végétales aux photos sélectionnées."""

    def __init__(self, ctx, ids: list[int], parent=None):
        super().__init__(parent)
        from .. import species
        self.ctx, self.ids = ctx, ids
        species.ensure_base(ctx.lib)
        self.setWindowTitle(f"Espèces végétales — {len(ids)} photo(s)")
        self.resize(560, 620)
        v = QVBoxLayout(self)
        v.addWidget(_hint("Cochez les plantes visibles sur la photo. Les espèces invasives sont en rouge. La liste se "
                          "complète en important celle de L'Herbier de France (Réglages ▸ Espèces)."))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher : roseau, iris, Typha, jussie…")
        self.search.textChanged.connect(self.fill)
        v.addWidget(self.search)
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        nb = QPushButton("Nouvelle espèce…")
        nb.clicked.connect(self.new)
        row.addWidget(nb)
        row.addStretch()
        v.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.apply)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        db = ctx.lib.db
        marks = ",".join("?" * len(ids))
        self.counts = {r[0]: r[1] for r in db.q(f"""SELECT species_id, COUNT(*) FROM photo_species
                                                   WHERE photo_id IN ({marks}) GROUP BY species_id""", ids)}
        self.state: dict[int, Qt.CheckState] = {}
        self.fill()

    def fill(self):
        from .. import species
        self.list.blockSignals(True)
        self.list.clear()
        for r in species.all_species(self.ctx.lib, self.search.text()):
            it = QListWidgetItem(("⚠ " if r["invasive"] else "") + species.label(r)
                                 + (f"  — {r['categorie']}" if r["categorie"] else ""))
            it.setData(Qt.UserRole, r["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            n = self.counts.get(r["id"], 0)
            default = Qt.Checked if n == len(self.ids) else (Qt.PartiallyChecked if n else Qt.Unchecked)
            it.setCheckState(self.state.get(r["id"], default))
            if r["invasive"]:
                it.setForeground(QColor("#c0392b"))
                it.setToolTip("Espèce exotique envahissante : à signaler et à éliminer selon les règles en vigueur.")
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.list.itemChanged.connect(lambda it: self.state.__setitem__(it.data(Qt.UserRole), it.checkState()))

    def new(self):
        from .. import species
        latin, ok = QInputDialog.getText(self, "Nouvelle espèce", "Nom latin (ex. Carex elata) :")
        if not ok or not latin.strip():
            return
        nom, _ = QInputDialog.getText(self, "Nouvelle espèce", "Nom français (facultatif) :")
        inv = QMessageBox.question(self, "Nouvelle espèce", "Est-ce une espèce invasive ?",
                                   QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
        sid = species.upsert(self.ctx.lib, latin.strip(), (nom or "").strip(), invasive=int(inv))
        self.state[sid] = Qt.Checked
        self.search.setText(latin.strip())
        self.fill()

    def apply(self):
        from .. import species
        for sid, st in self.state.items():
            if st == Qt.Checked:
                species.add(self.ctx.lib, self.ids, sid)
            elif st == Qt.Unchecked:
                species.remove(self.ctx.lib, self.ids, sid)
        self.accept()


class SpeciesTab(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        v = QVBoxLayout(self)
        v.addWidget(_wrap("Plantes que l'on peut indiquer sur les photos (clic droit ▸ 🌿 Espèce végétale). Une liste "
                          "de base est fournie (hélophytes, plantes aquatiques, arbres de berge, invasives). Importez "
                          "l'export de <b>L'Herbier de France</b> (fichier JSON ou CSV) pour avoir toute la flore."))
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        for txt, fn in (("Importer depuis L'Herbier de France…", self.import_), ("Ajouter…", self.add),
                        ("Supprimer", self.delete)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        self.fill()

    def fill(self):
        from .. import species
        species.ensure_base(self.ctx.lib)
        self.list.clear()
        for r in species.all_species(self.ctx.lib):
            it = QListWidgetItem(("⚠ " if r["invasive"] else "") + species.label(r)
                                 + (f"  · {r['n']} photo(s)" if r["n"] else ""))
            it.setData(Qt.UserRole, r["id"])
            if r["invasive"]:
                it.setForeground(QColor("#c0392b"))
            self.list.addItem(it)

    def import_(self):
        from .. import species
        f, _ = QFileDialog.getOpenFileName(self, "Export de L'Herbier de France", str(Path.home()),
                                           "Liste de plantes (*.json *.csv *.txt)")
        if not f:
            return
        try:
            r = species.import_herbier(self.ctx.lib, f)
        except Exception as e:
            QMessageBox.warning(self, "Import", f"Fichier illisible : {e}")
            return
        QMessageBox.information(self, "Import", f"{r['ajoutees']} espèce(s) ajoutée(s), {r['mises_a_jour']} mise(s) "
                                                f"à jour, {r['ignorees']} ligne(s) ignorée(s) (sans nom latin).")
        self.fill()

    def add(self):
        d = SpeciesDialog(self.ctx, [], self)
        d.new()
        self.fill()

    def delete(self):
        it = self.list.currentItem()
        if not it:
            return
        if QMessageBox.question(self, "Supprimer", f"Supprimer « {it.text()} » ? Elle sera retirée des photos.") \
                == QMessageBox.Yes:
            self.ctx.lib.db.x("DELETE FROM species WHERE id=?", (it.data(Qt.UserRole),))
            self.fill()

    def values(self) -> dict:
        return {}


# ============================================================================================ pointage
def import_pointage(win, ctx, cid: int | None = None) -> bool:
    from .. import pointage
    f, _ = QFileDialog.getOpenFileName(win, "Pointage des heures (formulaire Google, Excel ou CSV)", str(Path.home()),
                                       "Pointage (*.csv *.xlsx *.xlsm *.txt)")
    if not f:
        return False
    try:
        r = pointage.import_file(ctx.lib, f, default_chantier=cid)
    except ValueError as e:
        if "Chantier" in str(e) and cid is None:
            rows = ctx.lib.db.q("SELECT id, name FROM chantiers ORDER BY name COLLATE NOCASE")
            if not rows:
                QMessageBox.warning(win, "Pointage", str(e))
                return False
            name, ok = QInputDialog.getItem(win, "Pointage", "Le fichier n'a pas de colonne « Chantier ».\n"
                                            "À quel chantier rattacher ces heures ?", [r["name"] for r in rows], 0, False)
            if not ok:
                return False
            cid = next(r["id"] for r in rows if r["name"] == name)
            r = pointage.import_file(ctx.lib, f, default_chantier=cid)
        else:
            QMessageBox.warning(win, "Pointage", str(e))
            return False
    msg = (f"{r['lignes']} ligne(s) importée(s) sur {r['jours']} jour(s) ; journal de chantier complété pour "
           f"{r['journal']} jour(s).")
    if r["doublons"]:
        msg += f"\n{r['doublons']} ligne(s) déjà importée(s) auparavant (ignorées)."
    if r["illisibles"]:
        msg += f"\n{r['illisibles']} ligne(s) sans date ou sans heures (ignorées)."
    if r["chantiers_inconnus"]:
        msg += "\n\nChantiers non reconnus (créez-les ou corrigez le nom, puis réimportez) :\n" + "\n".join(
            f" • « {k or '(vide)'} » : {v} ligne(s)" for k, v in r["chantiers_inconnus"].items())
    QMessageBox.information(win, "Pointage", msg)
    return True


# ============================================================================================ RecupMaster
class RecupDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.result_stats = None
        self.setWindowTitle("Importer des photos récupérées (RecupMaster / PhotoRec)")
        self.resize(720, 360)
        v = QVBoxLayout(self)
        v.addWidget(_wrap("Choisissez le dossier où RecupMaster (ou PhotoRec) a mis les fichiers récupérés. PhotoMaster "
                          "ignore les vignettes et icônes, ne reprend pas ce qui est déjà dans la bibliothèque, puis "
                          "range le reste par date dans le dossier de destination. Les fichiers récupérés ne sont "
                          "ni supprimés ni modifiés."))
        f = QFormLayout()
        self.src = QLineEdit()
        self.dest = QLineEdit(str(Path.home() / "Pictures" / "Photos récupérées"))
        for label, e in (("Dossier récupéré :", self.src), ("Ranger dans :", self.dest)):
            row = QHBoxLayout()
            row.addWidget(e, 1)
            b = QPushButton("Choisir…")
            b.clicked.connect(lambda _=False, e=e: e.setText(QFileDialog.getExistingDirectory(self, label, e.text()
                                                                                             or str(Path.home())) or e.text()))
            row.addWidget(b)
            f.addRow(label, row)
        self.min = QSpinBox()
        self.min.setRange(100, 4000)
        self.min.setValue(600)
        self.min.setSuffix(" pixels")
        f.addRow("Ignorer les images de moins de :", self.min)
        v.addLayout(f)
        self.state = _hint("")
        v.addWidget(self.state)
        v.addStretch()
        bb = QDialogButtonBox()
        self.go = bb.addButton("Importer", QDialogButtonBox.AcceptRole)
        bb.addButton("Fermer", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.run)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def run(self):
        from .. import recup
        src, dest = self.src.text().strip(), self.dest.text().strip()
        if not src or not Path(src).is_dir():
            QMessageBox.information(self, "Récupération", "Choisissez le dossier récupéré.")
            return
        lib = self.ctx.lib
        mn = self.min.value()
        self.go.setEnabled(False)
        self._w = FuncWorker(lambda progress, cancel: recup.import_folder(
            lib, src, dest, min_side=mn, progress=lambda a, b: progress("", a, b), cancel=cancel), lib=lib)
        self._w.progress.connect(lambda _s, a, b: self.state.setText(f"Examen des fichiers… {a} / {b}"))
        self._w.finished_ok.connect(self._done)
        self._w.failed.connect(lambda e: (self.go.setEnabled(True), self.state.setText("Erreur : " + e.strip().splitlines()[-1])))
        self._w.start()

    def _done(self, r):
        self.result_stats = r
        self.go.setEnabled(True)
        self.state.setText(f"✔ {r['trouves']} fichier(s) examiné(s) : {r['copies']} photo(s) ajoutée(s) "
                           f"({r['sans_date']} sans date), {r['deja']} déjà présente(s), {r['petites']} vignette(s) ou "
                           f"icône(s) ignorée(s), {r['illisibles']} illisible(s).\nL'analyse démarre à la fermeture.")


# ============================================================================================ profils
class ProfilesTab(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        from .. import profiles
        self.ctx = ctx
        self.data = [dict(p) for p in profiles.all_profiles(ctx.app_settings)]
        v = QVBoxLayout(self)
        v.addWidget(_wrap("Un profil par personne de la famille. Au démarrage, PhotoMaster demande qui l'utilise. "
                          "Un profil <b>enfant</b> ne voit que les bibliothèques choisies (Famille par défaut), jamais "
                          "les photos privées, et ne peut rien supprimer ni modifier. Le <b>mode simple</b> affiche de "
                          "grosses images, pour le plus jeune. Sans profil, PhotoMaster s'ouvre directement."))
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        for txt, fn in (("Ajouter…", self.add), ("Modifier…", self.edit), ("Supprimer", self.delete)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        self.fill()

    def fill(self):
        self.list.clear()
        for p in self.data:
            extra = []
            if p.get("kind") == "enfant":
                extra.append("enfant")
                if p.get("simple"):
                    extra.append("mode simple")
                if p.get("libraries"):
                    extra.append("voit : " + ", ".join(p["libraries"]))
            else:
                extra.append("adulte")
            if p.get("pin"):
                extra.append("code 🔒")
            self.list.addItem(f"{'🧒' if p.get('kind') == 'enfant' else '🧑'}  {p['name']}  ({', '.join(extra)})")

    def _form(self, p: dict | None):
        from .. import profiles
        d = QDialog(self)
        d.setWindowTitle("Profil")
        f = QFormLayout(d)
        name = QLineEdit(p["name"] if p else "")
        kind = QComboBox()
        kind.addItem("Adulte", "adulte")
        kind.addItem("Enfant", "enfant")
        kind.setCurrentIndex(1 if p and p.get("kind") == "enfant" else 0)
        pin = QLineEdit()
        pin.setEchoMode(QLineEdit.Password)
        pin.setMaxLength(8)
        pin.setPlaceholderText("laisser vide = inchangé" if p and p.get("pin") else "facultatif, 4 chiffres")
        simple = QCheckBox("Mode simple à grosses images")
        simple.setChecked(bool(p and p.get("simple")))
        libs = QListWidget()
        for lib in self.ctx.app_settings["libraries"]:
            it = QListWidgetItem(lib["name"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            chosen = (p or {}).get("libraries") or [x["name"] for x in self.ctx.app_settings["libraries"]
                                                     if x.get("kind") == "famille"]
            it.setCheckState(Qt.Checked if lib["name"] in chosen else Qt.Unchecked)
            libs.addItem(it)
        libs.setMaximumHeight(110)
        f.addRow("Prénom :", name)
        f.addRow("Type :", kind)
        f.addRow("Code :", pin)
        f.addRow("", simple)
        f.addRow("Bibliothèques (enfant) :", libs)

        def sync():
            ch = kind.currentData() == "enfant"
            simple.setEnabled(ch)
            libs.setEnabled(ch)
        kind.currentIndexChanged.connect(sync)
        sync()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if not d.exec() or not name.text().strip():
            return None
        chosen = [libs.item(i).text() for i in range(libs.count()) if libs.item(i).checkState() == Qt.Checked]
        if p is None:
            p = profiles.make(name.text(), kind.currentData(), pin.text().strip(), chosen, simple.isChecked())
        else:
            p.update(name=name.text().strip(), kind=kind.currentData(), libraries=chosen,
                     simple=simple.isChecked() and kind.currentData() == "enfant")
            if pin.text().strip():
                profiles.set_pin(p, pin.text().strip())
        return p

    def add(self):
        p = self._form(None)
        if p:
            if any(x["name"] == p["name"] for x in self.data):
                QMessageBox.warning(self, "Profil", "Ce prénom existe déjà.")
                return
            self.data.append(p)
            self.fill()

    def edit(self):
        i = self.list.currentRow()
        if i >= 0 and self._form(self.data[i]):
            self.fill()

    def delete(self):
        i = self.list.currentRow()
        if i >= 0:
            self.data.pop(i)
            self.fill()

    def values(self) -> dict:
        return {"profiles": self.data}


def unlock_adult(parent, app_settings, why: str = "") -> bool:
    """Code d'un adulte, ou petite multiplication si aucun adulte n'a de code."""
    from .. import profiles
    if profiles.adults_have_pin(app_settings):
        pin, ok = QInputDialog.getText(parent, "Code parent", (why + "\n\n" if why else "") + "Code d'un adulte :",
                                       QLineEdit.Password)
        if ok and profiles.adult_unlock(app_settings, pin):
            return True
        if ok:
            QMessageBox.warning(parent, "Code parent", "Code incorrect.")
        return False
    q, ans = profiles.challenge()
    v, ok = QInputDialog.getInt(parent, "Question pour les parents", (why + "\n\n" if why else "") + q, 0, 0, 999)
    if ok and v == ans:
        return True
    if ok:
        QMessageBox.information(parent, "Question pour les parents", "Ce n'est pas le bon résultat.")
    return False


class ProfileChooser(QDialog):
    """« Qui utilise PhotoMaster ? » au démarrage."""

    def __init__(self, app_settings, parent=None):
        super().__init__(parent)
        from .. import profiles
        self.app_settings = app_settings
        self.chosen = None
        self.setWindowTitle(APP_NAME)
        v = QVBoxLayout(self)
        t = QLabel("Qui utilise PhotoMaster ?")
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet("font-size: 24px; font-weight: bold; margin: 12px;")
        v.addWidget(t)
        grid = QGridLayout()
        for i, p in enumerate(profiles.all_profiles(app_settings)):
            b = QPushButton(("🧒" if p.get("kind") == "enfant" else "🧑") + "\n" + p["name"])
            b.setMinimumSize(150, 120)
            b.setStyleSheet("font-size: 20px;")
            b.clicked.connect(lambda _=False, p=p: self.pick(p))
            grid.addWidget(b, i // 4, i % 4)
        v.addLayout(grid)

    def pick(self, p):
        from .. import profiles
        if p.get("pin"):
            pin, ok = QInputDialog.getText(self, p["name"], "Code :", QLineEdit.Password)
            if not ok:
                return
            if not profiles.check_pin(p, pin):
                QMessageBox.warning(self, p["name"], "Code incorrect.")
                return
        self.chosen = p
        self.accept()


# ============================================================================================ mode simple
class SimpleMode(QWidget):
    """Écran à grosses images pour les plus jeunes : favoris, personnes, albums, années, diaporama."""
    closed = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent, Qt.Window)
        self.ctx = ctx
        self.ids: list[int] = []
        self.pos = 0
        name = (ctx.profile or {}).get("name", "")
        self.setWindowTitle(f"{APP_NAME} — {name}")
        self.resize(1280, 860)
        self.setStyleSheet("""
            QWidget{background:#fdf7ec;color:#2b2b2b;font-size:20px}
            QPushButton{background:#ffffff;border:3px solid #f0c27b;border-radius:22px;padding:14px;font-size:24px}
            QPushButton:hover{border-color:#e07a2e}
            QPushButton#big{font-size:30px;min-height:150px}
            QListWidget{background:#fdf7ec;border:none}
            QLabel#hello{font-size:34px;font-weight:bold}""")
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.home_btn = QPushButton("🏠  Accueil")
        self.home_btn.clicked.connect(self.home)
        top.addWidget(self.home_btn)
        hello = QLabel(f"Bonjour {name} !")
        hello.setObjectName("hello")
        hello.setAlignment(Qt.AlignCenter)
        top.addWidget(hello, 1)
        quit_ = QPushButton("🚪")
        quit_.setToolTip("Quitter le mode simple (demande un parent)")
        quit_.clicked.connect(self.try_quit)
        top.addWidget(quit_)
        v.addLayout(top)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        # accueil
        self.home_page = QWidget()
        self.home_grid = QGridLayout(self.home_page)
        self.stack.addWidget(self.home_page)
        # liste
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(260, 260))
        self.grid.setGridSize(QSize(290, 320))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setSpacing(12)
        self.grid.itemClicked.connect(self._item_clicked)
        self.stack.addWidget(self.grid)
        # photo
        page = QWidget()
        pv = QVBoxLayout(page)
        self.photo = QLabel()
        self.photo.setAlignment(Qt.AlignCenter)
        self.photo.setMinimumSize(200, 200)
        pv.addWidget(self.photo, 1)
        nav = QHBoxLayout()
        for txt, fn in (("◀", lambda: self.step(-1)), ("▶ Diaporama", self.toggle_show), ("▶", lambda: self.step(1))):
            b = QPushButton(txt)
            b.setMinimumHeight(80)
            b.clicked.connect(fn)
            nav.addWidget(b)
            if txt.startswith("▶ D"):
                self.show_btn = b
        pv.addLayout(nav)
        self.stack.addWidget(page)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.step(1))
        self._items_kind = None
        self.home()

    # --- accueil
    def home(self):
        self.timer.stop()
        while self.home_grid.count():
            w = self.home_grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        db = self.ctx.lib.db
        base = "missing=0 AND is_rejected=0 AND stage>=1 AND COALESCE(private,0)=0"
        tiles = [("⭐\nLes plus belles", lambda: self.show_ids(self._q(f"{base} AND (favorite=1 OR rating>=4)")))]
        if db.scalar("SELECT COUNT(*) FROM persons WHERE name IS NOT NULL AND name<>''", default=0):
            tiles.append(("👨‍👩‍👧\nLes personnes", self.show_persons))
        if db.scalar("SELECT COUNT(*) FROM albums", default=0):
            tiles.append(("🗂️\nLes albums", self.show_albums))
        tiles.append(("📅\nPar année", self.show_years))
        tiles.append(("🎲\nAu hasard", lambda: self.show_ids(self._q(f"{base} ORDER BY RANDOM() LIMIT 60", order=False),
                                                           start=True)))
        for i, (txt, fn) in enumerate(tiles):
            b = QPushButton(txt)
            b.setObjectName("big")
            b.clicked.connect(fn)
            self.home_grid.addWidget(b, i // 3, i % 3)
        self.stack.setCurrentIndex(0)

    def _q(self, where: str, order: bool = True) -> list[int]:
        sql = f"SELECT id FROM photos WHERE {where}" + (" ORDER BY taken_ts DESC" if order else "")
        return [r[0] for r in self.ctx.lib.db.q(sql)]

    def _thumb_icon(self, pid):
        from PySide6.QtGui import QIcon
        p = self.ctx.lib.thumb_path(pid)
        pm = QPixmap(str(p)) if p.exists() else QPixmap()
        return QIcon(pm)

    def _fill(self, entries, kind):
        self._items_kind = kind
        self.grid.clear()
        for label, pid, data in entries:
            it = QListWidgetItem(self._thumb_icon(pid) if pid else QPixmap(), label)
            it.setData(Qt.UserRole, data)
            it.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            self.grid.addItem(it)
        self.stack.setCurrentIndex(1)

    def show_ids(self, ids, start=False):
        self.ids = ids
        if start and ids:
            self.open_photo(0)
            self.toggle_show()
            return
        self._fill([("", pid, i) for i, pid in enumerate(ids[:400])], "photos")

    def show_persons(self):
        db = self.ctx.lib.db
        rows = db.q("""SELECT pe.id, pe.name, (SELECT f.photo_id FROM faces f JOIN photos p ON p.id=f.photo_id
                       WHERE f.person_id=pe.id AND COALESCE(p.private,0)=0 AND p.missing=0 ORDER BY p.quality_score DESC
                       LIMIT 1) AS pid FROM persons pe WHERE pe.name IS NOT NULL AND pe.name<>'' ORDER BY pe.name""")
        self._fill([(r["name"], r["pid"], r["id"]) for r in rows if r["pid"]], "persons")

    def show_albums(self):
        db = self.ctx.lib.db
        rows = db.q("""SELECT a.id, a.name, (SELECT ap.photo_id FROM album_photos ap JOIN photos p ON p.id=ap.photo_id
                       WHERE ap.album_id=a.id AND COALESCE(p.private,0)=0 AND p.missing=0 LIMIT 1) AS pid
                       FROM albums a ORDER BY a.name""")
        self._fill([(r["name"], r["pid"], r["id"]) for r in rows if r["pid"]], "albums")

    def show_years(self):
        db = self.ctx.lib.db
        rows = db.q("""SELECT substr(taken_at,1,4) y, MAX(id) pid FROM photos WHERE missing=0 AND is_rejected=0
                       AND COALESCE(private,0)=0 AND taken_at IS NOT NULL AND date_source<>'fichier'
                       GROUP BY y ORDER BY y DESC""")
        self._fill([(r["y"], r["pid"], r["y"]) for r in rows], "years")

    def _item_clicked(self, it):
        data = it.data(Qt.UserRole)
        base = "p.missing=0 AND p.is_rejected=0 AND COALESCE(p.private,0)=0"
        db = self.ctx.lib.db
        if self._items_kind == "photos":
            self.open_photo(data)
        elif self._items_kind == "persons":
            self.show_ids([r[0] for r in db.q(f"""SELECT DISTINCT p.id FROM photos p JOIN faces f ON f.photo_id=p.id
                                                  WHERE f.person_id=? AND {base} ORDER BY p.taken_ts DESC""", (data,))])
        elif self._items_kind == "albums":
            self.show_ids([r[0] for r in db.q(f"""SELECT p.id FROM photos p JOIN album_photos ap ON ap.photo_id=p.id
                                                  WHERE ap.album_id=? AND {base} ORDER BY p.taken_ts""", (data,))])
        elif self._items_kind == "years":
            self.show_ids([r[0] for r in db.q(f"""SELECT id FROM photos p WHERE substr(taken_at,1,4)=? AND {base}
                                                  ORDER BY taken_ts""", (data,))])

    # --- photo
    def open_photo(self, i):
        if not self.ids:
            return
        self.pos = i % len(self.ids)
        self.stack.setCurrentIndex(2)
        QTimer.singleShot(0, self._render)

    def _render(self):
        from .. import imaging
        pid = self.ids[self.pos]
        p = self.ctx.lib.db.photo(pid)
        try:
            if p["media_type"] == "video":
                pm = QPixmap(str(self.ctx.lib.thumb_path(pid)))
            else:
                img = imaging.open_image(self.ctx.lib.real_path(p["path"]), max_side=1800)
                pm = QPixmap.fromImage(pil_to_qimage(img))
        except Exception:
            pm = QPixmap(str(self.ctx.lib.thumb_path(pid)))
        self.photo.setPixmap(pm.scaled(self.photo.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.stack.currentIndex() == 2:
            self._render()

    def step(self, k):
        if self.ids:
            self.pos = (self.pos + k) % len(self.ids)
            self._render()

    def toggle_show(self):
        if self.timer.isActive():
            self.timer.stop()
            self.show_btn.setText("▶ Diaporama")
        else:
            self.timer.start(int(self.ctx.app_settings.get("slideshow_seconds", 4)) * 1000)
            self.show_btn.setText("⏸ Pause")

    def keyPressEvent(self, e):
        if self.stack.currentIndex() == 2 and e.key() in (Qt.Key_Left, Qt.Key_Right):
            self.step(-1 if e.key() == Qt.Key_Left else 1)
        elif e.key() == Qt.Key_Escape:
            self.home()
        else:
            super().keyPressEvent(e)

    def try_quit(self):
        if unlock_adult(self, self.ctx.app_settings, "Pour quitter le mode simple :"):
            self.timer.stop()
            self._allow_close = True
            self.close()

    def closeEvent(self, e):
        if not getattr(self, "_allow_close", False) and not unlock_adult(self, self.ctx.app_settings,
                                                                          "Pour quitter le mode simple :"):
            e.ignore()
            return
        self.timer.stop()
        self.closed.emit()
        super().closeEvent(e)


# ============================================================================================ désinstallation
def install_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def uninstall_script() -> Path | None:
    name = {"win32": "Desinstaller_Windows.bat", "darwin": "Desinstaller_Mac.command"}.get(sys.platform,
                                                                                          "desinstaller_linux.sh")
    for base in (install_dir(), install_dir().parent):
        p = base / name
        if p.exists():
            return p
    return None


class UninstallDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        from ..config import app_data_dir
        self.ctx = ctx
        self.setWindowTitle(f"Désinstaller {APP_NAME}")
        self.resize(640, 420)
        v = QVBoxLayout(self)
        v.addWidget(_wrap(f"<b>Ce qui est retiré :</b> le programme {APP_NAME} ({install_dir()}), son environnement "
                          "Python, les raccourcis (Bureau, menu Démarrer, Applications) et l'inscription dans la liste "
                          "des programmes de Windows."))
        v.addWidget(_wrap("<b>Vos photos ne sont jamais touchées</b> : elles restent dans leurs dossiers."))
        g = QGroupBox("Données de PhotoMaster (étiquettes, visages, chantiers, journal, miniatures, modèles d'IA)")
        gv = QVBoxLayout(g)
        self.keep = QRadioButton(f"Les garder (recommandé) — pour réinstaller plus tard sans rien perdre\n{app_data_dir()}")
        self.keep.setChecked(True)
        self.drop = QRadioButton("Les mettre à la corbeille aussi (une sauvegarde .zip est faite avant dans Documents)")
        gv.addWidget(self.keep)
        gv.addWidget(self.drop)
        v.addWidget(g)
        self.script = uninstall_script()
        if self.script is None:
            v.addWidget(_hint("Le programme de désinstallation n'a pas été trouvé à côté de PhotoMaster. Utilisez "
                              "« Desinstaller_Windows.bat » ou « Desinstaller_Mac.command » du kit d'installation, "
                              "ou Grand Ménage."))
        v.addWidget(_hint("Vous pouvez aussi désinstaller avec Grand Ménage, ou sous Windows depuis Paramètres ▸ "
                          "Applications."))
        v.addStretch()
        bb = QDialogButtonBox()
        go = bb.addButton("Désinstaller", QDialogButtonBox.DestructiveRole)
        go.setEnabled(self.script is not None)
        bb.addButton("Annuler", QDialogButtonBox.RejectRole)
        go.clicked.connect(self.run)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def run(self):
        if QMessageBox.question(self, "Désinstaller", f"{APP_NAME} va se fermer puis être désinstallé. Continuer ?") \
                != QMessageBox.Yes:
            return
        args = ["--tout" if self.drop.isChecked() else "--garder-donnees", "--depuis-photomaster"]
        s = str(self.script)
        try:
            if sys.platform == "win32":
                subprocess.Popen(["cmd", "/c", "start", "", s] + args, cwd=str(self.script.parent),
                                 creationflags=0x00000008)          # DETACHED_PROCESS
            elif sys.platform == "darwin":
                # « open » ne transmet pas les options au script : petit lanceur .command intermédiaire
                import shlex
                import tempfile
                wrap = Path(tempfile.gettempdir()) / "PhotoMaster_desinstallation.command"
                wrap.write_text("#!/bin/bash\nexec bash " + shlex.quote(s) + " " + " ".join(args) + "\n",
                                encoding="utf-8")
                wrap.chmod(0o755)
                subprocess.Popen(["open", str(wrap)])
            else:
                subprocess.Popen(["bash", s] + args, start_new_session=True)
        except OSError as e:
            QMessageBox.warning(self, "Désinstaller", f"Lancement impossible : {e}")
            return
        self.accept()
        QTimer.singleShot(300, QApplication.instance().quit)


# ============================================================================================ réglages
class ComputerAITab(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        from .. import gemini, perf
        app = ctx.app_settings
        self.ctx = ctx
        f = QFormLayout(self)
        m = perf.machine()
        light, why = perf.auto_light(m)
        ram = f"{m['ram_go']:.0f} Go" if m["ram_go"] else "?"
        f.addRow(_hint(f"Cet ordinateur : {m['systeme']} {m['version']} · {m['processeur']} · {m['coeurs']} cœurs · "
                       f"{ram} de mémoire." + (f" Mode léger conseillé ({why})." if light else "")))
        self.perf = QComboBox()
        for k, lab in (("auto", "Automatique (selon l'ordinateur) — recommandé"),
                       ("leger", "IA légère : modèles plus petits, moins de calculs en parallèle"),
                       ("normal", "Normale")):
            self.perf.addItem(lab, k)
        self.perf.setCurrentIndex(max(0, self.perf.findData(app.get("performance", "auto"))))
        f.addRow("Puissance de l'IA :", self.perf)
        f.addRow(_hint("IA légère : transcription « base » au lieu de « small », rédaction avec un modèle de 1 Go au "
                       "lieu de 2 Go, analyse moins gourmande. Conseillée sur un Mac de 2011 ou un PC avec 4 Go."))
        g = QGroupBox("Rédaction des comptes rendus")
        gv = QVBoxLayout(g)
        self.eng_local = QRadioButton("IA locale (sur l'ordinateur, hors ligne, rien n'est envoyé)")
        self.eng_gem = QRadioButton("Gemini de Google (plus rapide sur un vieil ordinateur ; seul le TEXTE du brouillon "
                                    "est envoyé, jamais les photos)")
        (self.eng_gem if app.get("redaction_engine") == "gemini" else self.eng_local).setChecked(True)
        gv.addWidget(self.eng_local)
        gv.addWidget(self.eng_gem)
        kf = QFormLayout()
        row = QHBoxLayout()
        self.key = QLineEdit(app.get("gemini_key") or "")
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("collez ici la clé Gemini (commence souvent par AIza…)")
        show = QToolButton()
        show.setText("👁")
        show.setCheckable(True)
        show.toggled.connect(lambda on: self.key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        test = QPushButton("Tester")
        test.clicked.connect(self.test_key)
        row.addWidget(self.key, 1)
        row.addWidget(show)
        row.addWidget(test)
        kf.addRow("Clé Gemini :", row)
        self.model = QLineEdit(app.get("gemini_model") or gemini.DEFAULT_MODEL)
        kf.addRow("Modèle :", self.model)
        link = QLabel(f"<a href='{gemini.KEY_URL}'>Obtenir une clé gratuite (Google AI Studio, compte Google)</a>")
        link.setOpenExternalLinks(True)
        kf.addRow("", link)
        gv.addLayout(kf)
        self.key_state = _hint("")
        gv.addWidget(self.key_state)
        f.addRow(g)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(app.get("reception_port", 8765)))
        f.addRow("Réception Wi-Fi — port :", self.port)

    def test_key(self):
        from .. import gemini

        class _S(dict):
            def get(self, k, d=None):
                return dict.get(self, k, d)
        s = _S(gemini_key=self.key.text().strip(), gemini_model=self.model.text().strip())
        self.key_state.setText("Test en cours…")
        self._w = FuncWorker(lambda progress, cancel: gemini.complete("Réponds seulement : OK", s))
        self._w.finished_ok.connect(lambda t: self.key_state.setText(f"✔ Gemini répond : {t[:60]}"))
        self._w.failed.connect(lambda e: self.key_state.setText("✘ " + e.strip().splitlines()[-1].split(": ", 1)[-1]))
        self._w.start()

    def values(self) -> dict:
        return {"performance": self.perf.currentData(),
                "redaction_engine": "gemini" if self.eng_gem.isChecked() else "local",
                "gemini_key": self.key.text().strip(), "gemini_model": self.model.text().strip() or "gemini-2.5-flash",
                "reception_port": self.port.value()}


class UpdatesTab(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        app = ctx.app_settings
        self.ctx = ctx
        f = QFormLayout(self)
        f.addRow(_wrap(f"Version installée : <b>{APP_NAME} {APP_VERSION}</b>"))
        self.auto = QCheckBox("Vérifier au démarrage s'il existe une nouvelle version (une fois par jour)")
        self.auto.setChecked(bool(app.get("update_check", True)))
        f.addRow(self.auto)
        self.src = QLineEdit(app.get("update_source") or "didail84/photomaster")
        f.addRow("Mises à jour depuis :", self.src)
        f.addRow(_hint("« didail84/photomaster » = page GitHub du logiciel. Pour passer par Relais ou par le NAS, "
                       "collez l'adresse de son relais.json (ex. \\\\NAS\\relais\\photomaster\\relais.json ou "
                       "https://…/relais.json). PhotoMaster ne s'installe jamais tout seul : il propose la page de "
                       "téléchargement, ou laisse Relais faire."))
        b = QPushButton("Vérifier maintenant")
        b.clicked.connect(lambda: (self.ctx.app_settings.data.update(update_source=self.src.text().strip()),
                                   check_updates(self, self.ctx, manual=True)))
        f.addRow("", b)

    def values(self) -> dict:
        return {"update_check": self.auto.isChecked(),
                "update_source": self.src.text().strip() or "didail84/photomaster"}
