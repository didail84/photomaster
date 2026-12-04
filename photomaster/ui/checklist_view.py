"""Sous-onglet Photos obligatoires : étapes à photographier, complétude, association des photos."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QSplitter, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import checklists
from .reserves_view import PhotoPickerDialog


class ChecklistWidget(QWidget):
    open_photo = Signal(int, list)
    changed = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.cid = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Modèle :"))
        self.tpl = QComboBox()
        self.tpl.setMinimumWidth(260)
        bar.addWidget(self.tpl)
        b = QPushButton("Appliquer le modèle")
        b.clicked.connect(self.apply_tpl)
        bar.addWidget(b)
        for txt, fn in (("＋ Étape", self.add_item), ("Supprimer l'étape", self.del_item),
                        ("Associer des photos…", self.pick), ("Retirer la photo", self.unpick),
                        ("Associer automatiquement", self.auto)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        v.addLayout(bar)
        top = QHBoxLayout()
        self.bar = QProgressBar()
        self.bar.setFormat("%v / %m photos obligatoires")
        top.addWidget(self.bar, 1)
        v.addLayout(top)
        split = QSplitter(Qt.Vertical)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["", "Étape", "Phase", "Conseil", "Photos"])
        self.tree.setColumnWidth(0, 34)
        self.tree.setColumnWidth(1, 330)
        self.tree.setRootIsDecorated(False)
        self.tree.itemSelectionChanged.connect(self.show_photos)
        split.addWidget(self.tree)
        self.strip = QListWidget()
        self.strip.setViewMode(QListWidget.IconMode)
        self.strip.setIconSize(QSize(140, 105))
        self.strip.setFlow(QListWidget.LeftToRight)
        self.strip.setWrapping(False)
        self.strip.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.strip.itemDoubleClicked.connect(lambda it: self.open_photo.emit(it.data(Qt.UserRole), [it.data(Qt.UserRole)]))
        split.addWidget(self.strip)
        split.setSizes([380, 140])
        v.addWidget(split, 1)
        tip = QLabel("Astuce : les modèles sont modifiables (Réglages ▸ Photos obligatoires). Une étape avec une "
                     "étiquette se coche toute seule quand une photo du chantier porte cette étiquette.")
        tip.setObjectName("understood")
        tip.setWordWrap(True)
        v.addWidget(tip)

    def set_chantier(self, cid):
        self.cid = cid
        self.tpl.clear()
        names = list(checklists.templates(self.ctx.lib))
        self.tpl.addItems(names)
        if cid:
            cur = self.ctx.lib.db.scalar("SELECT checklist_template FROM chantiers WHERE id=?", (cid,)) \
                or checklists.guess_template(self.ctx.lib, cid)
            if cur in names:
                self.tpl.setCurrentText(cur)
        self.refresh()

    def refresh(self):
        self.tree.clear()
        self.strip.clear()
        if not self.cid:
            self.bar.setRange(0, 1)
            self.bar.setValue(0)
            return
        lib = self.ctx.lib
        for it in checklists.items(lib, self.cid):
            ph = checklists.item_photos(lib, it["id"])
            row = QTreeWidgetItem(["✔" if ph else "✘", it["title"], it["phase"] or "",
                                   it["hint"] or (f"étiquette « {it['tag']} »" if it["tag"] else ""), str(len(ph))])
            row.setForeground(0, QColor("#2e7d32") if ph else QColor("#c62828"))
            row.setData(0, Qt.UserRole, it["id"])
            if ph:
                row.setIcon(1, QIcon(str(lib.thumb_path(ph[0]))))
            self.tree.addTopLevelItem(row)
        done, total = checklists.completion(lib, self.cid)
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(done)
        if total == 0:
            self.bar.setFormat("Aucune étape : choisissez un modèle puis « Appliquer le modèle »")
        else:
            self.bar.setFormat("%v / %m photos obligatoires")

    def current(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.UserRole) if it else None

    def show_photos(self):
        self.strip.clear()
        iid = self.current()
        if not iid:
            return
        for pid in checklists.item_photos(self.ctx.lib, iid):
            it = QListWidgetItem(QIcon(str(self.ctx.lib.thumb_path(pid))), "")
            it.setData(Qt.UserRole, pid)
            self.strip.addItem(it)

    def apply_tpl(self):
        if not self.cid:
            return
        replace = False
        if checklists.items(self.ctx.lib, self.cid):
            r = QMessageBox.question(self, "Modèle", "Remplacer les étapes existantes ?\n(Non = ajouter à la suite)",
                                     QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return
            replace = r == QMessageBox.Yes
        checklists.apply_template(self.ctx.lib, self.cid, self.tpl.currentText(), replace)
        self._changed()

    def add_item(self):
        if not self.cid:
            return
        t, ok = QInputDialog.getText(self, "Étape", "Ce qu'il faut photographier :")
        if ok and t.strip():
            ph, ok = QInputDialog.getItem(self, "Phase", "Phase :", ["Avant", "Pendant", "Après", ""], 1, False)
            db = self.ctx.lib.db
            pos = (db.scalar("SELECT MAX(position) FROM checklist_items WHERE chantier_id=?", (self.cid,), 0) or 0) + 1
            db.x("INSERT INTO checklist_items(chantier_id, position, title, phase) VALUES(?,?,?,?)",
                 (self.cid, pos, t.strip(), ph or None))
            self._changed()

    def del_item(self):
        iid = self.current()
        if iid:
            self.ctx.lib.db.x("DELETE FROM checklist_items WHERE id=?", (iid,))
            self._changed()

    def pick(self):
        iid = self.current()
        if not iid:
            QMessageBox.information(self, "Photos obligatoires", "Sélectionnez d'abord une étape.")
            return
        ids = [r[0] for r in self.ctx.lib.db.q("""SELECT id FROM photos WHERE chantier_id=? AND missing=0
                                                  AND is_rejected=0 ORDER BY taken_ts""", (self.cid,))]
        d = PhotoPickerDialog(self.ctx, ids, "Photos de cette étape", checklists.item_photos(self.ctx.lib, iid), self)
        if d.exec():
            checklists.assign(self.ctx.lib, iid, d.selected())
            self._changed()

    def assign_photos(self, ids):
        """Appelé depuis le menu contextuel des photos."""
        iid = self.current()
        if iid:
            checklists.assign(self.ctx.lib, iid, ids)
            self._changed()

    def unpick(self):
        iid = self.current()
        sel = [it.data(Qt.UserRole) for it in self.strip.selectedItems()]
        if iid and sel:
            checklists.unassign(self.ctx.lib, iid, sel)
            self._changed()

    def auto(self):
        if self.cid:
            n = checklists.auto_match(self.ctx.lib, self.cid)
            QMessageBox.information(self, "Photos obligatoires", f"{n} étape(s) cochée(s) automatiquement.")
            self._changed()

    def _changed(self):
        cur = self.current()
        self.refresh()
        for i in range(self.tree.topLevelItemCount()):
            if self.tree.topLevelItem(i).data(0, Qt.UserRole) == cur:
                self.tree.setCurrentItem(self.tree.topLevelItem(i))
        self.changed.emit()
