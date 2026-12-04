"""Barre des filtres actifs (puces), tri, taille des miniatures, compteur."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QSlider, QToolButton, QVBoxLayout, QWidget, QFrame)

from .dialogs import AdvancedFilterDialog


class FilterBar(QWidget):
    thumb_size_changed = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 4, 8, 2)
        v.setSpacing(2)
        top = QHBoxLayout()
        self.chips_area = QScrollArea()
        self.chips_area.setWidgetResizable(True)
        self.chips_area.setFrameShape(QFrame.NoFrame)
        self.chips_area.setFixedHeight(34)
        self.chips_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.chips_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.chips_w = QWidget()
        self.chips = QHBoxLayout(self.chips_w)
        self.chips.setContentsMargins(0, 0, 0, 0)
        self.chips_area.setWidget(self.chips_w)
        top.addWidget(self.chips_area, 1)
        self.count = QLabel()
        top.addWidget(self.count)
        save = QToolButton()
        save.setText("☆ Enregistrer ▾")
        save.setToolTip("Enregistrer la recherche comme album intelligent, ou en faire une règle automatique")
        save.setPopupMode(QToolButton.InstantPopup)
        sm = QMenu(save)
        sm.addAction("Enregistrer comme album intelligent…", self.save_search)
        sm.addAction("Créer une règle automatique…", self.create_rule)
        save.setMenu(sm)
        top.addWidget(save)
        adv = QPushButton("⚙ Filtres…")
        adv.clicked.connect(lambda: AdvancedFilterDialog(ctx, self).exec())
        top.addWidget(adv)
        self.sort = QComboBox()
        for k, lab in [("date_desc", "Plus récentes"), ("date_asc", "Plus anciennes"),
                       ("added", "Dernières ajoutées"), ("quality", "Meilleures photos"), ("name", "Nom de fichier")]:
            self.sort.addItem(lab, k)
        self.sort.currentIndexChanged.connect(self._sort)
        top.addWidget(self.sort)
        self.size = QSlider(Qt.Horizontal)
        self.size.setRange(90, 400)
        self.size.setFixedWidth(110)
        self.size.setValue(int(ctx.app_settings.get("thumb_size", 170)))
        self.size.setToolTip("Taille des miniatures (ou Ctrl + molette)")
        self.size.valueChanged.connect(self._size)
        top.addWidget(self.size)
        v.addLayout(top)
        self.understood = QLabel()
        self.understood.setObjectName("understood")
        self.understood.setWordWrap(True)
        v.addWidget(self.understood)
        ctx.results_changed.connect(self.refresh)

    def _sort(self):
        self.ctx.order = self.sort.currentData()
        self.ctx.search()

    def _size(self, v):
        self.ctx.app_settings.data["thumb_size"] = v
        self.thumb_size_changed.emit(v)

    def refresh(self):
        while self.chips.count():
            it = self.chips.takeAt(0)
            wdg = it.widget()
            if wdg:
                wdg.hide()
                wdg.setParent(None)
                wdg.deleteLater()
        chips = self.ctx.chips() if self.ctx.lib else []
        if not chips:
            lab = QLabel("Toutes les photos")
            lab.setObjectName("h2")
            self.chips.addWidget(lab)
        for attr, label, value in chips:
            b = QPushButton(f"{label}  ✕")
            b.setObjectName("chip")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip("Retirer ce filtre")
            b.clicked.connect(lambda _=False, a=attr, v=value: self.ctx.remove_chip(a, v))
            self.chips.addWidget(b)
        if len(chips) > 1:
            b = QPushButton("Tout effacer")
            b.setFlat(True)
            b.clicked.connect(lambda: self.ctx.clear_filter())
            self.chips.addWidget(b)
        self.chips.addStretch()
        n = len(self.ctx.result.ids)
        self.count.setText(f"<b>{n:,}</b> photo{'s' if n > 1 else ''}".replace(",", " "))
        u = self.ctx.result.understood
        self.understood.setText(("Compris : " + " · ".join(u)) if u else "")
        self.understood.setVisible(bool(u))

    # --- recherches enregistrées et règles -------------------------------------------------
    def save_search(self):
        from .. import rules
        if self.ctx.filter.is_empty():
            QMessageBox.information(self, "Album intelligent", "Faites d'abord une recherche ou choisissez des filtres.")
            return
        name, ok = QInputDialog.getText(self, "Album intelligent", "Nom (il se met à jour tout seul) :",
                                        text=self.ctx.filter.text or "")
        if ok and name.strip():
            rules.save_search(self.ctx.lib, name.strip(), self.ctx.filter)
            self.ctx.notify_data()

    def create_rule(self):
        from .. import rules
        if self.ctx.filter.is_empty():
            QMessageBox.information(self, "Règle", "Faites d'abord une recherche ou choisissez des filtres : ce sera "
                                                   "la condition de la règle.")
            return
        labels = list(rules.ACTIONS.values())
        act_label, ok = QInputDialog.getItem(self, "Règle automatique", "Pour toute photo qui correspond, action :",
                                             labels, 0, False)
        if not ok:
            return
        act = list(rules.ACTIONS)[labels.index(act_label)]
        db = self.ctx.lib.db
        value = None
        if act == "album":
            names = [r[0] for r in db.q("SELECT name FROM albums ORDER BY name")]
            value, ok = QInputDialog.getItem(self, "Album", "Album (nouveau ou existant) :", names or [""], 0, True)
        elif act == "tag":
            names = sorted(set(self.ctx.lib.taxonomy.label_names()) | {r[0] for r in db.q("SELECT name FROM tags")})
            value, ok = QInputDialog.getItem(self, "Étiquette", "Étiquette :", names, 0, True)
        elif act == "chantier":
            names = [r[0] for r in db.q("SELECT name FROM chantiers ORDER BY created_at DESC")]
            if not names:
                QMessageBox.information(self, "Règle", "Aucun chantier.")
                return
            value, ok = QInputDialog.getItem(self, "Chantier", "Chantier :", names, 0, False)
        elif act == "phase":
            value, ok = QInputDialog.getItem(self, "Phase", "Phase :", ["Avant", "Pendant", "Après", "Réserve",
                                                                         "Remarque"], 0, False)
        if not ok or (act in ("album", "tag", "chantier", "phase") and not (value or "").strip()):
            return
        name, ok = QInputDialog.getText(self, "Règle", "Nom de la règle :",
                                        text=f"{self.ctx.filter.text or 'Filtres'} → {value or act_label}")
        if not ok:
            return
        rid = rules.add_rule(self.ctx.lib, name.strip() or act_label, self.ctx.filter, act, (value or "").strip() or None)
        n = rules.apply_rule(self.ctx.lib, db.q1("SELECT * FROM rules WHERE id=?", (rid,)))
        QMessageBox.information(self, "Règle", f"Règle créée et appliquée à {n} photo(s).\n"
                                               "Elle s'appliquera aussi aux nouvelles photos après chaque analyse.\n"
                                               "Gestion : Réglages ▸ Automatisations.")
        self.ctx.notify_data()
