"""Onglet « À trier » : nouvelles photos arrivées (téléphone, WhatsApp, carte SD), chantier proposé."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .. import inbox


class DayCard(QFrame):
    def __init__(self, view, g, chantiers):
        super().__init__()
        self.view, self.g = view, g
        self.setObjectName("card")
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().Policy.Maximum)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        t = QLabel(f"<b>{g['label']}</b> — {len(g['ids'])} photo(s)")
        top.addWidget(t)
        top.addStretch()
        top.addWidget(QLabel("Chantier :"))
        self.combo = QComboBox()
        self.combo.addItem("— aucun (photos hors chantier) —", None)
        for cid, name in chantiers:
            self.combo.addItem(name, cid)
        self.combo.setCurrentIndex(max(0, self.combo.findData(g["chantier_id"])))
        self.combo.setMinimumWidth(240)
        top.addWidget(self.combo)
        if g["chantier_id"]:
            r = QLabel(f"proposé : {g['reason']}")
            r.setObjectName("understood")
            top.addWidget(r)
        ok = QPushButton("✔ Valider")
        ok.setObjectName("primary")
        ok.clicked.connect(self.validate)
        top.addWidget(ok)
        v.addLayout(top)
        self.strip = QListWidget()
        self.strip.setViewMode(QListWidget.IconMode)
        self.strip.setIconSize(QSize(130, 98))
        self.strip.setFixedHeight(128)
        self.strip.setFlow(QListWidget.LeftToRight)
        self.strip.setWrapping(False)
        self.strip.setSelectionMode(QAbstractItemView.ExtendedSelection)
        for pid in g["ids"]:
            it = QListWidgetItem(QIcon(str(view.ctx.lib.thumb_path(pid))), "")
            it.setData(Qt.UserRole, pid)
            sug = g["per_photo"].get(pid)
            if sug and sug != g["chantier_id"]:
                it.setToolTip("Chantier différent proposé pour cette photo")
            self.strip.addItem(it)
        self.strip.itemDoubleClicked.connect(lambda it: view.open_photo.emit(it.data(Qt.UserRole), g["ids"]))
        v.addWidget(self.strip)

    def validate(self):
        sel = [it.data(Qt.UserRole) for it in self.strip.selectedItems()]
        ids = sel or self.g["ids"]
        inbox.validate(self.view.ctx.lib, ids, self.combo.currentData())
        self.view.changed()


class InboxView(QWidget):
    open_photo = Signal(int, list)
    count_changed = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        t = QLabel("À trier")
        t.setObjectName("h2")
        top.addWidget(t)
        self.info = QLabel()
        top.addWidget(self.info, 1)
        b1 = QPushButton("Tout valider avec les propositions")
        b1.setObjectName("primary")
        b1.clicked.connect(self.validate_all)
        b2 = QPushButton("Tout marquer comme trié")
        b2.clicked.connect(self.mark_all)
        top.addWidget(b1)
        top.addWidget(b2)
        v.addLayout(top)
        tip = QLabel("Les photos arrivées depuis le premier import (téléphone synchronisé, WhatsApp, carte SD…) "
                     "attendent ici. PhotoMaster propose le chantier d'après la position GPS, les autres photos du "
                     "même jour ou le dossier. Sélectionnez des photos dans une journée pour ne valider qu'elles.")
        tip.setWordWrap(True)
        tip.setObjectName("understood")
        v.addWidget(tip)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.inner = QWidget()
        self.lay = QVBoxLayout(self.inner)
        self.lay.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        v.addWidget(self.scroll, 1)
        self.groups = []

    def refresh(self):
        while self.lay.count():
            it = self.lay.takeAt(0)
            wd = it.widget()
            if wd:
                wd.hide()
                wd.setParent(None)
                wd.deleteLater()
        if not self.ctx.lib:
            return
        self.groups = inbox.groups(self.ctx.lib)
        chantiers = [(r[0], r[1]) for r in self.ctx.lib.db.q("SELECT id, name FROM chantiers ORDER BY created_at DESC")]
        for g in self.groups[:60]:
            self.lay.addWidget(DayCard(self, g, chantiers))
        n = sum(len(g["ids"]) for g in self.groups)
        self.info.setText(f"{n} photo(s) sur {len(self.groups)} jour(s)" if n else "Rien à trier 🎉")
        if len(self.groups) > 60:
            self.lay.addWidget(QLabel("… validez les premières journées pour voir les suivantes."))
        self.lay.addStretch(1)
        self.count_changed.emit(n)

    def changed(self):
        self.refresh()
        self.ctx.notify_data()

    def validate_all(self):
        for g in self.groups:
            inbox.validate(self.ctx.lib, g["ids"], g["chantier_id"])
        self.changed()

    def mark_all(self):
        if QMessageBox.question(self, "À trier", "Marquer toutes les photos comme triées, sans les rattacher ?") \
                == QMessageBox.Yes:
            self.ctx.lib.db.x("UPDATE photos SET reviewed=1 WHERE reviewed=0")
            self.changed()
