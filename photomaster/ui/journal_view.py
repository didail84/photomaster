"""Sous-onglet Journal de chantier : un jour = météo réelle, effectif, engins, livraisons, notes, intempérie."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout, QWidget)

from .. import journal, weather


class JournalWidget(QWidget):
    open_photo = Signal(int, list)
    changed = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.cid = None
        self.day = None
        self._loading = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        b = QPushButton("＋ Ajouter un jour…")
        b.clicked.connect(self.add_day)
        bar.addWidget(b)
        b = QPushButton("🌦 Récupérer la météo de tous les jours")
        b.clicked.connect(self.fetch_all)
        bar.addWidget(b)
        bar.addStretch()
        b = QPushButton("📄 Journal PDF…")
        b.setObjectName("primary")
        b.clicked.connect(self.pdf)
        bar.addWidget(b)
        v.addLayout(bar)
        split = QSplitter()
        self.days = QListWidget()
        self.days.setMinimumWidth(250)
        self.days.currentItemChanged.connect(lambda cur, prev: self.load_day(cur.data(Qt.UserRole) if cur else None))
        split.addWidget(self.days)
        right = QWidget()
        f = QFormLayout(right)
        self.title = QLabel()
        self.title.setObjectName("h2")
        f.addRow(self.title)
        self.meteo = QLabel()
        self.meteo.setWordWrap(True)
        f.addRow("Météo :", self.meteo)
        self.effectif = QLineEdit()
        self.effectif.setPlaceholderText("ex. 3 compagnons + 1 intérimaire")
        self.engins = QLineEdit()
        self.engins.setPlaceholderText("ex. mini-pelle 5 t, dumper")
        self.livraisons = QLineEdit()
        self.livraisons.setPlaceholderText("ex. 25 t de gravier 2/4, géomembrane EPDM")
        self.intemp = QCheckBox("Journée d'intempérie")
        self.heures = QDoubleSpinBox()
        self.heures.setRange(0, 24)
        self.heures.setSuffix(" h perdues")
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Travaux réalisés, visites, incidents, décisions…")
        row = QHBoxLayout()
        row.addWidget(self.intemp)
        row.addWidget(self.heures)
        row.addStretch()
        f.addRow("Effectif :", self.effectif)
        self.pointage = QLabel()
        self.pointage.setObjectName("understood")
        self.pointage.setWordWrap(True)
        f.addRow("", self.pointage)
        f.addRow("Engins / matériel :", self.engins)
        f.addRow("Livraisons :", self.livraisons)
        f.addRow("", row)
        f.addRow("Notes :", self.notes)
        self.hint = QLabel()
        self.hint.setObjectName("understood")
        self.hint.setWordWrap(True)
        f.addRow(self.hint)
        self.strip = QListWidget()
        self.strip.setViewMode(QListWidget.IconMode)
        self.strip.setIconSize(QSize(120, 90))
        self.strip.setFixedHeight(120)
        self.strip.setFlow(QListWidget.LeftToRight)
        self.strip.setWrapping(False)
        self.strip.itemDoubleClicked.connect(lambda it: self.open_photo.emit(it.data(Qt.UserRole), self._day_ids))
        f.addRow("Photos du jour :", self.strip)
        split.addWidget(right)
        split.setSizes([260, 800])
        v.addWidget(split, 1)
        for w in (self.effectif, self.engins, self.livraisons):
            w.editingFinished.connect(self.save)
        self.intemp.toggled.connect(lambda _: self.save())
        self.heures.valueChanged.connect(lambda _: self.save())
        self.notes.textChanged.connect(self.save)
        self._day_ids = []

    def set_chantier(self, cid):
        self.cid = cid
        self.refresh()

    def refresh(self):
        self.days.blockSignals(True)
        self.days.clear()
        self.days.blockSignals(False)
        if not self.cid:
            self.load_day(None)
            return
        lib = self.ctx.lib
        for d in journal.days(lib, self.cid):
            e = journal.entry(lib, self.cid, d)
            n = len(journal.day_photos(lib, self.cid, d))
            mark = " ⛈" if e["intemperie"] else ""
            it = QListWidgetItem(f"{journal.day_label(d)}{mark}\n{n} photo(s)" + (" · noté" if e["notes"] else ""))
            it.setData(Qt.UserRole, d)
            self.days.addItem(it)
        if self.days.count():
            self.days.setCurrentRow(0)
        else:
            self.load_day(None)

    def load_day(self, d):
        self._loading = True
        self.day = d
        for w in (self.effectif, self.engins, self.livraisons):
            w.setText("")
        self.pointage.setText("")
        self.notes.setPlainText("")
        self.strip.clear()
        self.setEnabled(True)
        if not d:
            self.title.setText("Aucun jour — ajoutez des photos au chantier ou un jour à la main.")
            self.meteo.setText("")
            self._loading = False
            return
        lib = self.ctx.lib
        e = journal.entry(lib, self.cid, d)
        self.title.setText(journal.day_label(d).capitalize())
        self.effectif.setText(e["effectif"] or "")
        rows = lib.db.q("SELECT salarie, heures, activite FROM pointage WHERE chantier_id=? AND day=? ORDER BY id",
                        (self.cid, d))
        from ..pointage import fmt_h
        self.pointage.setText("Pointage : " + " · ".join(f"{r['salarie'] or '?'} {fmt_h(r['heures'] or 0)} h"
                                                           + (f" ({r['activite']})" if r["activite"] else "")
                                                           for r in rows) if rows else "")
        self.engins.setText(e["engins"] or "")
        self.livraisons.setText(e["livraisons"] or "")
        self.intemp.setChecked(bool(e["intemperie"]))
        self.heures.setValue(float(e["heures_perdues"] or 0))
        self.notes.setPlainText(e["notes"] or "")
        w = journal.day_weather(lib, self.cid, d)
        bad, why = weather.is_bad_weather(w)
        self.meteo.setText(weather.describe(w) + (f"  —  ⚠️ intempérie probable ({why})" if bad else "")
                           if w else "Météo indisponible (pas d'Internet, ou chantier sans position GPS).")
        self.hint.setText("Indicatif : pluie ≥ 10 mm, neige, rafales ≥ 60 km/h, gel ou orage. "
                          "C'est vous qui déclarez l'intempérie." if bad and not e["intemperie"] else "")
        self._day_ids = journal.day_photos(lib, self.cid, d)
        for pid in self._day_ids:
            it = QListWidgetItem(QIcon(str(lib.thumb_path(pid))), "")
            it.setData(Qt.UserRole, pid)
            self.strip.addItem(it)
        self._loading = False

    def save(self):
        if self._loading or not self.day or not self.cid:
            return
        journal.save_entry(self.ctx.lib, self.cid, self.day, effectif=self.effectif.text().strip(),
                           engins=self.engins.text().strip(), livraisons=self.livraisons.text().strip(),
                           notes=self.notes.toPlainText().strip(), intemperie=1 if self.intemp.isChecked() else 0,
                           heures_perdues=self.heures.value() or None)

    def add_day(self):
        if not self.cid:
            return
        d = QDialog(self)
        d.setWindowTitle("Ajouter un jour")
        f = QFormLayout(d)
        de = QDateEdit(QDate.currentDate())
        de.setCalendarPopup(True)
        de.setDisplayFormat("dd/MM/yyyy")
        f.addRow("Date :", de)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if d.exec():
            day = de.date().toString("yyyy-MM-dd")
            journal.save_entry(self.ctx.lib, self.cid, day)
            self.refresh()
            for i in range(self.days.count()):
                if self.days.item(i).data(Qt.UserRole) == day:
                    self.days.setCurrentRow(i)

    def fetch_all(self):
        if not self.cid:
            return
        ds = journal.days(self.ctx.lib, self.cid)
        n = journal.prefetch_weather(self.ctx.lib, self.cid, ds)
        QMessageBox.information(self, "Météo", f"Météo récupérée pour {n} jour(s)." if n else
                                "Météo indisponible : vérifiez la connexion Internet et la position GPS du chantier.")
        self.load_day(self.day)

    def pdf(self):
        if not self.cid:
            return
        from .report_dialogs import _run, company
        ds = journal.days(self.ctx.lib, self.cid)
        if not ds:
            return
        d = QDialog(self)
        d.setWindowTitle("Journal de chantier PDF")
        f = QFormLayout(d)
        a, b = QDateEdit(QDate.fromString(min(ds), "yyyy-MM-dd")), QDateEdit(QDate.fromString(max(ds), "yyyy-MM-dd"))
        for x in (a, b):
            x.setCalendarPopup(True)
            x.setDisplayFormat("dd/MM/yyyy")
        f.addRow("Du :", a)
        f.addRow("Au :", b)
        stamp = QCheckBox("Incruster date et GPS sur les photos")
        stamp.setChecked(True)
        f.addRow("", stamp)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if not d.exec():
            return
        name = self.ctx.lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (self.cid,))
        dest, _ = QFileDialog.getSaveFileName(self, "Journal", str(Path.home() / f"Journal de chantier - {name}.pdf"),
                                              "PDF (*.pdf)")
        if not dest:
            return
        lib, cid, comp = self.ctx.lib, self.cid, company(self.ctx)
        d0, d1, st = a.date().toString("yyyy-MM-dd"), b.date().toString("yyyy-MM-dd"), stamp.isChecked()
        _run(self, lambda progress: (progress("Création du journal (météo comprise)…", 0, 0),
                                     journal.build_pdf(lib, cid, dest, d0, d1, comp, stamp=st))[1], "Journal créé :")
