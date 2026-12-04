"""Réserves de chantier : liste, fiche, levée avec photo, placement sur plan."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import reserves
from .dialogs import OptionalDate, ask_yes_no
from .photo_grid import PhotoGrid


class PhotoPickerDialog(QDialog):
    """Choisir des photos parmi une liste (ex. photos du chantier)."""

    def __init__(self, ctx, ids, title="Choisir des photos", preselect=(), parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1000, 700)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Sélectionnez une ou plusieurs photos (Ctrl / Cmd + clic)."))
        self.grid = PhotoGrid(ctx)
        self.grid.set_thumb_size(150)
        self.grid.set_ids(ids)
        pre = set(preselect)
        for row, pid in enumerate(ids):
            if pid in pre:
                self.grid.selectionModel().select(self.grid.model_.index(row), self.grid.selectionModel().Select)
        v.addWidget(self.grid)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def selected(self):
        return self.grid.selected_ids()


class PhotoStrip(QListWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(110, 82))
        self.setFixedHeight(112)
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(False)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)

    def set_ids(self, ids):
        self.clear()
        for pid in ids:
            it = QListWidgetItem(QIcon(str(self.ctx.lib.thumb_path(pid))), "")
            it.setData(Qt.UserRole, pid)
            self.addItem(it)

    def ids(self):
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())]


class ReserveDialog(QDialog):
    def __init__(self, ctx, chantier_id, rid=None, preset_photos=(), parent=None):
        super().__init__(parent)
        self.ctx, self.cid, self.rid = ctx, chantier_id, rid
        db = ctx.lib.db
        r = db.q1("SELECT * FROM reserves WHERE id=?", (rid,)) if rid else None
        self.setWindowTitle(f"Réserve R{r['num']}" if r else "Nouvelle réserve")
        self.resize(760, 640)
        f = QFormLayout(self)
        g = lambda k: (r[k] if r and r[k] is not None else "")  # noqa: E731
        self.title = QLineEdit(str(g("title")))
        self.title.setPlaceholderText("ex. Bâche plissée angle nord")
        self.location = QLineEdit(str(g("location")))
        self.resp = QComboBox()
        self.resp.setEditable(True)
        self.resp.addItems([""] + [x[0] for x in db.q("SELECT DISTINCT responsable FROM reserves WHERE responsable<>''")])
        self.resp.setCurrentText(str(g("responsable")))
        self.desc = QPlainTextEdit(str(g("description")))
        self.desc.setMaximumHeight(100)
        self.created = OptionalDate(g("created_date") or date.today().isoformat())
        self.due = OptionalDate(g("due_date") or None)
        self.status = QComboBox()
        self.status.addItems(reserves.STATUSES)
        self.status.setCurrentText(g("status") or "ouverte")
        self.lifted = OptionalDate(g("lifted_date") or None)
        f.addRow("Réserve * :", self.title)
        f.addRow("Localisation :", self.location)
        f.addRow("Responsable / entreprise :", self.resp)
        f.addRow("Description :", self.desc)
        f.addRow("Constatée le :", self.created)
        f.addRow("Échéance :", self.due)
        f.addRow("Statut :", self.status)
        f.addRow("Levée le :", self.lifted)
        self.before = PhotoStrip(ctx)
        self.after = PhotoStrip(ctx)
        self.before.set_ids(reserves.photos(ctx.lib, rid, "constat") if rid else list(preset_photos))
        self.after.set_ids(reserves.photos(ctx.lib, rid, "levee") if rid else [])
        for label, strip, kind in (("Photos du constat :", self.before, "constat"),
                                   ("Photos après reprise :", self.after, "levee")):
            box = QVBoxLayout()
            box.addWidget(strip)
            row = QHBoxLayout()
            add = QPushButton("Ajouter…")
            add.clicked.connect(lambda _=False, s=strip, k=kind: self.pick(s, k))
            rem = QPushButton("Retirer la sélection")
            rem.clicked.connect(lambda _=False, s=strip: [s.takeItem(s.row(i)) for i in s.selectedItems()])
            row.addWidget(add)
            row.addWidget(rem)
            row.addStretch()
            box.addLayout(row)
            w = QWidget()
            w.setLayout(box)
            f.addRow(label, w)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def pick(self, strip, kind):
        ids = [r[0] for r in self.ctx.lib.db.q("""SELECT id FROM photos WHERE chantier_id=? AND missing=0
                                                  ORDER BY taken_ts""", (self.cid,))]
        d = PhotoPickerDialog(self.ctx, ids, "Photos de la réserve", strip.ids(), self)
        if d.exec():
            strip.set_ids(list(dict.fromkeys(strip.ids() + d.selected())))
            if kind == "levee" and d.selected() and self.status.currentText() != "levée":
                self.status.setCurrentText("levée")
                if not self.lifted.value():
                    self.lifted.chk.setChecked(True)

    def save(self):
        if not self.title.text().strip():
            QMessageBox.warning(self, "Réserve", "Indiquez l'intitulé de la réserve.")
            return
        lib = self.ctx.lib
        fields = dict(title=self.title.text().strip(), location=self.location.text().strip(),
                      responsable=self.resp.currentText().strip(), description=self.desc.toPlainText().strip(),
                      created_date=self.created.value(), due_date=self.due.value(), status=self.status.currentText(),
                      lifted_date=self.lifted.value() if self.status.currentText() == "levée" else None)
        if fields["status"] == "levée" and not fields["lifted_date"]:
            fields["lifted_date"] = date.today().isoformat()
        if self.rid is None:
            self.rid = reserves.create(lib, self.cid, fields["title"])
        reserves.update(lib, self.rid, **fields)
        lib.db.x("DELETE FROM reserve_photos WHERE reserve_id=?", (self.rid,))
        reserves.add_photos(lib, self.rid, self.before.ids(), "constat")
        reserves.add_photos(lib, self.rid, self.after.ids(), "levee")
        self.accept()


class ReservesWidget(QWidget):
    changed = Signal()
    place_on_plan = Signal(int)
    reception_pdf = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.cid = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        for txt, fn, prim in (("＋ Nouvelle réserve", self.new, True), ("Modifier", self.edit, False),
                              ("✔ Lever…", self.lift, False), ("Rouvrir", self.reopen, False),
                              ("📍 Placer sur le plan", self.place, False), ("Supprimer", self.delete, False),
                              ("📄 PV de réception…", lambda: self.reception_pdf.emit(), True)):
            b = QPushButton(txt)
            if prim:
                b.setObjectName("primary")
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        self.only_open = QCheckBox("Ouvertes seulement")
        self.only_open.toggled.connect(self.refresh)
        bar.addWidget(self.only_open)
        v.addLayout(bar)
        self.summary = QLabel()
        v.addWidget(self.summary)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["N°", "Réserve", "Localisation", "Responsable", "Constatée", "Échéance",
                                              "Statut", "Photos"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.itemDoubleClicked.connect(lambda *_: self.edit())
        v.addWidget(self.table)

    def set_chantier(self, cid):
        self.cid = cid
        self.refresh()

    def refresh(self):
        self.table.setRowCount(0)
        if not self.cid:
            self.summary.setText("")
            return
        lib = self.ctx.lib
        rows = reserves.for_chantier(lib, self.cid)
        today = date.today().isoformat()
        for r in rows:
            if self.only_open.isChecked() and r["status"] == "levée":
                continue
            i = self.table.rowCount()
            self.table.insertRow(i)
            n_before = len(reserves.photos(lib, r["id"], "constat"))
            n_after = len(reserves.photos(lib, r["id"], "levee"))
            vals = [f"R{r['num']}", r["title"], r["location"], r["responsable"], _d(r["created_date"]),
                    _d(r["due_date"]), "Levée " + _d(r["lifted_date"]) if r["status"] == "levée" else "Ouverte",
                    f"{n_before} + {n_after}" + (" 📍" if r["plan_id"] else "")]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val or "")
                it.setData(Qt.UserRole, r["id"])
                if j == 6:
                    it.setForeground(QColor("#2e7d32") if r["status"] == "levée" else QColor("#c62828"))
                if j == 5 and r["status"] != "levée" and r["due_date"] and r["due_date"] < today:
                    it.setForeground(QColor("#c62828"))
                    it.setToolTip("Échéance dépassée")
                self.table.setItem(i, j, it)
        n, n_open = reserves.summary(lib, self.cid)
        self.summary.setText(f"{n} réserve(s) — {n_open} ouverte(s), {n - n_open} levée(s)")

    def current(self):
        r = self.table.currentRow()
        return self.table.item(r, 0).data(Qt.UserRole) if r >= 0 and self.table.item(r, 0) else None

    def new(self, preset_photos=()):
        if not self.cid:
            return
        if ReserveDialog(self.ctx, self.cid, None, preset_photos, self).exec():
            self._changed()

    def edit(self):
        rid = self.current()
        if rid and ReserveDialog(self.ctx, self.cid, rid, (), self).exec():
            self._changed()

    def lift(self):
        rid = self.current()
        if not rid:
            return
        ids = [r[0] for r in self.ctx.lib.db.q("""SELECT id FROM photos WHERE chantier_id=? AND missing=0
                                                  ORDER BY taken_ts DESC""", (self.cid,))]
        d = PhotoPickerDialog(self.ctx, ids, "Photo(s) après reprise (facultatif)", (), self)
        if d.exec():
            reserves.lift(self.ctx.lib, rid, d.selected())
            self._changed()

    def reopen(self):
        rid = self.current()
        if rid:
            reserves.reopen(self.ctx.lib, rid)
            self._changed()

    def delete(self):
        rid = self.current()
        if rid and ask_yes_no(self, "Supprimer", "Supprimer cette réserve ?"):
            reserves.delete(self.ctx.lib, rid)
            self._changed()

    def place(self):
        rid = self.current()
        if rid:
            self.place_on_plan.emit(rid)

    def _changed(self):
        self.refresh()
        self.changed.emit()


def _d(s):
    if not s:
        return ""
    return QDate.fromString(s[:10], "yyyy-MM-dd").toString("dd/MM/yyyy")
