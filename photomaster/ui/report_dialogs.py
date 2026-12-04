"""Dialogues des rapports PDF, du book de références et de la galerie web."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QProgressDialog, QPushButton, QSpinBox, QVBoxLayout)

from .. import gallery, reports
from .actions import open_external, reveal_in_folder
from .workers import FuncWorker


def company(ctx) -> dict:
    s = ctx.app_settings
    return {k: s.get(k) for k in ("company_name", "company_address", "company_contact", "company_logo",
                                  "report_color", "report_author", "map_source", "map_cadastre")}


def _run(parent, fn, done_msg, open_path=True):
    """Exécute fn en tâche de fond avec une fenêtre d'attente."""
    prog = QProgressDialog("Préparation…", None, 0, 0, parent)
    prog.setWindowTitle("PhotoMaster")
    prog.setMinimumDuration(0)
    prog.setWindowModality(Qt.WindowModal)
    w = FuncWorker(lambda progress, cancel: fn(progress))
    parent._pm_worker = w

    def on_prog(stage, a, b):
        prog.setLabelText(stage)
        if b:
            prog.setRange(0, b)
            prog.setValue(a)

    def ok(res):
        prog.close()
        QMessageBox.information(parent, "PhotoMaster", f"{done_msg}\n{res}")
        if open_path:
            p = Path(str(res))
            (open_external if p.suffix.lower() == ".pdf" else reveal_in_folder)(str(p / "index.html") if p.is_dir() else str(p))

    w.progress.connect(on_prog)
    w.finished_ok.connect(ok)
    w.failed.connect(lambda e: (prog.close(), QMessageBox.critical(parent, "Erreur", e[-900:])))
    w.start()


class ReportDialog(QDialog):
    def __init__(self, ctx, chantier_id, selected_ids=(), template="visite", parent=None):
        super().__init__(parent)
        self.ctx, self.cid, self.sel = ctx, chantier_id, list(selected_ids)
        name = ctx.lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (chantier_id,))
        self.name = name
        self.setWindowTitle(f"Rapport PDF — {name}")
        f = QFormLayout(self)
        self.tpl = QComboBox()
        for k, v in reports.TEMPLATES.items():
            self.tpl.addItem(v, k)
        self.tpl.setCurrentIndex(self.tpl.findData(template))
        f.addRow("Modèle :", self.tpl)
        self.per = QComboBox()
        for n, lab in ((1, "1 photo par page (grandes)"), (2, "2 photos par page"), (4, "4 photos par page"),
                       (6, "6 photos par page (compact)")):
            self.per.addItem(lab, n)
        self.per.setCurrentIndex(1)
        f.addRow("Mise en page :", self.per)
        self.stamp = QCheckBox("Incruster date, GPS et chantier sur chaque photo")
        self.stamp.setChecked(True)
        self.map = QCheckBox("Plan de situation (carte, nécessite Internet)")
        self.map.setChecked(True)
        self.plans = QCheckBox("Plans du chantier avec les photos et réserves épinglées")
        self.plans.setChecked(True)
        self.only = QCheckBox(f"Seulement les {len(self.sel)} photo(s) sélectionnée(s)")
        self.only.setVisible(bool(self.sel))
        self.only.setChecked(bool(self.sel))
        self.anon = QCheckBox("Flouter les visages et les plaques d'immatriculation (RGPD)")
        for w in (self.stamp, self.map, self.plans, self.anon, self.only):
            f.addRow("", w)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Observations de la visite (facultatif)…")
        self.notes.setMaximumHeight(110)
        f.addRow("Observations :", self.notes)
        hint = QLabel("Logo, nom et coordonnées de l'entreprise : Réglages ▸ Rapports et entreprise.")
        hint.setObjectName("understood")
        f.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Créer le PDF…")
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def go(self):
        tpl = self.tpl.currentData()
        prefix = {"visite": "Rapport de visite", "reception": "PV de réception", "doe": "Dossier photo"}[tpl]
        dest, _ = QFileDialog.getSaveFileName(self, "Enregistrer le rapport",
                                              str(Path.home() / f"{prefix} - {self.name}.pdf"), "PDF (*.pdf)")
        if not dest:
            return
        lib, cid = self.ctx.lib, self.cid
        kw = dict(template=tpl, per_page=self.per.currentData(), photo_ids=self.sel if self.only.isChecked() else None,
                  stamp=self.stamp.isChecked(), include_map=self.map.isChecked(), include_plans=self.plans.isChecked(),
                  company=company(self.ctx), visit_notes=self.notes.toPlainText().strip(),
                  anonymize=self.anon.isChecked())
        self.accept()
        _run(self.parent(), lambda progress: (progress("Création du rapport PDF…", 0, 0),
                                              reports.build_report(lib, cid, dest, **kw))[1], "Rapport créé :")


class BookDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Book de références")
        self.resize(560, 620)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Chantiers à présenter (une page par chantier, avec les plus belles photos : favoris, "
                           "notes ★, phase « Après », puis note de qualité)."))
        self.list = QListWidget()
        for r in ctx.lib.db.q("SELECT id, name, ouvrage, city, end_date, start_date, in_book FROM chantiers "
                              "ORDER BY COALESCE(end_date, start_date) DESC"):
            year = (r["end_date"] or r["start_date"] or "")[:4]
            it = QListWidgetItem(" · ".join(x for x in (r["name"], r["ouvrage"], r["city"], year) if x))
            it.setData(Qt.UserRole, r["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if r["in_book"] in (None, 1) else Qt.Unchecked)
            self.list.addItem(it)
        v.addWidget(self.list)
        row = QHBoxLayout()
        for txt, st in (("Tout cocher", Qt.Checked), ("Tout décocher", Qt.Unchecked)):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, s=st: [self.list.item(i).setCheckState(s) for i in range(self.list.count())])
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        f = QFormLayout()
        self.title = QLineEdit("Nos références")
        self.sub = QLineEdit("Phyto-épuration, bassins et aménagements extérieurs")
        self.nb = QSpinBox()
        self.nb.setRange(1, 7)
        self.nb.setValue(4)
        f.addRow("Titre :", self.title)
        f.addRow("Sous-titre :", self.sub)
        f.addRow("Photos par chantier :", self.nb)
        self.anon = QCheckBox("Flouter les visages et les plaques d'immatriculation (RGPD)")
        self.anon.setChecked(True)
        self.edits = QCheckBox("Utiliser les versions retouchées quand elles existent")
        self.edits.setChecked(True)
        f.addRow("", self.anon)
        f.addRow("", self.edits)
        v.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Créer le book PDF…")
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def go(self):
        ids = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
               if self.list.item(i).checkState() == Qt.Checked]
        db = self.ctx.lib.db
        for i in range(self.list.count()):
            it = self.list.item(i)
            db.x("UPDATE chantiers SET in_book=? WHERE id=?", (1 if it.checkState() == Qt.Checked else 0,
                                                               it.data(Qt.UserRole)), commit=False)
        db.commit()
        if not ids:
            QMessageBox.information(self, "Book", "Cochez au moins un chantier.")
            return
        dest, _ = QFileDialog.getSaveFileName(self, "Book de références", str(Path.home() / f"{self.title.text()}.pdf"),
                                              "PDF (*.pdf)")
        if not dest:
            return
        lib, t, s, n, comp = self.ctx.lib, self.title.text(), self.sub.text(), self.nb.value(), company(self.ctx)
        an, ed = self.anon.isChecked(), self.edits.isChecked()
        self.accept()
        _run(self.parent(), lambda progress: (progress("Création du book…", 0, 0),
                                              reports.build_book(lib, ids, dest, comp, t, s, n, an, ed))[1], "Book créé :")


class GalleryDialog(QDialog):
    def __init__(self, ctx, ids, default_title="Photos", parent=None):
        super().__init__(parent)
        self.ctx, self.ids = ctx, list(ids)
        self.setWindowTitle(f"Galerie web — {len(ids)} photo(s)")
        f = QFormLayout(self)
        f.addRow(QLabel("Une page web autonome à envoyer (clé USB, WeTransfer, mail en .zip) : elle s'ouvre dans\n"
                        "n'importe quel navigateur, sans Internet ni compte."))
        self.title = QLineEdit(default_title)
        self.sub = QLineEdit()
        self.group = QComboBox()
        for k, lab in (("date", "Par jour"), ("phase", "Par phase (avant / pendant / après)"), ("none", "Sans regroupement")):
            self.group.addItem(lab, k)
        self.stamp = QCheckBox("Incruster date et GPS sur les photos")
        self.zip = QCheckBox("Compresser en un fichier .zip (pour l'envoi)")
        self.zip.setChecked(True)
        self.anon = QCheckBox("Flouter les visages et les plaques d'immatriculation (RGPD)")
        self.anon.setChecked(True)
        row = QHBoxLayout()
        self.folder = QLineEdit(str(Path.home() / "Desktop"))
        b = QPushButton("…")
        b.clicked.connect(lambda: self.folder.setText(QFileDialog.getExistingDirectory(self, "Dossier", self.folder.text())
                                                      or self.folder.text()))
        row.addWidget(self.folder)
        row.addWidget(b)
        f.addRow("Titre :", self.title)
        f.addRow("Sous-titre :", self.sub)
        f.addRow("Regroupement :", self.group)
        f.addRow("", self.stamp)
        f.addRow("", self.zip)
        f.addRow("", self.anon)
        f.addRow("Enregistrer dans :", row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Créer la galerie")
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def go(self):
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in self.title.text()).strip() or "galerie"
        dest = Path(self.folder.text()) / safe
        lib, ids = self.ctx.lib, self.ids
        kw = dict(title=self.title.text(), subtitle=self.sub.text(), group_by=self.group.currentData(),
                  stamp=self.stamp.isChecked(), make_zip=self.zip.isChecked(), company=company(self.ctx),
                  anonymize=self.anon.isChecked())
        self.accept()
        _run(self.parent(), lambda progress: gallery.export_gallery(lib, ids, dest, progress=progress, **kw),
             "Galerie créée :")
