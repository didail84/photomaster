"""Boîtes de dialogue."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QDateTime
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget,
    QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QSlider,
)

from ..chantiers import PHASES
from ..imaging import COLOR_NAMES
from ..search import FilterState


def ask_yes_no(parent, title, text) -> bool:
    return QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes


# =============================================================================== étiquettes
class TagEditorDialog(QDialog):
    def __init__(self, ctx, ids, parent=None):
        super().__init__(parent)
        self.ctx, self.ids = ctx, ids
        self.setWindowTitle(f"Étiquettes — {len(ids)} photo(s)")
        self.resize(460, 420)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Étiquettes présentes (les étiquettes automatiques sont en italique) :"))
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        lay.addWidget(self.list)
        rm = QPushButton("Retirer les étiquettes sélectionnées")
        rm.clicked.connect(self.remove)
        lay.addWidget(rm)
        row = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QComboBox.NoInsert)
        names = sorted(set(ctx.lib.taxonomy.label_names()) |
                       {r[0] for r in ctx.lib.db.q("SELECT name FROM tags")}, key=str.lower)
        self.combo.addItems(names)
        self.combo.setCurrentText("")
        self.combo.lineEdit().setPlaceholderText("Nouvelle étiquette ou étiquette existante…")
        add = QPushButton("Ajouter")
        add.clicked.connect(self.add)
        row.addWidget(self.combo, 1)
        row.addWidget(add)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.accept)
        lay.addWidget(bb)
        self.reload()

    def reload(self):
        self.list.clear()
        db = self.ctx.lib.db
        marks = ",".join("?" * len(self.ids))
        rows = db.q(f"""SELECT t.id, t.name, t.category, COUNT(*) AS n, MAX(pt.source='manual') AS man
                        FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id
                        WHERE pt.photo_id IN ({marks}) AND pt.source<>'removed'
                        GROUP BY t.id ORDER BY n DESC, t.name""", self.ids)
        for r in rows:
            txt = r["name"] + (f"   ({r['n']}/{len(self.ids)})" if len(self.ids) > 1 else "")
            it = QListWidgetItem(txt)
            it.setData(Qt.UserRole, r["id"])
            if not r["man"]:
                f = it.font()
                f.setItalic(True)
                it.setFont(f)
            self.list.addItem(it)

    def add(self):
        name = self.combo.currentText().strip()
        if not name:
            return
        cat = self.ctx.lib.taxonomy.category_of(name)
        self.ctx.lib.db.add_manual_tag(self.ids, name, cat)
        self.combo.setCurrentText("")
        self.reload()

    def remove(self):
        for it in self.list.selectedItems():
            self.ctx.lib.db.remove_tag(self.ids, it.data(Qt.UserRole))
        self.reload()


# =============================================================================== note / phase
class NoteDialog(QDialog):
    def __init__(self, ctx, ids, parent=None):
        super().__init__(parent)
        self.ctx, self.ids = ctx, ids
        self.setWindowTitle(f"Note — {len(ids)} photo(s)")
        self.resize(420, 300)
        lay = QFormLayout(self)
        first = ctx.lib.db.photo(ids[0])
        self.phase = QComboBox()
        self.phase.addItems([p or "—" for p in PHASES])
        if first["phase"] in PHASES:
            self.phase.setCurrentIndex(PHASES.index(first["phase"]))
        self.note = QPlainTextEdit(first["note"] or "")
        self.note.setPlaceholderText("Remarque, réserve, observation…")
        lay.addRow("Phase :", self.phase)
        lay.addRow("Note :", self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def save(self):
        phase = PHASES[self.phase.currentIndex()] or None
        note = self.note.toPlainText().strip() or None
        self.ctx.lib.db.set_many(self.ids, phase=phase, note=note)
        self.accept()


# =============================================================================== chantier
class OptionalDate(QWidget):
    def __init__(self, value: str | None):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.chk = QCheckBox()
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd/MM/yyyy")
        if value:
            self.chk.setChecked(True)
            self.date.setDate(QDate.fromString(value[:10], "yyyy-MM-dd"))
        else:
            self.date.setDate(QDate.currentDate())
            self.date.setEnabled(False)
        self.chk.toggled.connect(self.date.setEnabled)
        h.addWidget(self.chk)
        h.addWidget(self.date, 1)

    def value(self):
        return self.date.date().toString("yyyy-MM-dd") if self.chk.isChecked() else None


class ChantierDialog(QDialog):
    FIELDS = ["name", "client", "maitre_ouvrage", "maitre_oeuvre", "address", "city", "ouvrage", "materiaux",
              "reference", "montant", "status"]

    def __init__(self, ctx, chantier_id=None, photo_ids=None, parent=None):
        super().__init__(parent)
        self.ctx, self.cid = ctx, chantier_id
        self.photo_ids = photo_ids or []
        self.setWindowTitle("Fiche chantier")
        self.resize(580, 760)
        db = ctx.lib.db
        c = db.q1("SELECT * FROM chantiers WHERE id=?", (chantier_id,)) if chantier_id else None
        g = lambda k: (c[k] if c and c[k] is not None else "")  # noqa: E731
        lay = QFormLayout(self)
        self.w = {}
        labels = {"name": "Nom du chantier *", "client": "Client", "maitre_ouvrage": "Maître d'ouvrage",
                  "maitre_oeuvre": "Maître d'œuvre", "address": "Adresse", "city": "Commune",
                  "ouvrage": "Ouvrage", "materiaux": "Matériaux", "reference": "Référence / n° d'affaire",
                  "montant": "Montant (book de références)", "status": "Statut"}
        for k in self.FIELDS:
            if k == "ouvrage":
                cb = QComboBox()
                cb.setEditable(True)
                opts = [""] + [l["name"] for cat in ctx.lib.taxonomy.categories() if cat.get("work")
                               for l in cat["labels"]]
                cb.addItems(opts)
                cb.setCurrentText(str(g(k)))
                self.w[k] = cb
            elif k == "status":
                cb = QComboBox()
                cb.setEditable(True)
                cb.addItems(["", "En préparation", "En cours", "Terminé", "Réceptionné"])
                cb.setCurrentText(str(g(k)))
                self.w[k] = cb
            else:
                self.w[k] = QLineEdit(str(g(k)))
            lay.addRow(labels[k] + " :", self.w[k])
        self.start = OptionalDate(g("start_date") or None)
        self.end = OptionalDate(g("end_date") or None)
        lay.addRow("Début :", self.start)
        lay.addRow("Fin :", self.end)
        self.reception = OptionalDate(g("reception_date") or None)
        lay.addRow("Réception :", self.reception)
        self.in_book = QCheckBox("Présenter ce chantier dans le book de références")
        self.in_book.setChecked(not c or c["in_book"] in (None, 1))
        lay.addRow("", self.in_book)
        gps = QHBoxLayout()
        self.lat = QLineEdit("" if not c or c["lat"] is None else f"{c['lat']:.6f}")
        self.lon = QLineEdit("" if not c or c["lon"] is None else f"{c['lon']:.6f}")
        self.lat.setPlaceholderText("latitude")
        self.lon.setPlaceholderText("longitude")
        gps.addWidget(self.lat)
        gps.addWidget(self.lon)
        lay.addRow("Position GPS :", gps)
        from_photo = QPushButton("Prendre la position des photos sélectionnées")
        from_photo.clicked.connect(self.gps_from_photos)
        from_photo.setEnabled(bool(self.photo_ids))
        lay.addRow("", from_photo)
        self.radius = QSpinBox()
        self.radius.setRange(20, 20000)
        self.radius.setSuffix(" m")
        self.radius.setValue(int(c["radius_m"]) if c and c["radius_m"] else 300)
        lay.addRow("Rayon de rattachement :", self.radius)
        frow = QHBoxLayout()
        self.folder = QLineEdit(str(g("folder")))
        self.folder.setPlaceholderText("Dossier dont toutes les photos appartiennent au chantier (facultatif)")
        pick = QPushButton("…")
        pick.clicked.connect(self.pick_folder)
        frow.addWidget(self.folder)
        frow.addWidget(pick)
        lay.addRow("Dossier lié :", frow)
        self.desc = QPlainTextEdit(str(g("description")))
        self.desc.setMaximumHeight(110)
        lay.addRow("Description :", self.desc)
        self.assign_sel = QCheckBox(f"Rattacher aussi les {len(self.photo_ids)} photo(s) sélectionnée(s)")
        self.assign_sel.setVisible(bool(self.photo_ids))
        self.assign_sel.setChecked(bool(self.photo_ids) and not chantier_id)
        lay.addRow("", self.assign_sel)
        hint = QLabel("Les photos prises dans le rayon, pendant la période (± quelques jours), "
                      "ou rangées dans le dossier lié sont rattachées automatiquement.")
        hint.setWordWrap(True)
        hint.setObjectName("understood")
        lay.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def gps_from_photos(self):
        db = self.ctx.lib.db
        marks = ",".join("?" * len(self.photo_ids))
        r = db.q1(f"SELECT AVG(lat), AVG(lon), MIN(taken_at), MAX(taken_at), MIN(place_city) FROM photos "
                  f"WHERE id IN ({marks}) AND lat IS NOT NULL", self.photo_ids)
        if not r or r[0] is None:
            QMessageBox.information(self, "Position", "Aucune des photos sélectionnées n'a de position GPS.")
            return
        self.lat.setText(f"{r[0]:.6f}")
        self.lon.setText(f"{r[1]:.6f}")
        if not self.w["city"].text() and r[4]:
            self.w["city"].setText(r[4])
        if r[2] and not self.start.value():
            self.start.chk.setChecked(True)
            self.start.date.setDate(QDate.fromString(r[2][:10], "yyyy-MM-dd"))
        if r[3] and not self.end.value():
            self.end.chk.setChecked(True)
            self.end.date.setDate(QDate.fromString(r[3][:10], "yyyy-MM-dd"))

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier du chantier", self.folder.text() or str(Path.home()))
        if d:
            self.folder.setText(d)

    def save(self):
        vals = {k: (w.currentText() if isinstance(w, QComboBox) else w.text()).strip() or None
                for k, w in self.w.items()}
        if not vals["name"]:
            QMessageBox.warning(self, "Chantier", "Le nom du chantier est obligatoire.")
            return
        try:
            lat = float(self.lat.text().replace(",", ".")) if self.lat.text().strip() else None
            lon = float(self.lon.text().replace(",", ".")) if self.lon.text().strip() else None
        except ValueError:
            QMessageBox.warning(self, "Chantier", "Coordonnées GPS invalides (ex. 44.124300 et 5.180400).")
            return
        vals.update(lat=lat, lon=lon, radius_m=self.radius.value(), start_date=self.start.value(),
                    end_date=self.end.value(), folder=self.folder.text().strip() or None,
                    reception_date=self.reception.value(), in_book=1 if self.in_book.isChecked() else 0,
                    description=self.desc.toPlainText().strip() or None)
        db = self.ctx.lib.db
        if self.cid:
            cols = ", ".join(f"{k}=?" for k in vals)
            db.x(f"UPDATE chantiers SET {cols} WHERE id=?", (*vals.values(), self.cid))
        else:
            vals["created_at"] = datetime.now().timestamp()
            cols = ", ".join(vals)
            self.cid = db.x(f"INSERT INTO chantiers({cols}) VALUES({','.join('?' * len(vals))})",
                            tuple(vals.values())).lastrowid
        from ..chantiers import auto_assign, set_manual
        if self.assign_sel.isChecked() and self.photo_ids:
            set_manual(self.ctx.lib, self.photo_ids, self.cid)
        auto_assign(self.ctx.lib)
        self.accept()


# =============================================================================== export
class ExportDialog(QDialog):
    def __init__(self, count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Exporter {count} photo(s)")
        lay = QFormLayout(self)
        row = QHBoxLayout()
        self.folder = QLineEdit(str(Path.home() / "Desktop" / "Export PhotoMaster"))
        b = QPushButton("…")
        b.clicked.connect(self.pick)
        row.addWidget(self.folder)
        row.addWidget(b)
        lay.addRow("Dossier :", row)
        self.size = QComboBox()
        self.size.addItems(["Taille d'origine (copie du fichier)", "2560 px (grand)", "1920 px",
                            "1600 px (envoi par mail)", "1024 px (petit)"])
        lay.addRow("Taille :", self.size)
        self.quality = QSpinBox()
        self.quality.setRange(50, 100)
        self.quality.setValue(85)
        self.quality.setSuffix(" %")
        lay.addRow("Qualité JPEG :", self.quality)
        self.rename = QCheckBox("Préfixer les noms par la date (2025-06-12_143000_…)")
        lay.addRow("", self.rename)
        self.annot = QCheckBox("Utiliser les versions annotées (flèches, cotes…) quand elles existent")
        self.annot.setChecked(True)
        lay.addRow("", self.annot)
        self.stamp = QCheckBox("Incruster date, GPS et chantier sur les photos")
        lay.addRow("", self.stamp)
        self.anon = QCheckBox("Flouter les visages et les plaques d'immatriculation (RGPD)")
        lay.addRow("", self.anon)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def pick(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier d'export", self.folder.text())
        if d:
            self.folder.setText(d)

    def values(self):
        sizes = [None, 2560, 1920, 1600, 1024]
        return dict(folder=self.folder.text(), max_side=sizes[self.size.currentIndex()],
                    quality=self.quality.value(), rename_by_date=self.rename.isChecked(),
                    use_annotated=self.annot.isChecked(), stamp=self.stamp.isChecked(), anonymize=self.anon.isChecked())


# =============================================================================== filtres avancés
class AdvancedFilterDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        f = ctx.filter
        self.setWindowTitle("Filtres avancés")
        lay = QFormLayout(self)
        self.d0 = OptionalDate(datetime.fromtimestamp(f.date_from).strftime("%Y-%m-%d") if f.date_from else None)
        self.d1 = OptionalDate(datetime.fromtimestamp(f.date_to).strftime("%Y-%m-%d") if f.date_to else None)
        lay.addRow("Du :", self.d0)
        lay.addRow("Au :", self.d1)
        self.fav = QCheckBox("Favoris uniquement")
        self.fav.setChecked(f.favorite)
        lay.addRow("", self.fav)
        self.rating = QComboBox()
        self.rating.addItems(["Toutes", "★ et plus", "★★ et plus", "★★★ et plus", "★★★★ et plus", "★★★★★"])
        self.rating.setCurrentIndex(f.rating_min)
        lay.addRow("Note :", self.rating)
        db = ctx.lib.db
        self.camera = QComboBox()
        self.camera.addItem("Tous les appareils", None)
        for r in db.q("SELECT camera_model, COUNT(*) n FROM photos WHERE camera_model IS NOT NULL GROUP BY 1 ORDER BY n DESC"):
            self.camera.addItem(f"{r[0]} ({r[1]})", r[0])
        if f.camera:
            self.camera.setCurrentIndex(max(0, self.camera.findData(f.camera)))
        lay.addRow("Appareil :", self.camera)
        self.color = QComboBox()
        self.color.addItem("Toutes", None)
        for c in COLOR_NAMES:
            self.color.addItem(c, c)
        if f.color:
            self.color.setCurrentIndex(self.color.findData(f.color))
        lay.addRow("Couleur dominante :", self.color)
        self.quality = QComboBox()
        for k, v in [(None, "Toutes"), ("blur", "Floues"), ("dark", "Trop sombres"), ("bright", "Surexposées")]:
            self.quality.addItem(v, k)
        if f.quality:
            self.quality.setCurrentIndex(self.quality.findData(f.quality))
        lay.addRow("Qualité :", self.quality)
        self.phase = QComboBox()
        self.phase.addItem("Toutes", None)
        for p in PHASES[1:]:
            self.phase.addItem(p, p)
        if f.phase:
            self.phase.setCurrentIndex(self.phase.findData(f.phase))
        lay.addRow("Phase de chantier :", self.phase)
        self.media = QComboBox()
        for k, v in [(None, "Photos et vidéos"), ("photo", "Photos seulement"), ("video", "Vidéos seulement"),
                     ("drone", "Photos de drone")]:
            self.media.addItem(v, k)
        self.media.setCurrentIndex(max(0, self.media.findData(f.media)))
        lay.addRow("Type :", self.media)
        self.annotated = QCheckBox("Seulement les photos annotées")
        self.annotated.setChecked(f.annotated)
        lay.addRow("", self.annotated)
        self.has_reserve = QCheckBox("Seulement les photos liées à une réserve")
        self.has_reserve.setChecked(f.has_reserve)
        lay.addRow("", self.has_reserve)
        self.view = QComboBox()
        for k, v in [("all", "Toutes"), ("inbox", "À trier (boîte de réception)"), ("recent", "Ajoutées récemment"),
                     ("nodate", "Sans date fiable"),
                     ("nogps", "Sans position GPS"), ("nochantier", "Sans chantier"),
                     ("rejected", "Corbeille"), ("missing", "Introuvables")]:
            self.view.addItem(v, k)
        self.view.setCurrentIndex(max(0, self.view.findData(f.view)))
        lay.addRow("Afficher :", self.view)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Reset)
        bb.accepted.connect(self.apply)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.Reset).setText("Tout effacer")
        bb.button(QDialogButtonBox.Reset).clicked.connect(lambda: (ctx.clear_filter(), self.reject()))
        lay.addRow(bb)

    def apply(self):
        f = self.ctx.filter.copy()
        d0, d1 = self.d0.value(), self.d1.value()
        f.date_from = datetime.fromisoformat(d0).timestamp() if d0 else None
        f.date_to = (datetime.fromisoformat(d1).timestamp() + 86399) if d1 else None
        f.favorite = self.fav.isChecked()
        f.rating_min = self.rating.currentIndex()
        f.camera = self.camera.currentData()
        f.color = self.color.currentData()
        f.quality = self.quality.currentData()
        f.phase = self.phase.currentData()
        f.view = self.view.currentData()
        f.media = self.media.currentData()
        f.annotated = self.annotated.isChecked()
        f.has_reserve = self.has_reserve.isChecked()
        self.ctx.set_filter(f)
        self.accept()


# =============================================================================== lieux personnalisés
class LieuxWidget(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lab = QLabel("Donnez un nom à un endroit (maison, club, site…) : les photos prises dans le rayon "
                     "recevront ce nom de lieu et pourront être retrouvées par la recherche.")
        lab.setWordWrap(True)
        lay.addWidget(lab)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Nom", "Latitude", "Longitude", "Rayon (m)"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        for txt, fn in (("Ajouter", self.add), ("Supprimer", self.delete), ("Enregistrer", self.save)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.load()

    def load(self):
        rows = self.ctx.lib.db.q("SELECT * FROM lieux ORDER BY name")
        self.table.setRowCount(0)
        for r in rows:
            self._row(r["id"], r["name"], r["lat"], r["lon"], r["radius_m"])

    def _row(self, rid, name, lat, lon, radius):
        i = self.table.rowCount()
        self.table.insertRow(i)
        for j, v in enumerate([name, lat, lon, radius]):
            it = QTableWidgetItem("" if v is None else str(v))
            if j == 0:
                it.setData(Qt.UserRole, rid)
            self.table.setItem(i, j, it)

    def add(self):
        self._row(None, "Nouveau lieu", "", "", 1000)

    def delete(self):
        i = self.table.currentRow()
        if i >= 0:
            rid = self.table.item(i, 0).data(Qt.UserRole)
            if rid:
                self.ctx.lib.db.x("DELETE FROM lieux WHERE id=?", (rid,))
            self.table.removeRow(i)

    def save(self):
        db = self.ctx.lib.db
        for i in range(self.table.rowCount()):
            try:
                name = self.table.item(i, 0).text().strip()
                lat = float(self.table.item(i, 1).text().replace(",", "."))
                lon = float(self.table.item(i, 2).text().replace(",", "."))
                rad = float(self.table.item(i, 3).text().replace(",", ".") or 1000)
            except (ValueError, AttributeError):
                QMessageBox.warning(self, "Lieux", f"Ligne {i + 1} : coordonnées invalides.")
                return
            rid = self.table.item(i, 0).data(Qt.UserRole)
            if rid:
                db.x("UPDATE lieux SET name=?, lat=?, lon=?, radius_m=? WHERE id=?", (name, lat, lon, rad, rid))
            else:
                rid = db.x("INSERT INTO lieux(name, lat, lon, radius_m) VALUES(?,?,?,?)", (name, lat, lon, rad)).lastrowid
                self.table.item(i, 0).setData(Qt.UserRole, rid)
        # mise à jour des noms de lieux des photos
        from ..geo import nearest_poi
        custom = self.ctx.lib.custom_places()
        upd = [(nearest_poi(r["lat"], r["lon"], custom), r["id"])
               for r in db.q("SELECT id, lat, lon FROM photos WHERE lat IS NOT NULL")]
        db.xm("UPDATE photos SET place_poi=? WHERE id=?", upd)
        QMessageBox.information(self, "Lieux", "Lieux enregistrés et photos mises à jour.")
        self.ctx.notify_data()


# =============================================================================== taxonomie
class TaxonomyWidget(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.tax = ctx.lib.taxonomy
        self.changed = False
        lay = QVBoxLayout(self)
        lab = QLabel("Catégories et étiquettes reconnues automatiquement. La « description pour l'IA » "
                     "décrit ce qu'on voit sur la photo (plusieurs descriptions séparées par « ; »). "
                     "Les mots-clés servent à la recherche en phrase.")
        lab.setWordWrap(True)
        lay.addWidget(lab)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Catégorie / étiquette", "Description pour l'IA", "Mots-clés"])
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        lay.addWidget(self.tree)
        row = QHBoxLayout()
        for txt, fn in (("Nouvelle catégorie", self.add_cat), ("Nouvelle étiquette", self.add_label),
                        ("Modifier", self.edit), ("Supprimer", self.delete), ("Valeurs d'origine", self.reset)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.load()

    def load(self):
        self.tree.clear()
        for cat in self.tax.categories():
            top = QTreeWidgetItem([f"{cat.get('icon', '')} {cat['category']}".strip(), "",
                                   ", ".join(cat.get("keywords", []))])
            top.setData(0, Qt.UserRole, ("cat", cat["category"]))
            for lab in cat["labels"]:
                it = QTreeWidgetItem([lab["name"], " ; ".join(lab["prompts"]), ", ".join(lab["keywords"])])
                it.setData(0, Qt.UserRole, ("label", lab["name"]))
                top.addChild(it)
            self.tree.addTopLevelItem(top)
            top.setExpanded(False)

    def _current(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.UserRole) if it else None

    def add_cat(self):
        name, ok = QInputDialog.getText(self, "Nouvelle catégorie", "Nom :")
        if ok and name.strip():
            work = ask_yes_no(self, "Catégorie", "Est-ce une catégorie de travaux (chantier) ?")
            try:
                self.tax.add_category(name.strip(), work)
            except ValueError as e:
                QMessageBox.warning(self, "Catégorie", str(e))
            self.changed = True
            self.load()

    def _label_form(self, title, name="", prompts="", keywords=""):
        d = QDialog(self)
        d.setWindowTitle(title)
        f = QFormLayout(d)
        n, p, k = QLineEdit(name), QLineEdit(prompts), QLineEdit(keywords)
        p.setPlaceholderText("ex. un escalier en bois extérieur ; des marches en bois")
        k.setPlaceholderText("ex. escalier, marche")
        f.addRow("Nom :", n)
        f.addRow("Description pour l'IA :", p)
        f.addRow("Mots-clés :", k)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        d.resize(520, 150)
        if d.exec() != QDialog.Accepted or not n.text().strip():
            return None
        return (n.text().strip(), [x.strip() for x in p.text().split(";") if x.strip()],
                [x.strip() for x in k.text().split(",") if x.strip()])

    def add_label(self):
        cur = self._current()
        cats = [c["category"] for c in self.tax.categories()]
        if cur and cur[0] == "cat":
            cat = cur[1]
        elif cur:
            cat = self.tax.category_of(cur[1])
        else:
            cat, ok = QInputDialog.getItem(self, "Catégorie", "Dans quelle catégorie ?", cats, 0, False)
            if not ok:
                return
        res = self._label_form(f"Nouvelle étiquette — {cat}")
        if res:
            try:
                self.tax.add_label(cat, *res)
            except ValueError as e:
                QMessageBox.warning(self, "Étiquette", str(e))
            self.changed = True
            self.load()

    def edit(self):
        cur = self._current()
        if not cur or cur[0] != "label":
            return
        lab = next(l for _, l in self.tax.labels() if l["name"] == cur[1])
        res = self._label_form("Modifier l'étiquette", lab["name"], " ; ".join(lab["prompts"]), ", ".join(lab["keywords"]))
        if res:
            self.tax.update_label(cur[1], *res)
            if res[0] != cur[1]:
                self.ctx.lib.db.x("UPDATE tags SET name=? WHERE name=?", (res[0], cur[1]))
            self.changed = True
            self.load()

    def delete(self):
        cur = self._current()
        if not cur:
            return
        if not ask_yes_no(self, "Supprimer", f"Supprimer « {cur[1]} » ?"):
            return
        if cur[0] == "cat":
            self.tax.remove_category(cur[1])
        else:
            self.tax.remove_label(cur[1])
        self.changed = True
        self.load()

    def reset(self):
        if ask_yes_no(self, "Catégories", "Revenir aux catégories d'origine ?"):
            self.tax.reset()
            self.changed = True
            self.load()


# =============================================================================== réglages
class SettingsDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Réglages")
        self.resize(1120, 660)
        self.needs_rescan = False
        self.needs_retag = False
        lib, app = ctx.lib, ctx.app_settings
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.setUsesScrollButtons(True)
        tabs.tabBar().setExpanding(False)
        tabs.setDocumentMode(True)
        lay.addWidget(tabs)

        # --- dossiers
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel(f"Dossiers surveillés par la bibliothèque « {lib.name} » "
                           "(disque interne, disque externe, NAS…). Les photos ne sont jamais déplacées."))
        self.folders = QListWidget()
        self.folders.addItems(lib.folders())
        v.addWidget(self.folders)
        row = QHBoxLayout()
        b1, b2 = QPushButton("Ajouter un dossier…"), QPushButton("Retirer")
        b1.clicked.connect(self.add_folder)
        b2.clicked.connect(self.remove_folder)
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch()
        v.addLayout(row)
        rs = QHBoxLayout()
        rs.addWidget(QLabel("Vérifier les nouveaux fichiers toutes les"))
        self.rescan = QSpinBox()
        self.rescan.setRange(0, 1440)
        self.rescan.setSuffix(" min")
        self.rescan.setSpecialValueText("jamais")
        self.rescan.setValue(int(app.get("rescan_minutes", 15)))
        rs.addWidget(self.rescan)
        rs.addStretch()
        v.addLayout(rs)
        tabs.addTab(w, "Dossiers")

        # --- analyse
        w = QWidget()
        f = QFormLayout(w)
        from ..ai.clip_engine import ClipEngine
        from ..ai.faces import FaceEngine
        eng = ClipEngine.get()
        state = ("installée" if eng.installed() else "NON installée (voir le guide d'installation)")
        if eng.error:
            state += f" — erreur : {eng.error[:120]}"
        self.ai_content = QCheckBox(f"Reconnaissance du contenu et recherche par le sens (IA : {state})")
        self.ai_content.setChecked(lib.settings.get("ai_content", True))
        self.ai_faces = QCheckBox("Reconnaissance des visages" +
                                  ("" if FaceEngine.get().available() else " (modèles indisponibles)"))
        self.ai_faces.setChecked(lib.settings.get("ai_faces", True))
        self.ai_desc = QCheckBox("Rédiger une description en phrase pour chaque photo")
        self.ai_desc.setChecked(lib.settings.get("ai_description", False))
        f.addRow(self.ai_content)
        f.addRow(self.ai_faces)
        f.addRow(self.ai_desc)
        self.spins = {}

        def dspin(key, lo, hi, step, dec, label, suffix=""):
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setSingleStep(step)
            s.setDecimals(dec)
            s.setValue(float(lib.settings.get(key)))
            if suffix:
                s.setSuffix(suffix)
            self.spins[key] = s
            f.addRow(label, s)

        dspin("tag_threshold", 0.02, 0.9, 0.01, 2, "Exigence des étiquettes auto (plus haut = moins d'étiquettes) :")
        dspin("search_threshold", 0.10, 0.40, 0.01, 2, "Exigence de la recherche par le sens :")
        dspin("similar_threshold", 0.50, 0.99, 0.01, 2, "Seuil « photos similaires » :")
        dspin("dup_phash_distance", 0, 20, 1, 0, "Sensibilité quasi-doublons (0 = identiques, 12 = large) :")
        dspin("dup_clip_similarity", 0.85, 0.999, 0.005, 3, "Quasi-doublons par l'IA (similarité mini) :")
        dspin("blur_threshold", 5, 500, 5, 0, "Seuil de flou (plus haut = plus de photos jugées floues) :")
        dspin("dark_threshold", 5, 120, 1, 0, "Seuil « trop sombre » (luminosité 0–255) :")
        dspin("bright_threshold", 150, 250, 1, 0, "Seuil « surexposée » (luminosité 0–255) :")
        dspin("face_match", 0.30, 0.70, 0.01, 2, "Rattachement d'un visage à une personne :")
        dspin("chantier_date_margin_days", 0, 60, 1, 0, "Marge autour des dates de chantier :", " j")
        from ..ocr import OcrEngine
        self.ocr_mode = QComboBox()
        for k, v2 in [("documents", "Documents seulement (bons, étiquettes, panneaux) — recommandé"),
                      ("all", "Toutes les photos (plus lent)"), ("off", "Désactivée")]:
            self.ocr_mode.addItem(v2, k)
        self.ocr_mode.setCurrentIndex(max(0, self.ocr_mode.findData(lib.settings.get("ocr_mode", "documents"))))
        f.addRow("Lecture du texte (OCR" + ("" if OcrEngine.get().available() else ", module absent") + ") :",
                 self.ocr_mode)
        self.geo_nb = QCheckBox("Positionner les photos sans GPS d'après les photos voisines dans le temps")
        self.geo_nb.setChecked(lib.settings.get("geo_neighbors", True))
        f.addRow(self.geo_nb)
        dspin("geo_neighbor_minutes", 1, 240, 1, 0, "… écart maximal :", " min")
        dspin("burst_seconds", 1, 30, 1, 0, "Rafale : photos prises à moins de", " s")
        self.xmp_mode = QComboBox()
        for k, v2 in [("off", "Ne rien écrire"), ("sidecar", "Fichiers annexes .xmp (originaux intacts) — recommandé"),
                      ("embed", "Dans les JPEG (visible dans l'Explorateur / le Finder)")]:
            self.xmp_mode.addItem(v2, k)
        self.xmp_mode.setCurrentIndex(max(0, self.xmp_mode.findData(lib.settings.get("xmp_mode", "off"))))
        f.addRow("Métadonnées XMP (Outils ▸ Écrire) :", self.xmp_mode)
        from ..voice import Transcriber
        self.voice_auto = QCheckBox("Importer les mémos vocaux trouvés dans les dossiers surveillés (transcription : "
                                    + ("installée" if Transcriber.installed() else "module non installé") + ")")
        self.voice_auto.setChecked(lib.settings.get("voice_from_folders", True))
        f.addRow(self.voice_auto)
        dspin("voice_minutes", 1, 120, 1, 0, "Rattacher un mémo à la photo prise à moins de", " min")
        tabs.addTab(w, "Analyse et sensibilité")

        # --- catégories
        self.tax_widget = TaxonomyWidget(ctx)
        tabs.addTab(self.tax_widget, "Catégories")

        # --- lieux
        tabs.addTab(LieuxWidget(ctx), "Lieux personnalisés")

        # --- apparence
        w = QWidget()
        f = QFormLayout(w)
        self.theme = QComboBox()
        for k, v2 in [("system", "Comme le système"), ("light", "Clair"), ("dark", "Sombre")]:
            self.theme.addItem(v2, k)
        self.theme.setCurrentIndex(self.theme.findData(app.get("theme", "system")))
        f.addRow("Thème :", self.theme)
        self.slide = QSpinBox()
        self.slide.setRange(1, 60)
        self.slide.setSuffix(" s")
        self.slide.setValue(int(app.get("slideshow_seconds", 4)))
        f.addRow("Durée du diaporama :", self.slide)
        tabs.addTab(w, "Apparence")

        # --- rapports / entreprise
        w = QWidget()
        f = QFormLayout(w)
        f.addRow(QLabel("Ces informations apparaissent en tête de tous les rapports PDF, du book et des galeries."))
        self.comp = {}
        for k, lab in (("company_name", "Entreprise / service"), ("company_address", "Adresse"),
                       ("company_contact", "Téléphone, e-mail"), ("report_author", "Auteur des rapports")):
            e = QLineEdit(app.get(k) or "")
            self.comp[k] = e
            f.addRow(lab + " :", e)
        row = QHBoxLayout()
        self.logo = QLineEdit(app.get("company_logo") or "")
        b = QPushButton("Choisir…")
        b.clicked.connect(lambda: self.logo.setText(QFileDialog.getOpenFileName(
            self, "Logo", str(Path.home()), "Images (*.png *.jpg *.jpeg)")[0] or self.logo.text()))
        row.addWidget(self.logo)
        row.addWidget(b)
        f.addRow("Logo :", row)
        self.color = QLineEdit(app.get("report_color") or "#1f4e3d")
        f.addRow("Couleur (#RRVVBB) :", self.color)
        from ..chantiers import MAP_SOURCE_LABELS
        self.map_src = QComboBox()
        for k, lab in MAP_SOURCE_LABELS.items():
            self.map_src.addItem(lab, k)
        self.map_src.setCurrentIndex(max(0, self.map_src.findData(app.get("map_source", "ign_ortho"))))
        f.addRow("Plan de situation des rapports :", self.map_src)
        self.map_cad = QCheckBox("Ajouter le cadastre (parcelles) sur le plan de situation")
        self.map_cad.setChecked(bool(app.get("map_cadastre", True)))
        f.addRow("", self.map_cad)
        tabs.addTab(w, "Rapports et entreprise")

        # --- photos obligatoires (modèles)
        tabs.addTab(ChecklistTemplatesWidget(ctx), "Photos obligatoires")

        # --- sauvegarde
        from .v3_dialogs import BackupWidget
        self.backup_w = BackupWidget(ctx)
        tabs.addTab(self.backup_w, "Sauvegarde")

        # --- v3.1
        from .v31_dialogs import ComputerAITab, ProfilesTab, SpeciesTab, UpdatesTab
        self.v31_tabs = [(ComputerAITab(ctx), "Ordinateur et IA"), (SpeciesTab(ctx), "Espèces"),
                         (ProfilesTab(ctx), "Profils"), (UpdatesTab(ctx), "Mises à jour")]
        for wdg, title in self.v31_tabs:
            tabs.addTab(wdg, title)

        # --- automatisations
        w = QWidget()
        v = QVBoxLayout(w)
        lab = QLabel("Règles appliquées après chaque analyse : « toute photo qui correspond à une recherche → action ». "
                     "Pour en créer une : faites la recherche ou choisissez les filtres dans l'onglet Photos, puis "
                     "bouton « ☆ Enregistrer ▾ ▸ Créer une règle ». Une règle ne supprime jamais rien.")
        lab.setWordWrap(True)
        v.addWidget(lab)
        self.rules_auto = QCheckBox("Appliquer les règles automatiquement après chaque analyse")
        self.rules_auto.setChecked(lib.settings.get("rules_auto", True))
        v.addWidget(self.rules_auto)
        self.rules = QListWidget()
        v.addWidget(self.rules)
        row = QHBoxLayout()
        for txt, fn in (("Activer / désactiver", self.toggle_rule), ("Appliquer maintenant", self.run_rules),
                        ("Supprimer", self.delete_rule)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        tabs.addTab(w, "Automatisations")
        self.load_rules()

        # --- bibliothèques & sauvegarde
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Bibliothèques")
        gv = QVBoxLayout(g)
        self.libs = QListWidget()
        for l in app["libraries"]:
            self.libs.addItem(f"{l['name']}  —  {l['path']}")
        gv.addWidget(self.libs)
        nb = QPushButton("Nouvelle bibliothèque…")
        nb.clicked.connect(self.new_library)
        gv.addWidget(nb)
        ob = QPushButton("Ouvrir une bibliothèque existante ou partagée (NAS)…")
        ob.clicked.connect(self.open_shared)
        gv.addWidget(ob)
        v.addWidget(g)
        g2 = QGroupBox("Sauvegarde de la bibliothèque actuelle (noms, étiquettes, chantiers, albums…)")
        h = QHBoxLayout(g2)
        b1, b2 = QPushButton("Sauvegarder…"), QPushButton("Restaurer…")
        b1.clicked.connect(self.backup)
        b2.clicked.connect(self.restore)
        h.addWidget(b1)
        h.addWidget(b2)
        h.addStretch()
        v.addWidget(g2)
        v.addStretch()
        tabs.addTab(w, "Bibliothèques et sauvegarde")

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def load_rules(self):
        from ..rules import describe
        self.rules.clear()
        for r in self.ctx.lib.db.q("SELECT * FROM rules ORDER BY id"):
            last = f" — dernière fois : {r['last_count']} photo(s)" if r["last_run"] else ""
            it = QListWidgetItem(("✅ " if r["enabled"] else "⏸ ") + f"{r['name']} : {describe(r)}{last}")
            it.setData(Qt.UserRole, r["id"])
            self.rules.addItem(it)

    def _rule_id(self):
        it = self.rules.currentItem()
        return it.data(Qt.UserRole) if it else None

    def toggle_rule(self):
        rid = self._rule_id()
        if rid:
            self.ctx.lib.db.x("UPDATE rules SET enabled=1-enabled WHERE id=?", (rid,))
            self.load_rules()

    def delete_rule(self):
        rid = self._rule_id()
        if rid and ask_yes_no(self, "Règle", "Supprimer cette règle ?"):
            self.ctx.lib.db.x("DELETE FROM rules WHERE id=?", (rid,))
            self.load_rules()

    def run_rules(self):
        from ..rules import run_all
        n = run_all(self.ctx.lib)
        self.load_rules()
        QMessageBox.information(self, "Automatisations", f"{n} modification(s) appliquée(s).")
        self.ctx.notify_data()

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de photos", str(Path.home()))
        if d:
            self.ctx.lib.add_folder(d)
            self.folders.addItem(str(Path(d)))
            self.needs_rescan = True

    def remove_folder(self):
        it = self.folders.currentItem()
        if not it:
            return
        if ask_yes_no(self, "Retirer le dossier",
                      f"Retirer « {it.text()} » de la bibliothèque ?\n\nLes fichiers ne sont pas supprimés ; "
                      "seules les informations de PhotoMaster (étiquettes, notes…) les concernant sont oubliées."):
            self.ctx.lib.remove_folder(it.text())
            self.folders.takeItem(self.folders.row(it))
            self.needs_rescan = True

    def new_library(self):
        name, ok = QInputDialog.getText(self, "Nouvelle bibliothèque", "Nom :")
        if not ok or not name.strip():
            return
        kind, ok = QInputDialog.getItem(self, "Type", "Type de bibliothèque :", ["famille", "chantier"], 0, False)
        if not ok:
            return
        try:
            e = self.ctx.app_settings.add_library(name.strip(), kind)
            self.libs.addItem(f"{e['name']}  —  {e['path']}")
            self.new_lib_created = e["name"]
        except ValueError as e:
            QMessageBox.warning(self, "Bibliothèque", str(e))

    def open_shared(self):
        from .v3_dialogs import SharedLibraryDialog
        d = SharedLibraryDialog(self.ctx, self)
        if d.exec():
            e = self.ctx.app_settings.library_entry(d.lib_name)
            self.libs.addItem(f"{e['name']}  —  {e['path']}" + ("  (partagée)" if e.get("shared") else ""))
            self.new_lib_created = d.lib_name

    def backup(self):
        from ..export import backup
        dest, _ = QFileDialog.getSaveFileName(self, "Sauvegarde", str(Path.home() / f"PhotoMaster_{self.ctx.lib.name}_"
                                                                      f"{datetime.now():%Y-%m-%d}.zip"), "Archive (*.zip)")
        if dest:
            backup(self.ctx.lib, dest)
            QMessageBox.information(self, "Sauvegarde", f"Sauvegarde enregistrée :\n{dest}")

    def restore(self):
        from ..export import restore
        src, _ = QFileDialog.getOpenFileName(self, "Restaurer une sauvegarde", str(Path.home()), "Archive (*.zip)")
        if not src:
            return
        if not ask_yes_no(self, "Restaurer", "La base actuelle de cette bibliothèque sera remplacée. Continuer ?"):
            return
        lib = self.ctx.lib
        name = lib.name
        lib.close()
        try:
            restore(lib.dir, src)
        except Exception as e:
            QMessageBox.critical(self, "Restaurer", str(e))
        self.ctx.open_library(name)
        self.needs_rescan = True
        QMessageBox.information(self, "Restaurer", "Sauvegarde restaurée. Les miniatures vont être recréées.")

    def save(self):
        lib, app = self.ctx.lib, self.ctx.app_settings
        before = (lib.settings.get("ai_content"), lib.settings.get("ai_faces"), lib.settings.get("tag_threshold"))
        lib.settings.data["ai_content"] = self.ai_content.isChecked()
        lib.settings.data["ai_faces"] = self.ai_faces.isChecked()
        if self.ai_desc.isChecked() != lib.settings.get("ai_description"):
            lib.db.x("UPDATE photos SET description=NULL")
        lib.settings.data["ai_description"] = self.ai_desc.isChecked()
        for k, s in self.spins.items():
            val = s.value()
            lib.settings.data[k] = int(val) if k in ("dup_phash_distance", "chantier_date_margin_days",
                                                     "geo_neighbor_minutes", "burst_seconds", "voice_minutes") else val
        lib.settings.save()
        after = (lib.settings.get("ai_content"), lib.settings.get("ai_faces"), lib.settings.get("tag_threshold"))
        if before != after:
            self.needs_rescan = True
        if before[2] != after[2] or self.tax_widget.changed:
            self.needs_retag = True
        lib.settings.data["ocr_mode"] = self.ocr_mode.currentData()
        lib.settings.data["geo_neighbors"] = self.geo_nb.isChecked()
        lib.settings.data["xmp_mode"] = self.xmp_mode.currentData()
        lib.settings.data["rules_auto"] = self.rules_auto.isChecked()
        lib.settings.save()
        for k, e in self.comp.items():
            app.data[k] = e.text().strip()
        app.data["company_logo"] = self.logo.text().strip()
        app.data["map_source"] = self.map_src.currentData()
        app.data["map_cadastre"] = self.map_cad.isChecked()
        app.data.update(self.backup_w.values())
        lib.settings.data["voice_from_folders"] = self.voice_auto.isChecked()
        lib.settings.save()
        app.data["report_color"] = self.color.text().strip() or "#1f4e3d"
        app.data["rescan_minutes"] = self.rescan.value()
        app.data["theme"] = self.theme.currentData()
        app.data["slideshow_seconds"] = self.slide.value()
        for wdg, _t in self.v31_tabs:
            app.data.update(wdg.values())
        app.save()
        self.accept()


class ChecklistTemplatesWidget(QWidget):
    """Modèles de photos obligatoires : une ligne par étape « Phase ; Étape ; Étiquette auto ; Conseil »."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        from .. import checklists
        self.ctx = ctx
        self.data = checklists.templates(ctx.lib)
        v = QVBoxLayout(self)
        lab = QLabel("Une ligne par photo à prendre : Phase ; Étape ; Étiquette automatique (facultatif) ; Conseil "
                     "(facultatif). Le modèle est proposé automatiquement d'après l'ouvrage du chantier.")
        lab.setWordWrap(True)
        v.addWidget(lab)
        row = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.addItems(list(self.data))
        self.combo.currentTextChanged.connect(self.load)
        row.addWidget(self.combo, 1)
        for txt, fn in (("Nouveau modèle…", self.new), ("Supprimer", self.delete), ("Enregistrer", self.save)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.edit = QPlainTextEdit()
        v.addWidget(self.edit)
        self.load(self.combo.currentText())

    def load(self, name):
        lines = []
        for it in self.data.get(name, []):
            title, phase, tag, hint = (list(it) + [None, None, None, ""])[:4]
            lines.append(" ; ".join([phase or "", title or "", tag or "", hint or ""]).rstrip(" ;"))
        self.edit.setPlainText("\n".join(lines))

    def save(self):
        from .. import checklists
        items = []
        for line in self.edit.toPlainText().splitlines():
            parts = [x.strip() for x in line.split(";")] + ["", "", "", ""]
            if parts[1]:
                items.append([parts[1], parts[0] or None, parts[2] or None, parts[3]])
        self.data[self.combo.currentText()] = items
        checklists.save_templates(self.ctx.lib, self.data)
        QMessageBox.information(self, "Photos obligatoires", "Modèle enregistré.")

    def new(self):
        name, ok = QInputDialog.getText(self, "Nouveau modèle", "Nom (ex. « Noue d'infiltration ») :")
        if ok and name.strip() and name.strip() not in self.data:
            self.data[name.strip()] = [["Avant travaux", "Avant", None, ""], ["Ouvrage terminé", "Après", None, ""]]
            self.combo.addItem(name.strip())
            self.combo.setCurrentText(name.strip())

    def delete(self):
        from .. import checklists
        name = self.combo.currentText()
        if name and ask_yes_no(self, "Supprimer", f"Supprimer le modèle « {name} » ?"):
            self.data.pop(name, None)
            checklists.save_templates(self.ctx.lib, self.data)
            self.combo.removeItem(self.combo.currentIndex())
