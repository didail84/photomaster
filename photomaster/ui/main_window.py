"""Fenêtre principale de PhotoMaster."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut, QIcon
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar,
    QPushButton, QSizePolicy, QSplitter, QStackedWidget, QTabWidget, QToolBar, QVBoxLayout, QWidget, QToolButton, QMenu,
)

from .. import APP_NAME, APP_VERSION
from ..socle import MENTION
from ..config import ALL_EXTENSIONS, resource_dir
from ..search import FilterState
from .actions import PhotoActions
from .chantiers_view import ChantiersView
from .context import AppContext
from .dialogs import SettingsDialog
from .filter_bar import FilterBar
from .map_view import MapView
from .people_view import PeopleView
from .photo_grid import PhotoGrid
from .sidebar import Sidebar
from .theme import apply_theme
from .triage_view import TriageView
from .inbox_view import InboxView
from .report_dialogs import BookDialog
from .v3_dialogs import PhotobookDialog
from .memories_view import MemoriesView
from .viewer import Viewer
from .workers import AnalysisWorker
from .v31_dialogs import check_updates

EXAMPLES = ("Exemples : « terrasses bois 2025 » · « chantier avec gabions » · « Mont Ventoux » · "
            "« Noémie et les enfants été 2024 » · « passerelle au-dessus de l'eau »")


def _image_path_from_mime(mime) -> str | None:
    if mime.hasUrls():
        for u in mime.urls():
            p = u.toLocalFile()
            if p and Path(p).suffix.lower() in ALL_EXTENSIONS:
                return p
    return None


class SearchField(QLineEdit):
    """Champ de recherche qui accepte aussi une photo glissée (recherche par image)."""

    def __init__(self, on_image, parent=None):
        super().__init__(parent)
        self.on_image = on_image
        self.setObjectName("search")
        self.setAcceptDrops(True)
        self.setClearButtonEnabled(True)
        self.setPlaceholderText("🔎 Rechercher : « terrasses bois 2025 », « Léo à la plage »…  (ou glissez une photo ici)")

    def dragEnterEvent(self, e):
        if _image_path_from_mime(e.mimeData()):
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dropEvent(self, e):
        p = _image_path_from_mime(e.mimeData())
        if p:
            self.on_image(p)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


class Welcome(QWidget):
    def __init__(self, on_add, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.addStretch()
        t = QLabel("📸  Bienvenue dans PhotoMaster")
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet("font-size: 26px; font-weight: bold;")
        v.addWidget(t)
        s = QLabel("Ajoutez un ou plusieurs dossiers de photos (disque, disque externe, NAS…).\n"
                   "PhotoMaster les analyse sur votre ordinateur, sans rien envoyer sur Internet,\n"
                   "et ne déplace ni ne modifie jamais vos fichiers.")
        s.setAlignment(Qt.AlignCenter)
        v.addWidget(s)
        b = QPushButton("＋  Ajouter un dossier de photos")
        b.setObjectName("primary")
        b.setFixedWidth(320)
        b.clicked.connect(on_add)
        h = QHBoxLayout()
        h.addStretch()
        h.addWidget(b)
        h.addStretch()
        v.addSpacing(16)
        v.addLayout(h)
        v.addStretch()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.ctx = AppContext()
        self.worker = None
        self.viewers = []
        self.setWindowTitle(APP_NAME)
        icon = resource_dir() / "icon.png"
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))
        self.resize(1440, 900)
        apply_theme(QApplication.instance(), self.ctx.app_settings.get("theme", "system"))

        self.actions_ = PhotoActions(self.ctx, self)
        self.actions_.open_viewer.connect(lambda pid: self.open_viewer(pid))
        self.actions_.changed.connect(self.on_data_changed)

        self._build_toolbar()
        self._build_central()
        self._build_status()
        self._build_menu()

        self.ctx.results_changed.connect(self.on_results)
        self.ctx.library_changed.connect(self.on_library)
        self.ctx.data_changed.connect(self.on_data_changed)

        self.rescan_timer = QTimer(self)
        self.rescan_timer.timeout.connect(lambda: self.start_analysis(scan=True, quiet=True))
        self.live_timer = QTimer(self)
        self.live_timer.timeout.connect(self._live_refresh)

        from .. import profiles
        self.simple = None
        if profiles.all_profiles(self.ctx.app_settings):
            from .v31_dialogs import ProfileChooser
            ch = ProfileChooser(self.ctx.app_settings, self)
            ch.exec()
            self.ctx.profile = ch.chosen or next((p for p in profiles.adults(self.ctx.app_settings)
                                                  if not p.get("pin")), None) or \
                profiles.all_profiles(self.ctx.app_settings)[-1]
            if ch.chosen is None and self.ctx.profile.get("pin"):
                # personne n'a été choisi et tous les adultes ont un code : on s'ouvre comme le dernier profil (enfant)
                self.ctx.profile = next((p for p in profiles.all_profiles(self.ctx.app_settings)
                                         if p.get("kind") == "enfant"), self.ctx.profile)
        self._fill_lib_combo()
        self._open_lib(self.lib_combo.currentText())
        self._apply_profile_ui()
        QTimer.singleShot(1200, lambda: self.start_analysis(scan=True, quiet=True))
        self.heartbeat = QTimer(self)
        self.heartbeat.timeout.connect(lambda: self.ctx.lib and self.ctx.lib.heartbeat())
        self.heartbeat.start(120_000)
        self.maint_timer = QTimer(self)
        self.maint_timer.timeout.connect(self.maintenance)
        self.maint_timer.start(6 * 3600_000)
        QTimer.singleShot(20_000, self.maintenance)
        if not self.ctx.is_child:
            QTimer.singleShot(15_000, lambda: check_updates(self, self.ctx))
        if self.ctx.profile and self.ctx.profile.get("simple"):
            QTimer.singleShot(0, self.enter_simple_mode)

    # ================================================================== construction
    def _build_toolbar(self):
        tb = QToolBar("Principal")
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        self.addToolBar(tb)
        self.lib_combo = QComboBox()
        self.lib_combo.setToolTip("Bibliothèque (Famille, Chantiers…)")
        self.lib_combo.setMinimumWidth(130)
        self.lib_combo.currentTextChanged.connect(self.switch_library)
        tb.addWidget(QLabel(" 📚 "))
        tb.addWidget(self.lib_combo)
        tb.addSeparator()
        self.act_add = tb.addAction("＋ Dossier", self.add_folder)
        self.act_add.setToolTip("Ajouter un dossier de photos à surveiller")
        self.act_recv = tb.addAction("📱 Recevoir", self.open_reception)
        self.act_recv.setToolTip("Recevoir des photos du téléphone par le Wi-Fi (sans WhatsApp)")
        self.analyze_btn = QToolButton()
        self.analyze_btn.setText("🔄 Analyser")
        self.analyze_btn.setToolTip("Rechercher les nouvelles photos et les analyser")
        self.analyze_btn.clicked.connect(lambda: self.start_analysis(scan=True))
        tb.addWidget(self.analyze_btn)
        tb.addSeparator()
        self.search = SearchField(self.search_by_image)
        self.search.returnPressed.connect(self.do_search)
        self.search.textChanged.connect(self._search_typed)
        self.search.setToolTip(EXAMPLES)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self.do_search)
        tb.addWidget(self.search)
        tb.addAction("🖼️ Par image…", self.pick_image_search).setToolTip("Retrouver les photos qui ressemblent à une photo")
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.act_export = tb.addAction("⤓ Exporter", self.export_selection)
        self.act_export.setToolTip("Exporter la sélection (Ctrl+E)")
        self.act_settings = tb.addAction("⚙️ Réglages", self.open_settings)
        self.profile_btn = QToolButton()
        self.profile_btn.clicked.connect(self.switch_user)
        self.profile_btn.setVisible(False)
        tb.addWidget(self.profile_btn)

    def _build_central(self):
        split = QSplitter()
        self.sidebar = Sidebar(self.ctx)
        self.sidebar.show_people_tab.connect(lambda: self.tabs.setCurrentWidget(self.people))
        self.sidebar.show_chantiers_tab.connect(lambda: self.tabs.setCurrentWidget(self.chantiers))
        split.addWidget(self.sidebar)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        # onglet Photos
        page = QWidget()
        pv = QVBoxLayout(page)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        self.filter_bar = FilterBar(self.ctx)
        pv.addWidget(self.filter_bar)
        self.stack = QStackedWidget()
        self.grid = PhotoGrid(self.ctx)
        self.grid.open_photo.connect(self.open_viewer)
        self.grid.context_menu.connect(self._grid_menu)
        self.grid.setAcceptDrops(True)
        self.grid.dragEnterEvent = self._grid_drag
        self.grid.dragMoveEvent = self._grid_drag
        self.grid.dropEvent = self._grid_drop
        self.filter_bar.thumb_size_changed.connect(self.grid.set_thumb_size)
        self.welcome = Welcome(self.add_folder)
        self.empty = QLabel("Aucune photo ne correspond.\n\n" + EXAMPLES)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setObjectName("understood")
        self.stack.addWidget(self.grid)
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.empty)
        pv.addWidget(self.stack, 1)
        self.tabs.addTab(page, "📷 Photos")
        self.people = PeopleView(self.ctx)
        self.people.show_photos.connect(lambda _pid: self.tabs.setCurrentIndex(0))
        self.people.open_photo_cb = lambda pid: self.open_viewer(pid, [pid])
        self.tabs.addTab(self.people, "👤 Personnes")
        self.map = MapView(self.ctx)
        self.map.open_photo.connect(self.open_viewer)
        self.map.zone_selected.connect(lambda: self.tabs.setCurrentIndex(0))
        self.tabs.addTab(self.map, "🗺️ Carte")
        self.triage = TriageView(self.ctx)
        self.triage.open_photo.connect(self.open_viewer)
        self.tabs.addTab(self.triage, "🧹 Doublons et tri")
        self.chantiers = ChantiersView(self.ctx)
        self.chantiers.show_photos.connect(lambda: self.tabs.setCurrentIndex(0))
        self.chantiers.open_photo.connect(self.open_viewer)
        self.tabs.addTab(self.chantiers, "🏗️ Chantiers")
        self.chantiers.actions_ = self.actions_
        self.chantiers.show_on_map.connect(self._focus_map)
        self.inbox = InboxView(self.ctx)
        self.inbox.open_photo.connect(self.open_viewer)
        self.inbox.count_changed.connect(lambda n: self.tabs.setTabText(self.tabs.indexOf(self.inbox),
                                                                         f"📥 À trier ({n})" if n else "📥 À trier"))
        self.tabs.addTab(self.inbox, "📥 À trier")
        self.memories = MemoriesView(self.ctx)
        self.memories.show_photos.connect(lambda: self.tabs.setCurrentIndex(0))
        self.memories.slideshow.connect(self._slideshow)
        self.memories.photobook.connect(lambda ids, t: PhotobookDialog(self.ctx, ids, t, self).exec())
        self.tabs.addTab(self.memories, "✨ Souvenirs")
        self.sidebar.show_inbox_tab.connect(lambda: self.tabs.setCurrentWidget(self.inbox))
        self.actions_.place_on_map.connect(self._place_on_map)
        self.actions_.new_reserve.connect(self._new_reserve)
        self.tabs.currentChanged.connect(self._tab_changed)
        split.addWidget(self.tabs)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 1180])
        self.setCentralWidget(split)

        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: (self.search.setFocus(), self.search.selectAll()))
        QShortcut(QKeySequence("Ctrl+E"), self, activated=self.export_selection)
        QShortcut(QKeySequence(Qt.Key_Delete), self.grid, activated=lambda: self._on_sel(self.actions_.reject))
        QShortcut(QKeySequence(Qt.Key_Backspace), self.grid, activated=lambda: self._on_sel(self.actions_.reject))
        QShortcut(QKeySequence("F"), self.grid, activated=lambda: self._on_sel(self.actions_.toggle_favorite))
        QShortcut(QKeySequence("T"), self.grid, activated=lambda: self._on_sel(self.actions_.edit_tags))
        QShortcut(QKeySequence("N"), self.grid, activated=lambda: self._on_sel(self.actions_.edit_note))
        QShortcut(QKeySequence("S"), self.grid, activated=lambda: self._on_sel(lambda ids: self.actions_.find_similar(ids[0])))
        QShortcut(QKeySequence("A"), self.grid, activated=lambda: self._on_sel(lambda ids: self.actions_.annotate(ids[0])))
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self._escape)

    def _build_status(self):
        sb = self.statusBar()
        self.status_label = QLabel("")
        sb.addWidget(self.status_label, 1)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(280)
        self.progress.setVisible(False)
        sb.addPermanentWidget(self.progress)
        self.cancel_btn = QPushButton("Pause")
        self.cancel_btn.setToolTip("Interrompre l'analyse (elle reprendra là où elle s'est arrêtée)")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel_analysis)
        sb.addPermanentWidget(self.cancel_btn)
        mention = QLabel(MENTION)
        mention.setObjectName("mention")
        mention.setStyleSheet("font-size:11px; font-weight:600; padding:0 8px;")
        sb.addPermanentWidget(mention)
        self.ctx.status.connect(self.status_label.setText)

    def _build_menu(self):
        mb = self.menuBar()
        m = mb.addMenu("&Fichier")
        m.addAction("Ajouter un dossier de photos…", self.add_folder)
        m.addAction("Rechercher les nouvelles photos et analyser", lambda: self.start_analysis(scan=True))
        m.addSeparator()
        m.addAction("Exporter la sélection…", self.export_selection)
        self.menu_v31 = []
        self.menu_v31.append(m.addAction("📱 Recevoir des photos du téléphone (Wi-Fi)…", self.open_reception))
        self.menu_v31.append(m.addAction("🛟 Importer des photos récupérées (RecupMaster, PhotoRec)…", self.import_recup))
        self.menu_v31.append(m.addAction("💻 Exporter pour la page Claude (consultation)…", self.claude_export))
        self.menu_v31.append(m.addAction("📊 Récapitulatif de tous les chantiers (Excel / CSV)…",
                                         lambda: __import__("photomaster.ui.chantiers_view", fromlist=["x"])
                                         .excel_recap(self, self.ctx)))
        self.act_switch = m.addAction("👤 Changer d'utilisateur…", self.switch_user)
        self.act_simple = m.addAction("🧸 Mode simple (grosses images)…", self.enter_simple_mode)
        m.addSeparator()
        m.addAction("Réglages…", self.open_settings).setMenuRole(QAction.PreferencesRole)
        m.addAction("Quitter", self.close).setMenuRole(QAction.QuitRole)
        m = mb.addMenu("&Sélection")
        m.addAction("Tout sélectionner", self.grid.selectAll, QKeySequence.SelectAll)
        m.addAction("Favori (F)", lambda: self._on_sel(self.actions_.toggle_favorite))
        m.addAction("Étiquettes… (T)", lambda: self._on_sel(self.actions_.edit_tags))
        m.addAction("Note / phase… (N)", lambda: self._on_sel(self.actions_.edit_note))
        m.addAction("Photos similaires (S)", lambda: self._on_sel(lambda ids: self.actions_.find_similar(ids[0])))
        m.addAction("Mettre à la corbeille (Suppr)", lambda: self._on_sel(self.actions_.reject))
        m = mb.addMenu("&Outils")
        self.tools_menu = m
        m.addAction("🩺 Vérifier mon installation…", self.diagnostic)
        m.addAction("⏱ Importer le pointage des heures…", self.import_pointage)
        m.addSeparator()
        m.addAction("Recalculer les étiquettes automatiques", lambda: self.start_analysis(only="retag"))
        m.addAction("Relancer le regroupement des visages", self.recluster_faces)
        m.addAction("Rattacher automatiquement les photos aux chantiers", self.chantiers.reassign)
        m.addAction("Rechercher les doublons et photos ratées", lambda: (self.tabs.setCurrentWidget(self.triage),
                                                                         self.triage.run()))
        m.addSeparator()
        m.addAction("Retrouver les originaux des photos reçues (WhatsApp…)", self.link_copies_now)
        m.addAction("Importer des mémos vocaux…", self.import_voice)
        m.addAction("Transcrire les notes vocales", self.transcribe_voice)
        m.addSeparator()
        m.addAction("Importer une trace GPS (GPX) pour positionner les photos…", self.import_gpx)
        m.addAction("Estimer la position des photos sans GPS (photos voisines)", self.geo_neighbors_all)
        m.addAction("Effacer toutes les positions estimées", self.clear_estimated)
        m.addSeparator()
        m.addAction("Lire le texte des photos (OCR) maintenant", self.run_ocr_all)
        m.addAction("Recalculer les notes de qualité", self.recompute_scores)
        m.addAction("Écrire les métadonnées XMP (toutes les photos affichées)…", self.write_xmp_all)
        m.addAction("Appliquer les règles automatiques", self.run_rules)
        m.addSeparator()
        m.addAction("Book de références…", lambda: BookDialog(self.ctx, self).exec())
        m.addAction("Livre photo des photos sélectionnées…", lambda: self._on_sel(self.actions_.photobook))
        m.addAction("Timelapse des photos sélectionnées…", lambda: self._on_sel(self.actions_.timelapse))
        m.addSeparator()
        m.addAction("Sauvegarder maintenant…", lambda: self._settings_tab("Sauvegarde"))
        m.addAction("Contrôler l'intégrité des photos…", lambda: self._settings_tab("Sauvegarde"))
        m.addAction("Galerie web des photos sélectionnées…", lambda: self._on_sel(self.actions_.gallery))
        m.addSeparator()
        m.addAction("Télécharger / vérifier le modèle d'IA", self.check_ai)
        from . import partage_qt
        partage_qt.ajouter_menu(self, APP_NAME, barre=mb)
        m = mb.addMenu("&Aide")
        m.addAction("Guide rapide", self.show_help)
        m.addAction("🩺 Vérifier mon installation…", self.diagnostic)
        self.act_updates = m.addAction("Vérifier les mises à jour…", lambda: check_updates(self, self.ctx, manual=True))
        self.act_uninstall = m.addAction(f"Désinstaller {APP_NAME}…", self.uninstall)
        m.addAction(f"À propos de {APP_NAME}", self.about).setMenuRole(QAction.AboutRole)

    # ================================================================== bibliothèque
    def switch_library(self, name):
        if not name or (self.ctx.lib and self.ctx.lib.name == name):
            return
        self.cancel_analysis(wait=True)
        if not self._open_lib(name):
            self.lib_combo.blockSignals(True)
            self.lib_combo.setCurrentText(self.ctx.lib.name if self.ctx.lib else "")
            self.lib_combo.blockSignals(False)
            return
        QTimer.singleShot(300, lambda: self.start_analysis(scan=True, quiet=True))

    def _open_lib(self, name) -> bool:
        from ..library import LibraryLocked
        try:
            self.ctx.open_library(name)
            return True
        except LibraryLocked as e:
            info = e.info
            when = ""
            try:
                from datetime import datetime as _dt
                when = _dt.fromtimestamp(float(info.get("time", 0))).strftime(" (dernière activité %H:%M)")
            except Exception:
                pass
            r = QMessageBox.question(self, "Bibliothèque partagée",
                                     f"« {name} » est ouverte en modification sur le poste {info.get('host')} "
                                     f"par {info.get('user')}{when}.\n\nL'ouvrir en lecture seule (consultation, "
                                     "recherche, export, rapports) ?", QMessageBox.Yes | QMessageBox.No)
            if r == QMessageBox.Yes:
                self.ctx.open_library(name, read_only=True)
                return True
            if self.ctx.lib is None:
                # aucune autre bibliothèque ouverte : on se rabat sur la première disponible
                for l in self.ctx.app_settings["libraries"]:
                    if l["name"] != name and not l.get("shared"):
                        self.ctx.open_library(l["name"])
                        self.lib_combo.blockSignals(True)
                        self.lib_combo.setCurrentText(l["name"])
                        self.lib_combo.blockSignals(False)
                        return True
                self.ctx.open_library(name, read_only=True)
                return True
            return False

    def on_library(self):
        ro = self.ctx.lib.read_only
        self.setWindowTitle(f"{APP_NAME} — {self.ctx.lib.name}" + ("  🔒 lecture seule" if ro else "")
                            + ("  (partagée)" if self.ctx.lib.shared and not ro else ""))
        self.analyze_btn.setEnabled(not ro)
        if ro:
            self.status_label.setText("Bibliothèque ouverte en lecture seule : consultation, recherche, exports et "
                                      "rapports possibles ; les modifications se font sur le poste qui l'a ouverte.")
        self.sidebar.refresh()
        self.people.refresh()
        self.chantiers.refresh()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        mins = int(self.ctx.app_settings.get("rescan_minutes", 15))
        if mins:
            self.rescan_timer.start(mins * 60_000)
        else:
            self.rescan_timer.stop()

    def add_folder(self):
        if self.ctx.is_child:
            return
        d = QFileDialog.getExistingDirectory(self, "Choisir un dossier de photos", str(Path.home()))
        if not d:
            return
        self.ctx.lib.add_folder(d)
        self.status_label.setText(f"Dossier ajouté : {d}")
        self.on_results()
        self.start_analysis(scan=True)

    # ================================================================== analyse
    def start_analysis(self, scan=True, quiet=False, only=None):
        if self.worker is not None and self.worker.isRunning():
            if not quiet:
                self.status_label.setText("Une analyse est déjà en cours…")
            return
        if self.ctx.lib.read_only:
            return
        if not self.ctx.lib.folders() and only is None:
            return
        self.worker = AnalysisWorker(self.ctx.lib, scan=scan, only=only)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_analysis_done)
        self.worker.failed.connect(self._on_analysis_failed)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.cancel_btn.setVisible(True)
        self.analyze_btn.setEnabled(False)
        self.worker.start()
        self.live_timer.start(8000)

    def cancel_analysis(self, wait=False):
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.status_label.setText("Interruption… l'analyse reprendra au prochain lancement.")
            if wait:
                self.worker.wait(15000)

    def _on_progress(self, stage, a, b):
        if b:
            self.progress.setRange(0, b)
            self.progress.setValue(a)
            self.progress.setFormat(f"{a}/{b}")
            self.status_label.setText(f"{stage}…  {a} / {b}")
        else:
            self.progress.setRange(0, 0)
            self.status_label.setText(f"{stage}…" + (f" {a}" if a else ""))

    def _finish_ui(self):
        self.live_timer.stop()
        self.progress.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.analyze_btn.setEnabled(True)

    def _on_analysis_done(self, res):
        self._finish_ui()
        from ..ai.clip_engine import ClipEngine
        from ..ai.faces import FaceEngine
        msgs = []
        sc = res.get("scan") or {}
        if sc.get("new"):
            msgs.append(f"{sc['new']} nouvelle(s) photo(s)")
        if sc.get("missing"):
            msgs.append(f"{sc['missing']} introuvable(s)")
        if res.get("base"):
            msgs.append(f"{res['base']} analysée(s)")
        eng = ClipEngine.get()
        if self.ctx.lib.settings.get("ai_content", True):
            if not eng.installed():
                msgs.append("IA de contenu non installée : la recherche se fait par mots-clés (voir Aide)")
            elif eng.error:
                msgs.append("modèle d'IA indisponible (connexion Internet requise au 1er lancement)")
        if self.ctx.lib.settings.get("ai_faces", True) and not FaceEngine.get().available():
            msgs.append("reconnaissance de visages indisponible")
        if res.get("cancelled"):
            msgs.append("analyse en pause")
        self.status_label.setText(" · ".join(msgs) if msgs else "Bibliothèque à jour ✔")
        self.ctx.thumbs.clear_failed()
        self.refresh_all()

    def _on_analysis_failed(self, err):
        self._finish_ui()
        self.status_label.setText("Erreur pendant l'analyse")
        QMessageBox.warning(self, "Analyse", "Une erreur est survenue pendant l'analyse :\n\n" + err[-1500:])

    def _live_refresh(self):
        """Pendant l'import, les nouvelles photos apparaissent au fur et à mesure."""
        if self.tabs.currentIndex() != 0:
            return
        before = len(self.ctx.result.ids)
        res = self.ctx.engine.run(self.ctx.filter, self.ctx.order)
        if len(res.ids) != before:
            sb = self.grid.verticalScrollBar().value()
            self.ctx.result = res
            self.ctx.thumbs.clear_failed()
            self.ctx.results_changed.emit()
            self.grid.verticalScrollBar().setValue(sb)
            self.sidebar.refresh()

    def recluster_faces(self):
        from ..ai.faces import cluster_faces
        s = self.ctx.lib.settings
        r = cluster_faces(self.ctx.lib.db, float(s.get("face_match", 0.42)), float(s.get("face_cluster", 0.48)))
        self.status_label.setText(f"Visages : {r['assigned']} rattaché(s), {r['new_persons']} nouveau(x) groupe(s)")
        self.refresh_all()

    def check_ai(self):
        from ..ai.clip_engine import ClipEngine
        eng = ClipEngine.get()
        if not eng.installed():
            QMessageBox.information(self, "IA", "Le module d'IA (sentence-transformers) n'est pas installé.\n\n"
                                               "Relancez le script d'installation avec l'option IA (voir le guide).")
            return
        eng.reset_error()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        ok = eng.load()
        QApplication.restoreOverrideCursor()
        if ok:
            QMessageBox.information(self, "IA", "Le modèle d'IA est prêt ✔. Lancement de l'analyse du contenu.")
            self.start_analysis(scan=False)
        else:
            QMessageBox.warning(self, "IA", "Impossible de charger le modèle :\n\n" + (eng.error or "")[:600] +
                                "\n\nAu premier lancement, une connexion Internet est nécessaire (≈ 1 Go).")

    # ================================================================== recherche
    def _search_typed(self, text):
        self._search_timer.start(700 if text else 50)

    def do_search(self):
        self._search_timer.stop()
        text = self.search.text().strip()
        if text == self.ctx.filter.text:
            return
        f = self.ctx.filter.copy()
        f.text = text
        f.similar_to = None
        f.similar_vec = None
        self.ctx.set_filter(f)
        self.tabs.setCurrentIndex(0)

    def search_by_image(self, path):
        from ..search import vector_for_external_image
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            # photo déjà dans la bibliothèque ?
            r = self.ctx.lib.db.q1("SELECT id FROM photos WHERE path=?", (str(Path(path)),))
            if r:
                f = FilterState(similar_to=r[0], similar_label=Path(path).name)
            else:
                f = FilterState(similar_vec=vector_for_external_image(path), similar_label=Path(path).name)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Recherche par image", f"Impossible de lire cette image :\n{e}")
            return
        QApplication.restoreOverrideCursor()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.ctx.set_filter(f)
        self.tabs.setCurrentIndex(0)

    def pick_image_search(self):
        exts = " ".join(f"*{e}" for e in sorted(ALL_EXTENSIONS))
        p, _ = QFileDialog.getOpenFileName(self, "Photo de référence", str(Path.home()), f"Images ({exts})")
        if p:
            self.search_by_image(p)

    def _grid_drag(self, e):
        if _image_path_from_mime(e.mimeData()):
            e.acceptProposedAction()

    def _grid_drop(self, e):
        p = _image_path_from_mime(e.mimeData())
        if p:
            self.search_by_image(p)

    def _escape(self):
        if not self.ctx.filter.is_empty():
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
            self.ctx.clear_filter()

    # ================================================================== résultats
    def on_results(self):
        r = self.ctx.result
        self.grid.set_ids(r.ids, r.scores if r.mode == "score" else None)
        if self.ctx.lib and not self.ctx.lib.folders():
            self.stack.setCurrentWidget(self.welcome)
        elif not r.ids:
            self.stack.setCurrentWidget(self.empty)
        else:
            self.stack.setCurrentWidget(self.grid)
        if self.search.text().strip() != self.ctx.filter.text:
            self.search.blockSignals(True)
            self.search.setText(self.ctx.filter.text)
            self.search.blockSignals(False)

    def on_data_changed(self):
        """Modification ponctuelle (favori, étiquette…) : on garde la position dans la grille."""
        sb = self.grid.verticalScrollBar().value()
        sel = set(self.grid.selected_ids())
        res = self.ctx.engine.run(self.ctx.filter, self.ctx.order)
        if res.ids != self.ctx.result.ids:
            self.ctx.result = res
            self.ctx.results_changed.emit()
            self.grid.verticalScrollBar().setValue(sb)
            model = self.grid.model_
            for pid in sel:
                row = model._row_of.get(pid)
                if row is not None:
                    self.grid.selectionModel().select(model.index(row), self.grid.selectionModel().Select)
        else:
            self.grid.model_.refresh_rows()
        self.sidebar.refresh()
        for v in list(self.viewers):
            if v.isVisible():
                v.fill_info()

    def refresh_all(self):
        self.ctx.search()
        self.sidebar.refresh()
        self.people.refresh()
        self.chantiers.refresh()
        self.inbox.refresh()
        if self.tabs.currentWidget() is self.memories:
            self.memories.refresh()

    def _tab_changed(self, i):
        w = self.tabs.widget(i)
        if w is self.people:
            self.people.refresh()
        elif w is self.chantiers:
            self.chantiers.refresh()
        elif w is self.inbox:
            self.inbox.refresh()
        elif w is self.memories:
            self.memories.refresh()

    # ================================================================== V2
    def _focus_map(self, lat, lon):
        self.tabs.setCurrentWidget(self.map)
        self.map.focus(lat, lon, 17, True)

    def _place_on_map(self, ids):
        self.tabs.setCurrentWidget(self.map)
        self.map.place_photos(ids)

    def _new_reserve(self, ids, cid):
        self.tabs.setCurrentWidget(self.chantiers)
        self.chantiers.select_chantier(cid)
        self.chantiers.tabs.setCurrentWidget(self.chantiers.reserves)
        self.chantiers.reserves.new(ids)

    def _slideshow(self, ids):
        if not ids:
            return
        self.open_viewer(ids[0], ids)
        v = self.viewers[-1]
        v.slide_btn.click()

    def import_gpx(self):
        from .gpx_dialog import GpxDialog
        if GpxDialog(self.ctx, self.grid.selected_ids(), self).exec():
            self.refresh_all()

    def geo_neighbors_all(self):
        from .. import geotag
        mins = float(self.ctx.lib.settings.get("geo_neighbor_minutes", 15))
        n = geotag.from_neighbors(self.ctx.lib, mins)
        QMessageBox.information(self, "Position", f"{n} photo(s) positionnée(s) d'après les photos prises à moins "
                                                  f"de {mins:.0f} min (réglable dans Réglages ▸ Analyse).")
        self.refresh_all()

    def clear_estimated(self):
        from .. import geotag
        if QMessageBox.question(self, "Positions estimées", "Effacer toutes les positions estimées (voisines, GPX, "
                                "placées à la main) ? Les positions GPS d'origine sont conservées.") == QMessageBox.Yes:
            n = geotag.clear_estimated(self.ctx.lib)
            self.status_label.setText(f"{n} position(s) estimée(s) effacée(s)")
            self.refresh_all()

    def run_ocr_all(self):
        from .. import ocr
        from .workers import FuncWorker
        if not ocr.OcrEngine.get().available():
            QMessageBox.information(self, "OCR", "Le module de lecture du texte (rapidocr_onnxruntime) n'est pas installé.")
            return
        lib = self.ctx.lib
        self._bg(FuncWorker(lambda progress, cancel: ocr.run(lib, progress, cancel), lib=lib), "Texte lu sur {} photo(s)")

    def recompute_scores(self):
        from ..ai import aesthetic
        n = aesthetic.compute_scores(self.ctx.lib, only_missing=False)
        self.status_label.setText(f"Note de qualité recalculée pour {n} photo(s)")
        self.refresh_all()

    def write_xmp_all(self):
        from .. import xmp
        from .workers import FuncWorker
        ids = self.grid.selected_ids() or list(self.ctx.result.ids)
        mode = self.ctx.lib.settings.get("xmp_mode", "off")
        if mode == "off":
            mode = "sidecar"
        txt = {"sidecar": "des fichiers annexes .xmp (les originaux ne sont pas touchés)",
               "embed": "les métadonnées DANS les fichiers JPEG (l'image n'est pas recompressée)"}[mode]
        if QMessageBox.question(self, "XMP", f"Écrire {txt} pour {len(ids)} photo(s) ?\n\n"
                                "Mode réglable dans Réglages ▸ Analyse.") != QMessageBox.Yes:
            return
        lib = self.ctx.lib
        self._bg(FuncWorker(lambda progress, cancel: xmp.write_many(lib, ids, mode, progress, cancel), lib=lib),
                 "Métadonnées écrites : {}")

    def run_rules(self):
        from .. import rules
        n = rules.run_all(self.ctx.lib)
        self.status_label.setText(f"Règles appliquées : {n} modification(s)")
        self.refresh_all()

    def _bg(self, worker, msg):
        if getattr(self, "_bg_worker", None) and self._bg_worker.isRunning():
            QMessageBox.information(self, "PhotoMaster", "Un traitement est déjà en cours.")
            return
        self._bg_worker = worker
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        worker.progress.connect(self._on_progress)

        def done(res):
            self.progress.setVisible(False)
            if isinstance(res, dict):
                res = f"{res.get('sidecar', 0)} annexe(s), {res.get('embed', 0)} JPEG" + \
                      (f", {len(res['errors'])} erreur(s)" if res.get("errors") else "")
            self.status_label.setText(msg.format(res))
            self.refresh_all()

        worker.finished_ok.connect(done)
        worker.failed.connect(lambda e: (self.progress.setVisible(False),
                                         QMessageBox.warning(self, "Erreur", e[-1200:])))
        worker.start()

    # ================================================================== sélection
    def _on_sel(self, fn):
        ids = self.grid.selected_ids()
        if ids:
            fn(ids)

    def _grid_menu(self, pos):
        ids = self.grid.selected_ids()
        if ids:
            self.actions_.build_menu(ids).exec(pos)

    def open_viewer(self, pid, ids=None):
        ids = ids or self.ctx.result.ids or [pid]
        if pid not in ids:
            ids = [pid]
        v = Viewer(self.ctx, ids, ids.index(pid))
        v.changed.connect(self.on_data_changed)
        v.setAttribute(Qt.WA_DeleteOnClose)
        v.destroyed.connect(lambda *_: self.viewers.remove(v) if v in self.viewers else None)
        self.viewers.append(v)
        v.show()

    def export_selection(self):
        if self.ctx.is_child:
            return
        ids = self.grid.selected_ids()
        if not ids:
            QMessageBox.information(self, "Exporter", "Sélectionnez d'abord des photos (Ctrl+A pour tout sélectionner).")
            return
        self.actions_.export(ids)

    # ================================================================== réglages / aide
    def _settings_tab(self, name):
        self._settings_start_tab = name
        self.open_settings()

    def open_settings(self):
        if self.ctx.is_child:
            return
        d = SettingsDialog(self.ctx, self)
        tab_name = getattr(self, "_settings_start_tab", None)
        self._settings_start_tab = None
        if tab_name:
            from PySide6.QtWidgets import QTabWidget as _TW
            tw = d.findChildren(_TW)[0]
            for i in range(tw.count()):
                if tw.tabText(i) == tab_name:
                    tw.setCurrentIndex(i)
        if d.exec():
            apply_theme(QApplication.instance(), self.ctx.app_settings.get("theme", "system"))
            libs = [l["name"] for l in self.ctx.app_settings["libraries"]]
            if libs != [self.lib_combo.itemText(i) for i in range(self.lib_combo.count())]:
                cur = self.lib_combo.currentText()
                self.lib_combo.blockSignals(True)
                self.lib_combo.clear()
                self.lib_combo.addItems(libs)
                self.lib_combo.setCurrentText(cur)
                self.lib_combo.blockSignals(False)
            mins = int(self.ctx.app_settings.get("rescan_minutes", 15))
            self.rescan_timer.start(mins * 60_000) if mins else self.rescan_timer.stop()
            if d.needs_retag and not d.needs_rescan:
                self.start_analysis(only="retag")
            elif d.needs_rescan:
                self.start_analysis(scan=True)
            self.refresh_all()

    def show_help(self):
        QMessageBox.information(self, "Guide rapide", HELP_TEXT)

    def about(self):
        QMessageBox.about(self, f"À propos de {APP_NAME}",
                          f"<h3>{APP_NAME} {APP_VERSION}</h3><p>Photothèque intelligente, 100 % locale.</p>"
                          "<p>IA : CLIP (OpenAI / sentence-transformers), YuNet et SFace (OpenCV).<br>"
                          "Lieux : GeoNames (CC-BY). Carte : © contributeurs OpenStreetMap, Leaflet.</p>"
                          f"<p><b>{MENTION}</b></p>")

    # ================================================================== V3.1
    def _fill_lib_combo(self):
        from .. import profiles
        libs = profiles.allowed_libraries(self.ctx.app_settings, self.ctx.profile)
        cur = self.ctx.app_settings.get("current_library")
        self.lib_combo.blockSignals(True)
        self.lib_combo.clear()
        self.lib_combo.addItems(libs)
        self.lib_combo.setCurrentText(cur if cur in libs else libs[0])
        self.lib_combo.blockSignals(False)

    def _apply_profile_ui(self):
        from .. import profiles
        p = self.ctx.profile
        child = self.ctx.is_child
        for a in (self.act_add, self.act_recv, self.act_settings):
            a.setVisible(not child)
        self.act_export.setVisible(not child)
        self.analyze_btn.setVisible(not child)
        self.tools_menu.menuAction().setVisible(not child)
        for a in self.menu_v31:
            a.setVisible(not child)
        self.act_uninstall.setVisible(not child)
        has = bool(profiles.all_profiles(self.ctx.app_settings))
        self.act_switch.setVisible(has)
        self.act_simple.setVisible(child)
        self.profile_btn.setVisible(has and p is not None)
        if p:
            self.profile_btn.setText(("🧒 " if child else "🧑 ") + p["name"])
            self.profile_btn.setToolTip("Changer d'utilisateur")
        if child:
            self.status_label.setText(f"Profil de {p['name']} : consultation des photos (rien ne peut être supprimé "
                                      "ni modifié).")

    def switch_user(self):
        from .. import profiles
        from .v31_dialogs import ProfileChooser, unlock_adult
        if not profiles.all_profiles(self.ctx.app_settings):
            return
        ch = ProfileChooser(self.ctx.app_settings, self)
        if not ch.exec() or ch.chosen is None:
            return
        new = ch.chosen
        if self.ctx.is_child and not profiles.is_child(new) and not new.get("pin") and \
                not unlock_adult(self, self.ctx.app_settings, f"Passer au profil de {new['name']} :"):
            return
        self.cancel_analysis(wait=True)
        self.ctx.profile = new
        self._fill_lib_combo()
        name = self.lib_combo.currentText()
        if self.ctx.lib is not None:
            self.ctx.lib.close()
            self.ctx.lib = None
        self._open_lib(name)
        self._apply_profile_ui()
        if new.get("simple"):
            self.enter_simple_mode()

    def enter_simple_mode(self):
        from .v31_dialogs import SimpleMode
        if self.simple is not None:
            self.simple.raise_()
            return
        self.simple = SimpleMode(self.ctx)
        self.simple.closed.connect(self._simple_closed)
        self.simple.showMaximized()
        self.hide()

    def _simple_closed(self):
        self.simple = None
        self.show()
        QTimer.singleShot(0, self.switch_user)

    def diagnostic(self):
        from .v31_dialogs import DiagnosticDialog
        DiagnosticDialog(self.ctx, self).exec()

    def open_reception(self):
        if self.ctx.lib.read_only:
            QMessageBox.information(self, "Réception", "Bibliothèque en lecture seule : ouvrez-la sur le poste qui la "
                                                       "modifie.")
            return
        from .v31_dialogs import ReceptionDialog
        d = ReceptionDialog(self.ctx, self, on_close=lambda n: n and QTimer.singleShot(
            200, lambda: self.start_analysis(scan=True)))
        d.exec()

    def import_recup(self):
        from .v31_dialogs import RecupDialog
        d = RecupDialog(self.ctx, self)
        d.exec()
        if d.result_stats and d.result_stats.get("copies"):
            self.start_analysis(scan=True)

    def import_pointage(self):
        from .v31_dialogs import import_pointage
        if import_pointage(self, self.ctx):
            self.refresh_all()

    def claude_export(self):
        from .v31_dialogs import ClaudeExportDialog
        ClaudeExportDialog(self.ctx, self, self.chantiers.current_id()).exec()

    def uninstall(self):
        from .v31_dialogs import UninstallDialog
        UninstallDialog(self.ctx, self).exec()

    def closeEvent(self, e):
        self.cancel_analysis(wait=True)
        for v in list(self.viewers):
            v.close()
        if self.ctx.lib:
            self.ctx.lib.close()
        super().closeEvent(e)

    # ================================================================== V3 : maintenance, mémos
    def maintenance(self):
        """Sauvegarde et contrôle d'intégrité automatiques, quand ils sont dus (en tâche de fond)."""
        from .. import backup as bk
        from .workers import FuncWorker
        app, lib = self.ctx.app_settings, self.ctx.lib
        if lib is None or lib.read_only or (self.worker is not None and self.worker.isRunning()):
            return
        if getattr(self, "_maint", None) and self._maint.isRunning():
            return
        do_backup = app.get("backup_dir") and bk.due(app, "backup_last", "backup_every_days") \
            and Path(app.get("backup_dir")).exists()
        do_integ = bk.due(app, "integrity_last", "integrity_every_days") and app.get("integrity_last")
        if not app.get("integrity_last"):
            app["integrity_last"] = __import__("time").time()     # premier contrôle dans 30 jours
        if not (do_backup or do_integ):
            return
        import time as _t

        def job(progress, cancel):
            out = {}
            if do_backup:
                out["backup"] = bk.run_backup(lib, app.get("backup_dir"), bool(app.get("backup_mirror")), progress, cancel)
                app["backup_last"] = _t.time()
            if do_integ:
                out["integ"] = bk.check_integrity(lib, progress, cancel)
                app["integrity_last"] = _t.time()
            return out

        self._maint = FuncWorker(job, lib=lib)
        self._maint.progress.connect(self._on_progress)

        def done(res):
            msgs = []
            if "backup" in res:
                msgs.append("Sauvegarde automatique faite ✔")
            if "integ" in res:
                bad = len(res["integ"]["corrompue"]) + len(res["integ"]["illisible"])
                msgs.append(f"Contrôle d'intégrité : {bad} fichier(s) abîmé(s)" if bad else "Contrôle d'intégrité : tout est intact ✔")
                if bad:
                    QMessageBox.warning(self, "Fichiers abîmés", f"{bad} photo(s) semblent abîmées ou illisibles.\n"
                                        "Voir « ⚠️ Fichiers abîmés » dans la barre de gauche, et récupérez-les depuis "
                                        "une sauvegarde.")
            self.status_label.setText(" · ".join(msgs))
            self.sidebar.refresh()
        self._maint.finished_ok.connect(done)
        self._maint.start()

    def import_voice(self):
        from .. import voice
        files, _ = QFileDialog.getOpenFileNames(self, "Mémos vocaux", str(Path.home()),
                                                "Audio (" + " ".join(f"*{e}" for e in sorted(voice.AUDIO_EXT)) + ")")
        if not files:
            return
        r = voice.import_files(self.ctx.lib, files, float(self.ctx.lib.settings.get("voice_minutes", 10)))
        QMessageBox.information(self, "Mémos vocaux", f"{r['imported']} mémo(s) importé(s) : {r['linked_photo']} "
                                f"rattaché(s) à une photo, {r['linked_chantier']} à un chantier.\n"
                                "La transcription démarre en tâche de fond.")
        self.transcribe_voice()

    def transcribe_voice(self):
        from .. import voice
        from .workers import FuncWorker
        if not voice.Transcriber.get().available():
            QMessageBox.information(self, "Transcription", "Le module de reconnaissance vocale (faster-whisper) n'est pas "
                                    "installé : relancez l'installation avec l'option IA.")
            return
        lib = self.ctx.lib
        self._bg(FuncWorker(lambda progress, cancel: voice.transcribe_pending(lib, progress, cancel), lib=lib),
                 "{} note(s) vocale(s) transcrite(s)")

    def link_copies_now(self):
        from .. import duplicates
        r = duplicates.link_copies(self.ctx.lib)
        self.status_label.setText(f"{r['checked']} photo(s) reçue(s) vérifiée(s), {r['linked']} original(aux) retrouvé(s)")
        self.refresh_all()


