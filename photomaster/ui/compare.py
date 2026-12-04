"""Comparateur avant / après : côte à côte ou rideau à glisser."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QVBoxLayout, QWidget, QMessageBox)

from .. import annotations, imaging
from ..annotations import font
from .thumbs import pil_to_qimage


def _label(db, pid):
    p = db.photo(pid)
    if p is None:
        return "?"
    d = datetime.fromisoformat(p["taken_at"]).strftime("%d/%m/%Y") if p["taken_at"] else ""
    return " · ".join(x for x in (p["phase"], d, p["filename"]) if x)


class WipeView(QWidget):
    def __init__(self):
        super().__init__()
        self.a = self.b = None
        self.split = 0.5
        self.side_by_side = False
        self.labels = ("", "")
        self.setMinimumSize(600, 400)
        self.setMouseTracking(True)
        self._drag = False

    def set_images(self, a: QPixmap, b: QPixmap, labels):
        self.a, self.b, self.labels = a, b, labels
        self.update()

    def _fit(self, pm, rect):
        s = pm.size().scaled(rect.size(), Qt.KeepAspectRatio)
        r = QRect(0, 0, s.width(), s.height())
        r.moveCenter(rect.center())
        return r

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#111214"))
        if not self.a or not self.b:
            return
        f = QFont()
        f.setPointSize(11)
        f.setBold(True)
        p.setFont(f)
        if self.side_by_side:
            w = self.width() // 2
            for i, (pm, lab) in enumerate(((self.a, self.labels[0]), (self.b, self.labels[1]))):
                r = self._fit(pm, QRect(i * w + 4, 4, w - 8, self.height() - 8))
                p.drawPixmap(r, pm)
                self._tag(p, r.left() + 8, r.top() + 8, lab)
            return
        r = self._fit(self.a, self.rect().adjusted(4, 4, -4, -4))
        p.drawPixmap(r, self.b.scaled(r.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        x = r.left() + int(r.width() * self.split)
        p.setClipRect(QRect(r.left(), r.top(), x - r.left(), r.height()))
        p.drawPixmap(r, self.a)
        p.setClipping(False)
        p.setPen(QPen(QColor("white"), 3))
        p.drawLine(x, r.top(), x, r.bottom())
        p.setBrush(QColor("white"))
        p.drawEllipse(x - 14, r.center().y() - 14, 28, 28)
        p.setPen(QColor("#333"))
        p.drawText(QRect(x - 14, r.center().y() - 14, 28, 28), Qt.AlignCenter, "⇆")
        self._tag(p, r.left() + 8, r.top() + 8, self.labels[0])
        fm = p.fontMetrics()
        self._tag(p, r.right() - fm.horizontalAdvance(self.labels[1]) - 24, r.top() + 8, self.labels[1])

    @staticmethod
    def _tag(p, x, y, text):
        fm = p.fontMetrics()
        w = fm.horizontalAdvance(text) + 16
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 160))
        p.drawRoundedRect(x, y, w, 26, 8, 8)
        p.setPen(QColor("white"))
        p.drawText(QRect(x, y, w, 26), Qt.AlignCenter, text)

    def mousePressEvent(self, e):
        self._drag = True
        self._move(e)

    def mouseMoveEvent(self, e):
        if self._drag:
            self._move(e)

    def mouseReleaseEvent(self, e):
        self._drag = False

    def _move(self, e):
        if self.side_by_side or not self.a:
            return
        r = self._fit(self.a, self.rect().adjusted(4, 4, -4, -4))
        self.split = max(0.0, min(1.0, (e.position().x() - r.left()) / max(1, r.width())))
        self.update()


class CompareDialog(QDialog):
    def __init__(self, ctx, a: int, b: int, candidates: list[int] | None = None, parent=None):
        super().__init__(parent, Qt.Window)
        self.ctx = ctx
        self.setWindowTitle("Comparer avant / après")
        self.resize(1300, 850)
        db = ctx.lib.db
        cands = list(dict.fromkeys((candidates or []) + [a, b]))
        cands.sort(key=lambda i: db.scalar("SELECT taken_ts FROM photos WHERE id=?", (i,), 0) or 0)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.ca, self.cb = QComboBox(), QComboBox()
        for c in (self.ca, self.cb):
            for pid in cands:
                c.addItem(_label(db, pid), pid)
            c.setMinimumWidth(320)
            c.currentIndexChanged.connect(self.load)
        self.ca.setCurrentIndex(cands.index(a))
        self.cb.setCurrentIndex(cands.index(b))
        top.addWidget(QLabel("Avant :"))
        top.addWidget(self.ca)
        top.addWidget(QLabel("Après :"))
        top.addWidget(self.cb)
        sw = QPushButton("⇄ Inverser")
        sw.clicked.connect(self.swap)
        top.addWidget(sw)
        top.addStretch()
        self.mode = QComboBox()
        self.mode.addItems(["Rideau à glisser", "Côte à côte"])
        self.mode.currentIndexChanged.connect(self._mode)
        top.addWidget(self.mode)
        v.addLayout(top)
        self.view = WipeView()
        v.addWidget(self.view, 1)
        bottom = QHBoxLayout()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setValue(500)
        self.slider.valueChanged.connect(lambda x: (setattr(self.view, "split", x / 1000), self.view.update()))
        bottom.addWidget(self.slider, 1)
        ex = QPushButton("Enregistrer l'image comparée…")
        ex.clicked.connect(self.export)
        bottom.addWidget(ex)
        v.addLayout(bottom)
        self.load()

    def _pm(self, pid):
        img = imaging.open_image(annotations.best_path(self.ctx.lib, pid), max_side=1800)
        return QPixmap.fromImage(pil_to_qimage(img))

    def load(self):
        a, b = self.ca.currentData(), self.cb.currentData()
        if a is None or b is None or not hasattr(self, "view"):
            return
        db = self.ctx.lib.db
        self.view.set_images(self._pm(a), self._pm(b), (_label(db, a), _label(db, b)))

    def swap(self):
        i, j = self.ca.currentIndex(), self.cb.currentIndex()
        self.ca.setCurrentIndex(j)
        self.cb.setCurrentIndex(i)

    def _mode(self, i):
        self.view.side_by_side = i == 1
        self.slider.setVisible(i == 0)
        self.view.update()

    def export(self):
        a, b = self.ca.currentData(), self.cb.currentData()
        dest, _ = QFileDialog.getSaveFileName(self, "Image comparée", str(Path.home() / "avant_apres.jpg"), "JPEG (*.jpg)")
        if not dest:
            return
        img = side_by_side_image(self.ctx.lib, a, b)
        img.save(dest, "JPEG", quality=90)
        QMessageBox.information(self, "Comparer", f"Image enregistrée :\n{dest}")


def side_by_side_image(lib, a: int, b: int, height: int = 1200) -> Image.Image:
    db = lib.db
    ims = []
    for pid in (a, b):
        im = imaging.open_image(annotations.best_path(lib, pid), max_side=2400)
        im = im.resize((int(im.size[0] * height / im.size[1]), height), Image.LANCZOS)
        ims.append(im)
    gap = 16
    band = 70
    out = Image.new("RGB", (ims[0].size[0] + ims[1].size[0] + gap, height + band), "white")
    out.paste(ims[0], (0, band))
    out.paste(ims[1], (ims[0].size[0] + gap, band))
    d = ImageDraw.Draw(out)
    f = font(34)
    for x, pid, word in ((0, a, "AVANT"), (ims[0].size[0] + gap, b, "APRÈS")):
        p = db.photo(pid)
        date = datetime.fromisoformat(p["taken_at"]).strftime("%d/%m/%Y") if p["taken_at"] else ""
        d.text((x + 10, band / 2), f"{word}  {date}", font=f, fill=(31, 78, 61), anchor="lm")
    return out
