"""Positionner les photos d'après une ou plusieurs traces GPX (montre, téléphone, GPS)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QVBoxLayout)

from .. import geotag


class GpxDialog(QDialog):
    def __init__(self, ctx, selected_ids, parent=None):
        super().__init__(parent)
        self.ctx, self.sel = ctx, list(selected_ids)
        self.setWindowTitle("Positionner les photos avec une trace GPX")
        self.resize(560, 460)
        v = QVBoxLayout(self)
        lab = QLabel("Exportez la trace de votre montre, téléphone ou GPS au format GPX (Strava, Garmin Connect, "
                     "Suunto, Coros…). Chaque photo sans GPS reçoit la position enregistrée à l'heure où elle a "
                     "été prise.")
        lab.setWordWrap(True)
        v.addWidget(lab)
        self.files = QListWidget()
        v.addWidget(self.files)
        row = QHBoxLayout()
        b = QPushButton("Ajouter des fichiers GPX…")
        b.clicked.connect(self.add)
        row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        f = QFormLayout()
        self.offset = QDoubleSpinBox()
        self.offset.setRange(-24 * 60, 24 * 60)
        self.offset.setSuffix(" min")
        self.offset.setToolTip("Si l'horloge de l'appareil photo retarde de 2 minutes, indiquez +2.")
        f.addRow("Décalage de l'horloge de l'appareil :", self.offset)
        self.gap = QDoubleSpinBox()
        self.gap.setRange(1, 240)
        self.gap.setValue(10)
        self.gap.setSuffix(" min")
        f.addRow("Écart maximal avec un point de la trace :", self.gap)
        self.overwrite = QCheckBox("Remplacer aussi les positions GPS d'origine")
        f.addRow("", self.overwrite)
        self.only = QCheckBox(f"Seulement les {len(self.sel)} photo(s) sélectionnée(s)")
        self.only.setVisible(bool(self.sel))
        self.only.setChecked(bool(self.sel))
        f.addRow("", self.only)
        v.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Positionner")
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def add(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Traces GPX", str(Path.home()), "GPX (*.gpx)")
        for f in fs:
            self.files.addItem(f)

    def go(self):
        paths = [self.files.item(i).text() for i in range(self.files.count())]
        if not paths:
            QMessageBox.information(self, "GPX", "Ajoutez au moins un fichier GPX.")
            return
        try:
            res = geotag.apply_gpx(self.ctx.lib, paths, self.offset.value(), self.gap.value(), self.overwrite.isChecked(),
                                   self.sel if self.only.isChecked() else None)
        except Exception as e:
            QMessageBox.warning(self, "GPX", f"Lecture impossible : {e}")
            return
        QMessageBox.information(self, "GPX", f"{res['points']} point(s) lus — {res['tagged']} photo(s) positionnée(s).")
        self.accept()
