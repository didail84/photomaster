"""Onglet Souvenirs : « ce jour-là » et événements détectés automatiquement."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

from .. import memories
from ..search import FilterState


class Card(QFrame):
    def __init__(self, ctx, cover, title, subtitle, on_open, on_play, on_book=None):
        super().__init__()
        self.setObjectName("card")
        self.setFixedWidth(280)
        v = QVBoxLayout(self)
        img = QLabel()
        img.setFixedSize(260, 180)
        img.setAlignment(Qt.AlignCenter)
        pm = QPixmap(str(ctx.lib.thumb_path(cover)))
        if not pm.isNull():
            img.setPixmap(pm.scaled(260, 180, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation).copy(0, 0, 260, 180))
        img.setCursor(Qt.PointingHandCursor)
        img.mousePressEvent = lambda e: on_open()
        v.addWidget(img)
        t = QLabel(f"<b>{title}</b>")
        t.setWordWrap(True)
        v.addWidget(t)
        s = QLabel(subtitle)
        s.setObjectName("understood")
        v.addWidget(s)
        row = QHBoxLayout()
        b1 = QPushButton("Voir")
        b1.clicked.connect(on_open)
        b2 = QPushButton("▶ Diaporama")
        b2.clicked.connect(on_play)
        row.addWidget(b1)
        row.addWidget(b2)
        if on_book:
            b3 = QPushButton("📖 Livre")
            b3.setToolTip("Livre photo prêt à imprimer")
            b3.clicked.connect(on_book)
            row.addWidget(b3)
        v.addLayout(row)


class MemoriesView(QWidget):
    show_photos = Signal()
    slideshow = Signal(list)
    photobook = Signal(list, str)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.inner = QWidget()
        self.lay = QVBoxLayout(self.inner)
        self.lay.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        v.addWidget(self.scroll)

    def refresh(self):
        while self.lay.count():
            it = self.lay.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif it.layout():
                self._clear(it.layout())
        if not self.ctx.lib:
            return
        today = datetime.now()
        lib = self.ctx.lib
        h = QLabel(f"Ce jour-là — autour du {today.day} {['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'][today.month - 1]}")
        h.setObjectName("h2")
        self.lay.addWidget(h)
        otd = memories.on_this_day(lib, today)
        grid = QGridLayout()
        if not otd:
            self.lay.addWidget(QLabel("Pas encore de photos prises à cette période les années précédentes."))
        for k, (years, ids) in enumerate(otd[:8]):
            cover = self._best(ids)
            title = f"Il y a {years} an{'s' if years > 1 else ''}"
            card = Card(self.ctx, cover, title, f"{len(ids)} photo(s) — {today.year - years}",
                        lambda ids=ids: self._open(ids), lambda ids=ids: self.slideshow.emit(ids),
                        lambda ids=ids, t=title: self.photobook.emit(ids, t))
            grid.addWidget(card, k // 4, k % 4)
        w = QWidget()
        w.setLayout(grid)
        self.lay.addWidget(w)
        h = QLabel("Événements")
        h.setObjectName("h2")
        self.lay.addWidget(h)
        grid = QGridLayout()
        evs = memories.events(lib, min_photos=10, limit=40)
        if not evs:
            self.lay.addWidget(QLabel("Les journées et séjours avec au moins 10 photos apparaîtront ici."))
        for k, e in enumerate(evs):
            d0 = datetime.fromtimestamp(e["start"])
            card = Card(self.ctx, e["cover"], e["title"], f"{e['count']} photo(s)",
                        lambda e=e: self._open_range(e), lambda e=e: self.slideshow.emit(self._range_ids(e)),
                        lambda e=e: self.photobook.emit(self._range_ids(e), e["title"].split(" — ")[0]))
            grid.addWidget(card, k // 4, k % 4)
        w = QWidget()
        w.setLayout(grid)
        self.lay.addWidget(w)
        self.lay.addStretch(1)

    @staticmethod
    def _clear(layout):
        while layout.count():
            it = layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def _best(self, ids):
        r = self.ctx.lib.db.q1(f"SELECT id FROM photos WHERE id IN ({','.join('?' * len(ids))}) "
                               "ORDER BY favorite DESC, COALESCE(quality_score,0) DESC LIMIT 1", ids)
        return r[0] if r else ids[0]

    def _open(self, ids):
        # filtre sur les dates exactes : on passe par une plage couvrant ces photos
        r = self.ctx.lib.db.q1(f"SELECT MIN(taken_ts), MAX(taken_ts) FROM photos WHERE id IN ({','.join('?' * len(ids))})", ids)
        self.ctx.set_filter(FilterState(date_from=r[0], date_to=r[1]))
        self.show_photos.emit()

    def _range_ids(self, e):
        return [r[0] for r in self.ctx.lib.db.q("""SELECT id FROM photos WHERE taken_ts BETWEEN ? AND ? AND missing=0
                                                    AND is_rejected=0 ORDER BY taken_ts""", (e["start"], e["end"]))]

    def _open_range(self, e):
        self.ctx.set_filter(FilterState(date_from=e["start"], date_to=e["end"]))
        self.show_photos.emit()
