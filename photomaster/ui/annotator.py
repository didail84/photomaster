"""Éditeur d'annotations : flèches, cotes, formes, texte, numéros, dessin à main levée."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QDialog, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QHBoxLayout,
                               QInputDialog, QLabel, QMessageBox, QPushButton, QSlider, QToolButton, QVBoxLayout)

from .. import annotations, imaging
from .thumbs import pil_to_qimage

TOOLS = [("arrow", "➜ Flèche"), ("cote", "↔ Cote"), ("line", "╱ Trait"), ("rect", "▭ Rectangle"),
         ("ellipse", "◯ Cercle"), ("text", "T Texte"), ("number", "① Numéro"), ("free", "✎ Main levée"),
         ("ref", "📏 Étalon"), ("measure", "📐 Mesure"), ("blur", "▦ Flouter"), ("erase", "⌫ Gomme")]


class Canvas(QGraphicsView):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor("#111214"))
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().addItem(self.item)
        self.temp = None
        self.start = None
        self.free_pts = []
        self.setMouseTracking(True)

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
        return (max(0.0, min(1.0, p.x() / pm.width())), max(0.0, min(1.0, p.y() / pm.height()))), p

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        rel, p = self._rel(e)
        tool = self.editor.tool
        if tool == "erase":
            self.editor.erase_at(rel)
            return
        if tool in ("text", "number"):
            self.editor.add_point_shape(tool, rel)
            return
        self.start = (rel, p)
        self.free_pts = [rel]
        pen = QPen(QColor(self.editor.color))
        pen.setWidthF(max(2.0, self.editor.width * max(self.item.pixmap().width(), self.item.pixmap().height())))
        path = QPainterPath(p)
        self.temp = self.scene().addPath(path, pen)

    def mouseMoveEvent(self, e):
        if self.start is None or self.temp is None:
            return
        rel, p = self._rel(e)
        s = self.start[1]
        path = QPainterPath()
        tool = self.editor.tool
        if tool in ("rect", "blur"):
            path.addRect(QRectF(s, p).normalized())
        elif tool == "ellipse":
            path.addEllipse(QRectF(s, p).normalized())
        elif tool == "free":
            self.free_pts.append(rel)
            pm = self.item.pixmap()
            path.moveTo(QPointF(self.free_pts[0][0] * pm.width(), self.free_pts[0][1] * pm.height()))
            for x, y in self.free_pts[1:]:
                path.lineTo(QPointF(x * pm.width(), y * pm.height()))
        else:
            path.moveTo(s)
            path.lineTo(p)
        self.temp.setPath(path)

    def mouseReleaseEvent(self, e):
        if self.start is None:
            return
        rel, _ = self._rel(e)
        a = self.start[0]
        if self.temp is not None:
            self.scene().removeItem(self.temp)
            self.temp = None
        tool = self.editor.tool
        self.start = None
        if tool == "free":
            pts = self.free_pts + [rel]
            if len(pts) >= 2:
                self.editor.add_shape({"type": "free", "pts": [list(p) for p in pts[::2] + [pts[-1]]]})
            return
        if math.dist(a, rel) < 0.005:
            return
        shape = {"type": tool, "pts": [list(a), list(rel)]}
        if tool == "cote":
            txt, ok = QInputDialog.getText(self.editor, "Cote", "Valeur (ex. 3,20 m) :")
            if not ok:
                return
            shape["text"] = txt
        elif tool == "ref":
            v, ok = QInputDialog.getDouble(self.editor, "Longueur de référence",
                                           "Longueur réelle de ce que vous venez de tracer (en mètres)\n"
                                           "ex. une mire de 2 m, une planche de 4 m, un regard de 0,60 m :",
                                           1.0, 0.01, 1000, 2)
            if not ok:
                return
            self.editor.shapes = [x for x in self.editor.shapes if x.get("type") != "ref"]
            shape["length"] = v
        elif tool == "measure" and not any(x.get("type") == "ref" for x in self.editor.shapes):
            QMessageBox.information(self.editor, "Mesure", "Tracez d'abord une longueur de référence avec l'outil "
                                                           "« 📏 Étalon » (un objet dont vous connaissez la taille).")
            return
        self.editor.add_shape(shape)


class AnnotationEditor(QDialog):
    def __init__(self, lib, pid: int, parent=None):
        super().__init__(parent)
        self.lib, self.pid = lib, pid
        p = lib.db.photo(pid)
        self.setWindowTitle(f"Annoter — {p['filename']}")
        self.resize(1300, 880)
        self.shapes = annotations.load(lib, pid)
        self.history: list[list] = []
        self.tool = "arrow"
        self.color = annotations.COLORS[0]
        self.width = 0.005
        self.size = 0.03
        self.changed = False
        src = annotations.best_path(lib, pid, prefer_annotated=False)
        self.base = imaging.open_image(src, max_side=1800)

        v = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.group = QButtonGroup(self)
        for key, label in TOOLS:
            b = QToolButton()
            b.setText(label)
            b.setCheckable(True)
            b.setChecked(key == self.tool)
            b.clicked.connect(lambda _=False, k=key: setattr(self, "tool", k))
            self.group.addButton(b)
            bar.addWidget(b)
        bar.addSpacing(10)
        self.color_btns = []
        for c in annotations.COLORS:
            b = QToolButton()
            b.setFixedSize(24, 24)
            b.setCheckable(True)
            b.setStyleSheet(f"QToolButton{{background:{c};border:2px solid #888;border-radius:12px}}"
                            f"QToolButton:checked{{border:3px solid #2e7d5b}}")
            b.setChecked(c == self.color)
            b.clicked.connect(lambda _=False, col=c: self._set_color(col))
            self.color_btns.append(b)
            bar.addWidget(b)
        bar.addSpacing(10)
        bar.addWidget(QLabel("Épaisseur"))
        self.w_slider = QSlider(Qt.Horizontal)
        self.w_slider.setRange(2, 20)
        self.w_slider.setValue(5)
        self.w_slider.setFixedWidth(90)
        self.w_slider.valueChanged.connect(lambda v: setattr(self, "width", v / 1000))
        bar.addWidget(self.w_slider)
        bar.addWidget(QLabel("Texte"))
        self.s_slider = QSlider(Qt.Horizontal)
        self.s_slider.setRange(15, 80)
        self.s_slider.setValue(30)
        self.s_slider.setFixedWidth(90)
        self.s_slider.valueChanged.connect(lambda v: setattr(self, "size", v / 1000))
        bar.addWidget(self.s_slider)
        bar.addStretch()
        v.addLayout(bar)
        self.canvas = Canvas(self)
        v.addWidget(self.canvas, 1)
        bottom = QHBoxLayout()
        hint = QLabel("Cliquez-glissez pour dessiner · Texte / Numéro : un clic · Gomme : cliquez sur une forme · "
                      "Mesure : tracez d'abord un étalon (objet de taille connue), dans le même plan que la mesure "
                      "(résultat approximatif) · Ctrl+Z : annuler. L'original n'est jamais modifié.")
        hint.setWordWrap(True)
        hint.setObjectName("understood")
        bottom.addWidget(hint, 1)
        for txt, fn in (("Annuler", self.undo), ("Tout effacer", self.clear)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            bottom.addWidget(b)
        save = QPushButton("Enregistrer")
        save.setObjectName("primary")
        save.clicked.connect(self.save)
        cancel = QPushButton("Fermer")
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        bottom.addWidget(save)
        v.addLayout(bottom)
        QShortcut(QKeySequence.Undo, self, activated=self.undo)
        self.refresh()

    def _set_color(self, c):
        self.color = c
        for b in self.color_btns:
            b.setChecked(False)
        self.sender().setChecked(True)

    def refresh(self):
        img = annotations.render(self.base, self.shapes) if self.shapes else self.base
        self.canvas.set_pixmap(QPixmap.fromImage(pil_to_qimage(img)))

    def _push(self):
        self.history.append([dict(s) for s in self.shapes])
        self.changed = True

    def add_shape(self, shape):
        shape.setdefault("color", self.color)
        shape.setdefault("width", self.width)
        shape.setdefault("size", self.size)
        self._push()
        self.shapes.append(shape)
        self.refresh()

    def add_point_shape(self, tool, rel):
        if tool == "text":
            txt, ok = QInputDialog.getText(self, "Texte", "Texte à afficher :")
            if not ok or not txt.strip():
                return
        else:
            n = sum(1 for s in self.shapes if s["type"] == "number") + 1
            txt, ok = QInputDialog.getText(self, "Numéro", "Numéro ou lettre :", text=str(n))
            if not ok or not txt.strip():
                return
        self.add_shape({"type": tool, "pts": [list(rel)], "text": txt.strip()})

    def erase_at(self, rel):
        best, bd = None, 0.04
        for i, s in enumerate(self.shapes):
            pts = s["pts"]
            cand = list(pts)
            if len(pts) >= 2 and s["type"] in ("rect", "ellipse"):
                (x0, y0), (x1, y1) = pts[0], pts[-1]
                cand += [((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1), (x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)]
            if len(pts) >= 2 and s["type"] in ("line", "arrow", "cote"):
                cand += [((pts[0][0] * k + pts[-1][0] * (10 - k)) / 10, (pts[0][1] * k + pts[-1][1] * (10 - k)) / 10)
                         for k in range(11)]
            for p in cand:
                d = math.dist(p, rel)
                if d < bd:
                    best, bd = i, d
        if best is not None:
            self._push()
            self.shapes.pop(best)
            self.refresh()

    def undo(self):
        if self.history:
            self.shapes = self.history.pop()
            self.refresh()

    def clear(self):
        if self.shapes:
            self._push()
            self.shapes = []
            self.refresh()

    def save(self):
        try:
            annotations.save(self.lib, self.pid, self.shapes)
        except Exception as e:
            QMessageBox.warning(self, "Annotation", f"Enregistrement impossible : {e}")
            return
        self.changed = True
        self.accept()

    def reject(self):
        if self.history and self.changed:
            r = QMessageBox.question(self, "Annotation", "Enregistrer les modifications ?",
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if r == QMessageBox.Save:
                return self.save()
            if r == QMessageBox.Cancel:
                return
            self.changed = False
        super().reject()
