"""Retouches : rotation, redressement, recadrage, réglages, gomme. Toujours sur une copie « retouchée »."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFormLayout, QGraphicsPixmapItem, QGraphicsScene,
                               QGraphicsView, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSlider, QToolButton,
                               QVBoxLayout, QWidget)

from .. import edits, imaging
from .thumbs import pil_to_qimage


class EditCanvas(QGraphicsView):
    def __init__(self, dlg):
        super().__init__()
        self.dlg = dlg
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor("#111214"))
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().addItem(self.item)
        self.rect_item = None
        self.start = None

    def set_pixmap(self, pm):
        self.item.setPixmap(pm)
        self.scene().setSceneRect(QRectF(pm.rect()))
        self.fitInView(self.item, Qt.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fitInView(self.item, Qt.KeepAspectRatio)

    def _rel(self, e):
        p = self.mapToScene(e.position().toPoint())
        pm = self.item.pixmap()
        return max(0, min(1, p.x() / pm.width())), max(0, min(1, p.y() / pm.height())), p

    def mousePressEvent(self, e):
        if self.dlg.tool not in ("crop", "erase"):
            return
        x, y, p = self._rel(e)
        self.start = (x, y, p)
        pen = QPen(QColor("#ffd600" if self.dlg.tool == "crop" else "#ff1744"), 3, Qt.DashLine)
        pen.setCosmetic(True)
        self.rect_item = self.scene().addRect(QRectF(p, p), pen)

    def mouseMoveEvent(self, e):
        if self.start and self.rect_item:
            _, _, p = self._rel(e)
            self.rect_item.setRect(QRectF(self.start[2], p).normalized())

    def mouseReleaseEvent(self, e):
        if not self.start:
            return
        x, y, _ = self._rel(e)
        x0, y0, _ = self.start
        self.start = None
        if self.rect_item:
            self.scene().removeItem(self.rect_item)
            self.rect_item = None
        if abs(x - x0) < 0.01 or abs(y - y0) < 0.01:
            return
        self.dlg.region(x0, y0, x, y)


class EditDialog(QDialog):
    def __init__(self, lib, pid: int, parent=None):
        super().__init__(parent)
        self.lib, self.pid = lib, pid
        p = lib.db.photo(pid)
        self.setWindowTitle(f"Retoucher — {p['filename']} (copie retouchée, l'original n'est pas modifié)")
        self.resize(1300, 860)
        self.base = imaging.open_image(lib.real_path(p["path"]), max_side=1400)
        self.ops = edits.load_ops(lib, pid)
        self.tool = None
        self.saved = False
        root = QHBoxLayout(self)
        self.canvas = EditCanvas(self)
        root.addWidget(self.canvas, 1)
        side = QWidget()
        side.setFixedWidth(320)
        f = QFormLayout(side)
        row = QHBoxLayout()
        for txt, d in (("⟲ 90°", -90), ("⟳ 90°", 90)):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, d=d: self._set("rotate", (self.ops["rotate"] + d) % 360))
            row.addWidget(b)
        f.addRow("Rotation :", row)
        self.straight = self._slider(-150, 150, int(self.ops["straighten"] * 10))
        self.straight.valueChanged.connect(lambda v: self._set("straighten", v / 10))
        auto_h = QPushButton("Auto")
        auto_h.clicked.connect(self.auto_horizon)
        row = QHBoxLayout()
        row.addWidget(self.straight)
        row.addWidget(auto_h)
        f.addRow("Redresser :", row)
        self.sliders = {}
        for key, lab in (("brightness", "Luminosité"), ("contrast", "Contraste"), ("saturation", "Couleurs"),
                         ("sharpness", "Netteté")):
            s = self._slider(30, 200, int(self.ops[key] * 100))
            s.valueChanged.connect(lambda v, k=key: self._set(k, v / 100))
            self.sliders[key] = s
            f.addRow(lab + " :", s)
        self.auto = QCheckBox("Correction automatique (contraste)")
        self.auto.setChecked(bool(self.ops["auto"]))
        self.auto.toggled.connect(lambda v: self._set("auto", v))
        f.addRow(self.auto)
        grp = QButtonGroup(self)
        grp.setExclusive(False)
        self.crop_btn = QToolButton()
        self.crop_btn.setText("✂ Recadrer (tracer)")
        self.crop_btn.setCheckable(True)
        self.erase_btn = QToolButton()
        self.erase_btn.setText("🩹 Gomme (tracer)")
        self.erase_btn.setCheckable(True)
        self.crop_btn.toggled.connect(lambda v: self._tool("crop" if v else None))
        self.erase_btn.toggled.connect(lambda v: self._tool("erase" if v else None))
        row = QHBoxLayout()
        row.addWidget(self.crop_btn)
        row.addWidget(self.erase_btn)
        f.addRow(row)
        row = QHBoxLayout()
        b = QPushButton("Annuler le recadrage")
        b.clicked.connect(lambda: self._set("crop", None))
        row.addWidget(b)
        b = QPushButton("Annuler la gomme")
        b.clicked.connect(lambda: self._set("erase", []))
        row.addWidget(b)
        f.addRow(row)
        note = QLabel("La gomme reconstruit le fond à partir des bords : idéale pour un petit élément (câble, "
                      "panneau, déchet). La version retouchée n'est jamais utilisée dans les rapports de chantier ; "
                      "elle sert au book de références, aux galeries et aux exports.")
        note.setWordWrap(True)
        note.setObjectName("understood")
        f.addRow(note)
        row = QHBoxLayout()
        reset = QPushButton("Tout réinitialiser")
        reset.clicked.connect(self.reset)
        save = QPushButton("Enregistrer")
        save.setObjectName("primary")
        save.clicked.connect(self.save)
        row.addWidget(reset)
        row.addWidget(save)
        f.addRow(row)
        root.addWidget(side)
        self.preview()

    def _slider(self, a, b, v):
        s = QSlider(Qt.Horizontal)
        s.setRange(a, b)
        s.setValue(v)
        return s

    def _tool(self, t):
        self.tool = t
        if t == "crop":
            self.erase_btn.setChecked(False)
        elif t == "erase":
            self.crop_btn.setChecked(False)
        self.canvas.setCursor(Qt.CrossCursor if t else Qt.ArrowCursor)
        if t == "crop" and self.ops.get("crop"):
            self._set("crop", None)

    def _set(self, k, v):
        self.ops[k] = v
        self.preview()

    def region(self, x0, y0, x1, y1):
        # coordonnées relatives à l'image affichée (déjà retouchée) : on les ramène à l'image avant recadrage
        c = self.ops.get("crop")
        if c and self.tool == "erase":
            cx0, cy0, cx1, cy1 = min(c[0], c[2]), min(c[1], c[3]), max(c[0], c[2]), max(c[1], c[3])
            x0, x1 = cx0 + x0 * (cx1 - cx0), cx0 + x1 * (cx1 - cx0)
            y0, y1 = cy0 + y0 * (cy1 - cy0), cy0 + y1 * (cy1 - cy0)
        if self.tool == "crop":
            self.crop_btn.setChecked(False)
            self._set("crop", [x0, y0, x1, y1])
        elif self.tool == "erase":
            self._set("erase", list(self.ops.get("erase") or []) + [[x0, y0, x1, y1]])

    def preview(self):
        img = edits.apply(self.base, self.ops)
        self.canvas.set_pixmap(QPixmap.fromImage(pil_to_qimage(img)))

    def auto_horizon(self):
        a = edits.estimate_horizon(self.base)
        self.straight.setValue(int(a * 10))
        if not a:
            QMessageBox.information(self, "Redresser", "Aucune inclinaison nette détectée.")

    def reset(self):
        self.ops = dict(edits.DEFAULT)
        self.straight.setValue(0)
        for k, s in self.sliders.items():
            s.setValue(100)
        self.auto.setChecked(False)
        self.preview()

    def save(self):
        try:
            edits.save(self.lib, self.pid, self.ops)
        except Exception as e:
            QMessageBox.warning(self, "Retouche", f"Enregistrement impossible : {e}")
            return
        self.saved = True
        self.accept()
