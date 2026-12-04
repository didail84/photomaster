"""Visionneuse plein écran : zoom, informations EXIF, visages, diaporama."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem,
    QGraphicsView, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSplitter, QToolButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget, QPlainTextEdit, QStackedWidget, QSlider,
)
try:
    from PySide6.QtCore import QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    VIDEO_OK = True
except Exception:  # pragma: no cover
    VIDEO_OK = False

from .. import annotations, imaging
from ..media import fmt_duration
from ..chantiers import PHASES
from .actions import PhotoActions, reveal_in_folder
from .thumbs import pil_to_qimage

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def human_size(n):
    for u in ("o", "Ko", "Mo", "Go"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "o" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} To"


class _Loader(QObject):
    loaded = Signal(int, QImage)


class _LoadJob(QRunnable):
    def __init__(self, pid, path, bridge):
        super().__init__()
        self.pid, self.path, self.bridge = pid, path, bridge

    def run(self):
        try:
            img = imaging.open_image(self.path, max_side=4096)
            q = pil_to_qimage(img)
        except Exception:
            q = QImage()
        self.bridge.loaded.emit(self.pid, q)


class ImageView(QGraphicsView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QBrush(QColor("#111214")))
        self.setFrameShape(QFrame.NoFrame)
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().addItem(self.item)
        self.overlays = []
        self.fit = True

    def set_pixmap(self, pm: QPixmap):
        self.item.setPixmap(pm)
        self.scene().setSceneRect(QRectF(pm.rect()))
        self.fit_view()

    def fit_view(self):
        self.fit = True
        if not self.item.pixmap().isNull():
            self.fitInView(self.item, Qt.KeepAspectRatio)

    def actual_size(self):
        self.fit = False
        self.resetTransform()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fit:
            self.fit_view()

    def wheelEvent(self, e):
        f = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
        self.fit = False
        self.scale(f, f)

    def mouseDoubleClickEvent(self, e):
        if self.fit:
            self.actual_size()
        else:
            self.fit_view()

    def clear_overlays(self):
        for o in self.overlays:
            self.scene().removeItem(o)
        self.overlays = []

    def add_face(self, x, y, w, h, label):
        pm = self.item.pixmap()
        W, H = pm.width(), pm.height()
        r = QGraphicsRectItem(x * W, y * H, w * W, h * H)
        pen = QPen(QColor("#4fd18b"))
        pen.setWidthF(max(2.0, W / 600))
        r.setPen(pen)
        self.scene().addItem(r)
        t = QGraphicsSimpleTextItem(label)
        f = QFont()
        f.setPointSizeF(max(10.0, W / 90))
        f.setBold(True)
        t.setFont(f)
        t.setBrush(QColor("#4fd18b"))
        t.setPos(x * W, y * H + h * H + 4)
        self.scene().addItem(t)
        self.overlays += [r, t]


class Viewer(QWidget):
    changed = Signal()

    def __init__(self, ctx, ids: list[int], index: int, parent=None):
        super().__init__(parent, Qt.Window)
        self.ctx = ctx
        self.ids = list(ids)
        self.i = max(0, min(index, len(self.ids) - 1))
        self.setWindowTitle("PhotoMaster — visionneuse")
        self.resize(1300, 850)
        self.actions_ = PhotoActions(ctx, self)
        self.actions_.changed.connect(self._after_change)
        self.actions_.open_viewer.connect(lambda pid: None)
        self.show_faces = False
        self._loader = _Loader()
        self._loader.loaded.connect(self._on_loaded)
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(2)
        self.slide = QTimer(self)
        self.slide.timeout.connect(self.next)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        split = QSplitter()
        self.view = ImageView()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.view)
        self.player = None
        if VIDEO_OK:
            vw = QWidget()
            vl = QVBoxLayout(vw)
            vl.setContentsMargins(0, 0, 0, 0)
            self.video = QVideoWidget()
            vl.addWidget(self.video, 1)
            ctl = QHBoxLayout()
            self.play_btn = QPushButton("⏸")
            self.play_btn.setFixedWidth(44)
            self.play_btn.clicked.connect(self.toggle_play)
            self.pos = QSlider(Qt.Horizontal)
            self.pos.sliderMoved.connect(lambda v: self.player.setPosition(v))
            self.time_lab = QLabel()
            ctl.addWidget(self.play_btn)
            ctl.addWidget(self.pos, 1)
            ctl.addWidget(self.time_lab)
            vl.addLayout(ctl)
            self.player = None           # créé à la première vidéo (évite d'ouvrir le son pour une simple photo)
            self.stack.addWidget(vw)
        split.addWidget(self.stack)
        self.show_annot = True
        self.panel = QScrollArea()
        self.panel.setWidgetResizable(True)
        self.panel.setMinimumWidth(320)
        self.info = QWidget()
        self.info_lay = QVBoxLayout(self.info)
        self.info_lay.setAlignment(Qt.AlignTop)
        self.panel.setWidget(self.info)
        split.addWidget(self.panel)
        split.setStretchFactor(0, 1)
        split.setSizes([1000, 340])
        root.addWidget(split, 1)

        bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 6)

        def btn(text, tip, fn, checkable=False):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setCheckable(checkable)
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b

        btn("◀", "Photo précédente (←)", self.prev)
        btn("▶", "Photo suivante (→)", self.next)
        self.counter = QLabel()
        bar.addWidget(self.counter)
        bar.addSpacing(12)
        self.fav_btn = btn("☆", "Favori (F)", self.toggle_fav)
        btn("Ajuster", "Ajuster à la fenêtre (0)", self.view.fit_view)
        btn("100 %", "Taille réelle (1)", self.view.actual_size)
        self.slide_btn = btn("▶ Diaporama", "Diaporama (Espace)", self.toggle_slideshow, True)
        self.faces_btn = btn("👤 Visages", "Afficher les visages reconnus (V)", self.toggle_faces, True)
        btn("🔍 Similaires", "Photos similaires", self.similar)
        btn("✏️ Annoter", "Flèches, cotes, texte sur la photo (A)", self.annotate)
        self.annot_btn = btn("Annotations", "Afficher / masquer les annotations", self.toggle_annot, True)
        self.annot_btn.setChecked(True)
        btn("⇆ Comparer", "Comparer avec la photo précédente (avant / après)", self.compare)
        btn("🎨 Retoucher", "Recadrer, redresser, régler, gommer (copie)", self.retouch)
        self.edit_btn = btn("Retouchée", "Afficher la version retouchée", self.toggle_edit, True)
        self.pano_btn = btn("🌐 360°", "Vue 360° (photo panoramique)", self.pano)
        self.show_edit = False
        btn("🏷️ Étiquettes", "Modifier les étiquettes", lambda: self.actions_.edit_tags([self.pid]))
        btn("✎ Note", "Note / phase", lambda: self.actions_.edit_note([self.pid]))
        btn("📂", "Afficher dans le dossier", lambda: reveal_in_folder(self.ctx.lib.real_path(self.ctx.lib.db.photo(self.pid)["path"])))
        btn("🗑️", "Mettre à la corbeille de PhotoMaster (Suppr)", self.trash)
        bar.addStretch()
        btn("ℹ️", "Afficher / masquer les informations (I)", lambda: self.panel.setVisible(not self.panel.isVisible()))
        btn("⛶", "Plein écran (Entrée)", self.toggle_fullscreen)
        root.addLayout(bar)

        for key, fn in ((Qt.Key_Left, self.prev), (Qt.Key_Right, self.next), (Qt.Key_Space, self.toggle_slideshow_key),
                        (Qt.Key_F, self.toggle_fav), (Qt.Key_V, lambda: self.faces_btn.click()),
                        (Qt.Key_I, lambda: self.panel.setVisible(not self.panel.isVisible())),
                        (Qt.Key_Return, self.toggle_fullscreen), (Qt.Key_Delete, self.trash),
                        (Qt.Key_0, self.view.fit_view), (Qt.Key_1, self.view.actual_size), (Qt.Key_A, self.annotate),
                        (Qt.Key_Escape, self.escape)):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.load()

    @property
    def pid(self):
        return self.ids[self.i]

    # ------------------------------------------------------------------ navigation
    def load(self):
        if not self.ids:
            self.close()
            return
        pid = self.pid
        self.counter.setText(f"{self.i + 1} / {len(self.ids)}")
        # aperçu immédiat avec la miniature, puis l'image complète
        tp = self.ctx.lib.thumb_path(pid)
        pm = QPixmap(str(tp))
        self.view.clear_overlays()
        if not pm.isNull():
            self.view.set_pixmap(pm)
        p = self.ctx.lib.db.photo(pid)
        if self.player is not None:
            self.player.stop()
        if p is not None and p["media_type"] == "video" and VIDEO_OK and self._ensure_player():
            self.stack.setCurrentIndex(1)
            self.player.setSource(QUrl.fromLocalFile(self.ctx.lib.real_path(p["path"])))
            self.player.play()
            self.play_btn.setText("⏸")
        else:
            self.stack.setCurrentIndex(0)
            if p is not None:
                src = annotations.best_path(self.ctx.lib, pid, prefer_annotated=self.show_annot)
                from .. import edits
                if self.show_edit and edits.has(self.ctx.lib, pid):
                    src = str(edits.edited_path(self.ctx.lib, pid))
                self.edit_btn.setVisible(edits.has(self.ctx.lib, pid))
                self.pano_btn.setVisible(bool(p["is_pano"]))
                self._pool.start(_LoadJob(pid, src, self._loader))
        self.fill_info()

    def _on_loaded(self, pid, img: QImage):
        if pid != self.pid or img.isNull():
            return
        self.view.set_pixmap(QPixmap.fromImage(img))
        self.draw_faces()

    # ------------------------------------------------------------------ vidéo / annotations
    def toggle_play(self):
        if not self.player:
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            self.play_btn.setText("▶")
        else:
            self.player.play()
            self.play_btn.setText("⏸")

    def _video_pos(self, ms):
        if not self.pos.isSliderDown():
            self.pos.setValue(ms)
        self.time_lab.setText(f"{fmt_duration(ms / 1000) or '0:00'} / {fmt_duration(self.player.duration() / 1000)}")

    def annotate(self):
        p = self.ctx.lib.db.photo(self.pid)
        if p and p["media_type"] == "video":
            return
        self.actions_.annotate(self.pid)
        self.load()

    def retouch(self):
        p = self.ctx.lib.db.photo(self.pid)
        if p and p["media_type"] == "photo":
            self.actions_.edit(self.pid)
            self.show_edit = True
            self.edit_btn.setChecked(True)
            self.load()

    def toggle_edit(self):
        self.show_edit = self.edit_btn.isChecked()
        self.load()

    def pano(self):
        self.actions_.pano(self.pid)

    def toggle_annot(self):
        self.show_annot = self.annot_btn.isChecked()
        self.load()

    def compare(self):
        other = self.ids[self.i - 1] if self.i > 0 else (self.ids[1] if len(self.ids) > 1 else None)
        if other is None:
            return
        from .compare import CompareDialog
        CompareDialog(self.ctx, other, self.pid, self.ids, self).show()

    def _goto(self, pid):
        if pid not in self.ids:
            self.ids.insert(self.i + 1, pid)
        self.i = self.ids.index(pid)
        self.load()

    def closeEvent(self, e):
        if self.player is not None:
            self.player.stop()
        super().closeEvent(e)

    def next(self):
        if self.i < len(self.ids) - 1:
            self.i += 1
        elif self.slide.isActive():
            self.i = 0
        self.load()

    def prev(self):
        if self.i > 0:
            self.i -= 1
            self.load()

    def escape(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.close()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def toggle_slideshow_key(self):
        self.slide_btn.click()

    def toggle_slideshow(self):
        if self.slide.isActive():
            self.slide.stop()
            self.slide_btn.setText("▶ Diaporama")
        else:
            self.slide.start(int(self.ctx.app_settings.get("slideshow_seconds", 4)) * 1000)
            self.slide_btn.setText("⏸ Pause")
            self.slide_btn.setChecked(True)

    def toggle_faces(self):
        self.show_faces = self.faces_btn.isChecked()
        self.draw_faces()

    def draw_faces(self):
        self.view.clear_overlays()
        if not self.show_faces:
            return
        for f in self.ctx.lib.db.q("""SELECT f.*, p.name FROM faces f LEFT JOIN persons p ON p.id=f.person_id
                                      WHERE f.photo_id=? AND f.ignored=0""", (self.pid,)):
            label = f["name"] or (f"Personne n°{f['person_id']}" if f["person_id"] else "?")
            self.view.add_face(f["x"], f["y"], f["w"], f["h"], label)

    def toggle_fav(self):
        self.actions_.toggle_favorite([self.pid])

    def similar(self):
        self.actions_.find_similar(self.pid)
        self.close()

    def trash(self):
        pid = self.pid
        if self.ctx.filter.view == "rejected":
            self.actions_.restore([pid])
        else:
            self.actions_.reject([pid])
        self.ids.pop(self.i)
        if self.i >= len(self.ids):
            self.i = len(self.ids) - 1
        if not self.ids:
            self.close()
            return
        self.load()

    def _after_change(self):
        self.fill_info()
        self.changed.emit()

    # ------------------------------------------------------------------ panneau d'informations
    def _clear_info(self):
        while self.info_lay.count():
            it = self.info_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def _title(self, text):
        l = QLabel(text)
        l.setObjectName("h2")
        self.info_lay.addWidget(l)

    def _line(self, text, wrap=True, sel=True):
        l = QLabel(text)
        l.setWordWrap(wrap)
        if sel:
            l.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info_lay.addWidget(l)
        return l

    def _ensure_player(self) -> bool:
        if self.player is None:
            try:
                from .v31_dialogs import audio_output_safe
                self.player = QMediaPlayer(self)
                if audio_output_safe():
                    self.audio = QAudioOutput(self)
                    self.player.setAudioOutput(self.audio)
                else:
                    self.ctx.status.emit("Son indisponible sur cet ordinateur : les vidéos sont lues sans le son.")
                self.player.setVideoOutput(self.video)
                self.player.durationChanged.connect(lambda d: self.pos.setRange(0, d))
                self.player.positionChanged.connect(self._video_pos)
            except Exception:
                self.player = None
        return self.player is not None

    def fill_info(self):
        self._fill_info()
        if not self.ctx.can_modify:      # profil enfant / lecture seule : consultation seulement
            from PySide6.QtWidgets import QAbstractButton, QComboBox as _CB, QPlainTextEdit as _PT
            for w in self.info.findChildren(_CB) + self.info.findChildren(_PT) + self.info.findChildren(QAbstractButton):
                w.setEnabled(False)

    def _fill_info(self):
        self._clear_info()
        db = self.ctx.lib.db
        p = db.photo(self.pid)
        if p is None:
            return
        self.fav_btn.setText("★" if p["favorite"] else "☆")
        self._title(p["filename"])
        if p["taken_at"]:
            d = datetime.fromisoformat(p["taken_at"])
            src = {"exif": "", "nom": " (d'après le nom du fichier)", "fichier": " (date du fichier)"}.get(p["date_source"], "")
            self._line(f"📅 {JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}, {d:%H:%M}{src}")
        lieu = ", ".join(x for x in (p["place_poi"], p["place_city"], p["place_dept"], p["place_country"]) if x)
        if p["media_type"] == "video":
            self._line(f"🎬 Vidéo · {fmt_duration(p['duration'])}")
        if p["is_drone"]:
            extra_d = []
            if p["rel_alt"] is not None:
                extra_d.append(f"hauteur {p['rel_alt']:.0f} m")
            if p["gimbal_pitch"] is not None:
                extra_d.append(f"nacelle {p['gimbal_pitch']:.0f}°")
            self._line("🚁 Photo de drone" + (" · " + ", ".join(extra_d) if extra_d else ""))
        if p["source"]:
            from ..sources import label
            self._line(f"Provenance : {label(p['source'])}")
        if p["copy_of"]:
            o = db.photo(p["copy_of"])
            if o:
                lab = self._line(f"♊ Copie reçue — l'original est <a href='orig'>{o['filename']}</a>"
                                 + (" (date et position reprises de l'original)" if p["date_source"] == "original"
                                    or p["geo_source"] == "original" else ""))
                lab.setTextInteractionFlags(Qt.TextBrowserInteraction)
                lab.linkActivated.connect(lambda _l, oid=o["id"]: self._goto(oid))
        if p["integrity"] and not str(p["integrity"]).startswith("ok"):
            self._line(f"⚠️ Fichier {p['integrity'].split('|')[0]} (contrôle du {p['integrity'].split('|')[-1]}) : "
                       "récupérez-le depuis une sauvegarde.")
        if p["recovered_from"]:
            self._line(f"🛟 Photo récupérée (fichier d'origine : {p['recovered_from']})")
        if p["private"]:
            self._line("🔒 Photo privée : masquée aux profils enfants")
        if p["repere"]:
            self._line(f"📍 Point de vue : {p['repere']}")
        if lieu:
            self._line(f"📍 {lieu}")
        if p["lat"] is not None:
            alt = f" — {p['alt']:.0f} m" if p["alt"] is not None else ""
            self._line(f"<a href='https://www.openstreetmap.org/?mlat={p['lat']}&mlon={p['lon']}#map=16/{p['lat']}/{p['lon']}'>"
                       f"{p['lat']:.5f}, {p['lon']:.5f}</a>{alt}").setOpenExternalLinks(True)
        # étoiles
        row = QHBoxLayout()
        for k in range(1, 6):
            b = QToolButton()
            b.setText("★" if k <= (p["rating"] or 0) else "☆")
            b.setStyleSheet("color:#f5b301; font-size:16px; border:none;")
            b.clicked.connect(lambda _=False, k=k: self.actions_.set_rating([self.pid], 0 if p["rating"] == k else k))
            row.addWidget(b)
        row.addStretch()
        w = QWidget()
        w.setLayout(row)
        self.info_lay.addWidget(w)
        # personnes
        persons = db.q("""SELECT DISTINCT pe.id, pe.name FROM faces f JOIN persons pe ON pe.id=f.person_id
                          WHERE f.photo_id=? AND f.ignored=0""", (self.pid,))
        if persons:
            self._title("Personnes")
            self._line(", ".join(r["name"] or f"Personne n°{r['id']}" for r in persons))
        # étiquettes
        tags = db.photo_tags(self.pid)
        self._title("Étiquettes")
        if tags:
            self._line(" · ".join((t["name"] if t["source"] == "manual" else f"<i>{t['name']}</i>") for t in tags))
        else:
            self._line("<i>aucune</i>")
        extra = []
        if p["environment"]:
            extra.append(p["environment"])
        if p["colors"]:
            extra.append("couleurs : " + p["colors"].replace(",", ", "))
        if extra:
            self._line(" · ".join(extra)).setObjectName("understood")
        # espèces végétales
        from .. import species as _sp
        sps = _sp.of_photo(self.ctx.lib, self.pid)
        if sps or self.ctx.lib.kind == "chantier":
            self._title("Espèces végétales")
            if sps:
                self._line(" · ".join((f"<span style='color:#c0392b'>⚠ {_sp.label(r)} (invasive)</span>"
                                       if r["invasive"] else _sp.label(r)) for r in sps)).setTextFormat(Qt.RichText)
            if self.ctx.can_modify:
                b = QPushButton("🌿 Indiquer une espèce…")
                b.clicked.connect(lambda: self.actions_.choose_species([self.pid]) or self.fill_info())
                self.info_lay.addWidget(b)
        if p["description"]:
            self._title("Description")
            self._line(p["description"])
        # chantier
        self._title("Chantier")
        combo = QComboBox()
        combo.addItem("— aucun —", None)
        for r in db.q("SELECT id, name FROM chantiers ORDER BY name COLLATE NOCASE"):
            combo.addItem(r["name"], r["id"])
        combo.setCurrentIndex(max(0, combo.findData(p["chantier_id"])))
        combo.currentIndexChanged.connect(lambda _i: self.actions_.set_chantier([self.pid], combo.currentData()))
        self.info_lay.addWidget(combo)
        phase = QComboBox()
        phase.addItems([x or "Phase : —" for x in PHASES])
        phase.setCurrentIndex(PHASES.index(p["phase"]) if p["phase"] in PHASES else 0)
        phase.currentIndexChanged.connect(lambda i: self.actions_.set_phase([self.pid], PHASES[i] or None))
        self.info_lay.addWidget(phase)
        note = QPlainTextEdit(p["note"] or "")
        note.setPlaceholderText("Note / remarque…")
        note.setMaximumHeight(90)
        note.textChanged.connect(lambda: db.update_photo(self.pid, note=note.toPlainText().strip() or None))
        self.info_lay.addWidget(note)
        # technique
        self._title("Notes vocales")
        from .v3_dialogs import VoicePanel
        vp = VoicePanel(self.ctx, self.pid)
        vp.changed.connect(self.fill_info)
        self.info_lay.addWidget(vp)
        self._title("Prise de vue")
        if p["geo_source"] in ("voisine", "gpx", "manuel"):
            self._line({"voisine": "Position estimée d'après les photos voisines",
                        "gpx": "Position issue d'une trace GPX", "manuel": "Position placée à la main"}[p["geo_source"]]
                       ).setObjectName("understood")
        rs = db.q("""SELECT r.num, r.title, r.status, rp.kind FROM reserve_photos rp JOIN reserves r ON r.id=rp.reserve_id
                     WHERE rp.photo_id=?""", (self.pid,))
        if rs:
            self._title("Réserves")
            for r in rs:
                self._line(f"R{r['num']} — {r['title']} ({'levée' if r['status'] == 'levée' else 'ouverte'}, "
                           f"{'constat' if r['kind'] == 'constat' else 'après reprise'})")
        if p["ocr_text"]:
            self._title("Texte lu sur la photo")
            self._line(p["ocr_text"].replace("\n", " · "))
        cam = " ".join(x for x in (p["camera_make"], p["camera_model"]) if x)
        if cam:
            self._line(f"📷 {cam}")
        tech = " · ".join(x for x in (
            f"ƒ/{p['fnumber']:g}" if p["fnumber"] else None, p["exposure"],
            f"ISO {p['iso']}" if p["iso"] else None, f"{p['focal']:g} mm" if p["focal"] else None) if x)
        if tech:
            self._line(tech)
        if p["lens"]:
            self._line(p["lens"])
        self._line(f"{p['width']} × {p['height']} px · {human_size(p['size'] or 0)} · {p['ext'][1:].upper()}")
        q = []
        if p["blur"] is not None:
            q.append(f"netteté {p['blur']:.0f}")
        if p["brightness"] is not None:
            q.append(f"luminosité {p['brightness']:.0f}")
        if q:
            self._line(" · ".join(q)).setObjectName("understood")
        self._line(f"<small>{p['path']}</small>")
        if p["error"]:
            self._line(f"⚠️ {p['error']}")
        # EXIF complet
        tree = QTreeWidget()
        tree.setHeaderLabels(["Balise EXIF", "Valeur"])
        tree.setMinimumHeight(160)
        for k, v in imaging.exif_display(self.ctx.lib.real_path(p["path"])):
            tree.addTopLevelItem(QTreeWidgetItem([k, v]))
        tree.resizeColumnToContents(0)
        self._title("EXIF")
        self.info_lay.addWidget(tree)
        self.draw_faces()
