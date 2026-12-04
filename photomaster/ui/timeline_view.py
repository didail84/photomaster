"""Frise d'un chantier : photos rangées par phase puis par date, et séries « même point de vue »."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .compare import CompareDialog

PHASES = ["Avant", "Pendant", "Après", "Réserve", "Remarque", None]


class Strip(QListWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(150, 112))
        self.setGridSize(QSize(162, 150))
        self.setFixedHeight(172)
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(False)
        self.setMovement(QListWidget.Static)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)


class TimelineWidget(QWidget):
    open_photo = Signal(int, list)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.cid = None
        self.all_ids = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        b1 = QPushButton("⇆ Comparer avant / après")
        b1.setObjectName("primary")
        b1.clicked.connect(self.compare_auto)
        b2 = QPushButton("Comparer les 2 photos sélectionnées")
        b2.clicked.connect(self.compare_sel)
        bar.addWidget(b1)
        bar.addWidget(b2)
        tip = QLabel("Astuce : donnez un « repère » aux photos prises du même endroit (clic droit ▸ Repère) pour suivre "
                     "l'évolution d'un point de vue (pousse des roseaux, végétalisation…).")
        tip.setObjectName("understood")
        tip.setWordWrap(True)
        bar.addWidget(tip, 1)
        v.addLayout(bar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.inner = QWidget()
        self.lay = QVBoxLayout(self.inner)
        self.lay.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        v.addWidget(self.scroll, 1)
        self.strips = []

    def set_chantier(self, cid):
        self.cid = cid
        self.refresh()

    def refresh(self):
        while self.lay.count():
            it = self.lay.takeAt(0)
            wd = it.widget()
            if wd:
                wd.hide()
                wd.setParent(None)
                wd.deleteLater()
        self.strips = []
        if not self.cid:
            return
        db = self.ctx.lib.db
        rows = db.q("""SELECT id, phase, taken_at, repere FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0
                       ORDER BY taken_ts""", (self.cid,))
        self.all_ids = [r["id"] for r in rows]
        groups = {}
        for r in rows:
            groups.setdefault(r["phase"] if r["phase"] in PHASES else None, []).append(r)
        for ph in PHASES:
            lst = groups.get(ph)
            if lst:
                self._section(f"{ph or 'Sans phase'} — {len(lst)} photo(s)", lst)
        rep = {}
        for r in rows:
            if r["repere"]:
                rep.setdefault(r["repere"], []).append(r)
        for name, lst in rep.items():
            self._section(f"📍 Point de vue « {name} » — évolution ({len(lst)} photos)", lst)
        if not rows:
            self.lay.addWidget(QLabel("Aucune photo rattachée à ce chantier."))
        self.lay.addStretch(1)

    def _section(self, title, rows):
        lab = QLabel(title)
        lab.setObjectName("h2")
        self.lay.addWidget(lab)
        s = Strip(self.ctx)
        ids = [r["id"] for r in rows]
        for r in rows:
            d = datetime.fromisoformat(r["taken_at"]).strftime("%d/%m/%Y") if r["taken_at"] else ""
            it = QListWidgetItem(QIcon(str(self.ctx.lib.thumb_path(r["id"]))), d)
            it.setData(Qt.UserRole, r["id"])
            s.addItem(it)
        s.itemDoubleClicked.connect(lambda it, ids=ids: self.open_photo.emit(it.data(Qt.UserRole), ids))
        self.lay.addWidget(s)
        self.strips.append(s)

    def selected(self):
        return list(dict.fromkeys(it.data(Qt.UserRole) for s in self.strips for it in s.selectedItems()))

    def compare_auto(self):
        db = self.ctx.lib.db
        if not self.all_ids:
            return
        a = db.scalar("""SELECT id FROM photos WHERE chantier_id=? AND phase='Avant' AND missing=0
                         ORDER BY taken_ts LIMIT 1""", (self.cid,)) or self.all_ids[0]
        b = db.scalar("""SELECT id FROM photos WHERE chantier_id=? AND phase='Après' AND missing=0
                         ORDER BY taken_ts DESC LIMIT 1""", (self.cid,)) or self.all_ids[-1]
        CompareDialog(self.ctx, a, b, self.all_ids, self).show()

    def compare_sel(self):
        sel = self.selected()
        if len(sel) != 2:
            QMessageBox.information(self, "Comparer", "Sélectionnez exactement 2 photos (Ctrl / Cmd + clic).")
            return
        CompareDialog(self.ctx, sel[0], sel[1], self.all_ids, self).show()