HELP_TEXT = """PhotoMaster en bref

• Ajoutez vos dossiers (« ＋ Dossier ») : photos ET vidéos sont analysées en tâche de fond.
  « Pause » interrompt, l'analyse reprend plus tard.

• Recherche en phrase : « terrasses bois 2025 », « chantier avec gabions », « Mont Ventoux »,
  « Noémie et les enfants été 2024 », « vidéos de drone », « bon de livraison PVC 110 »
  (le texte lu sur les photos est cherché aussi). La ligne « Compris : … » montre l'interprétation.
  « ☆ Enregistrer ▾ » : garder la recherche comme album intelligent, ou en faire une règle automatique.

• Recherche par image : glissez une photo dans la barre de recherche ou sur la grille.

• Clic droit sur des photos : annoter (flèches, cotes, texte), comparer 2 photos avant / après,
  créer une réserve, donner un « repère » (même point de vue pour suivre l'évolution),
  placer sur la carte, galerie web à envoyer, écrire les métadonnées XMP…

• Chantiers : fiche, photos, frise avant / pendant / après, plans (image ou PDF) avec photos et
  réserves épinglées, réserves avec photo du constat et de la levée. Rapports PDF : visite,
  PV de réception, dossier de fin de chantier, et « Plus ▾ ▸ Book de références ».
  Logo et coordonnées : Réglages ▸ Rapports et entreprise.

• À trier : les photos arrivées après le premier import (téléphone, WhatsApp…) avec le chantier
  proposé. Souvenirs : « ce jour-là » et événements, avec diaporama.

• Doublons et tri : doublons, quasi-doublons, rafales (meilleure photo proposée), floues…
  Rien n'est supprimé : tout passe par la Corbeille de PhotoMaster.

• Outils : trace GPX pour positionner les photos sans GPS, lecture du texte (OCR), XMP, règles.

• Nouveau en V3 — Provenance : chaque photo est marquée appareil photo, téléphone, WhatsApp,
  capture d'écran… Les copies reçues (WhatsApp, e-mail) sont reliées à leur original, dont elles
  reprennent la date, le GPS et le chantier : Doublons et tri ▸ Copies WhatsApp / reçues.

• Chantiers ▸ Journal (météo automatique, effectif, intempéries) · Photos obligatoires (étapes à
  photographier) · Plus ▾ : compte rendu, journal PDF, timelapse, envoi vers un autre logiciel.
  Notes vocales dans la visionneuse (transcrites hors ligne). Annoter ▸ Étalon puis Mesure.

• Retoucher (copie, jamais dans les rapports), vue 360°, livre photo, floutage visages / plaques.
  Réglages ▸ Sauvegarde : sauvegarde programmée et contrôle des fichiers abîmés.
  Bibliothèque sur NAS : Réglages ▸ Dossiers ▸ Ouvrir une bibliothèque partagée.

• Nouveau en 3.1 — 📱 Recevoir : les photos du téléphone par le Wi-Fi, avec leur date d'origine.
  Outils ▸ Vérifier mon installation. Chantiers ▸ Plus ▾ : pointage des heures, Excel, export pour la
  page Claude. Clic droit ▸ 🌿 Espèce végétale, 🔒 Rendre privée. Réglages ▸ Profils (enfants, mode simple),
  Ordinateur et IA (IA légère, Gemini), Mises à jour. Aide ▸ Désinstaller.

• Raccourcis grille : Entrée ouvrir · F favori · T étiquettes · N note · A annoter · S similaires ·
  Suppr corbeille · Ctrl+molette taille · Échap effacer les filtres.
  Visionneuse : ← → · Espace diaporama · A annoter · V visages · 0 / 1 zoom · Entrée plein écran.
"""
