"""Onglet Chantiers : fiches, photos, frise, plans, réserves, rapports, book de références."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFileDialog
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QMenu, QMessageBox, QPushButton,
                               QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from .. import reserves
from ..chantiers import auto_assign
from .dialogs import ChantierDialog, ask_yes_no
from .photo_grid import PhotoGrid
from .plans_view import PlansWidget
from .report_dialogs import BookDialog, GalleryDialog, ReportDialog
from .reserves_view import ReservesWidget
from .timeline_view import TimelineWidget
from .journal_view import JournalWidget
from .checklist_view import ChecklistWidget
from .. import checklists


class ChantiersView(QWidget):
    show_photos = Signal()
    open_photo = Signal(int, list)
    show_on_map = Signal(float, float)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        t = QLabel("Chantiers")
        t.setObjectName("h2")
        top.addWidget(t)
        top.addStretch()
        for txt, fn, prim in (("＋ Nouveau chantier", self.new, True), ("Modifier", self.edit, False),
                              ("Voir dans Photos", self.view_photos, False), ("🛰️ Vue satellite", self.satellite, False),
                              ("📄 Rapport PDF…", lambda: self.report("visite"), True)):
            b = QPushButton(txt)
            if prim:
                b.setObjectName("primary")
            b.clicked.connect(fn)
            top.addWidget(b)
        more = QToolButton()
        more.setText("Plus ▾")
        more.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(more)
        m.addAction("PV de réception avec réserves…", lambda: self.report("reception"))
        m.addAction("Dossier photo de fin de chantier…", lambda: self.report("doe"))
        m.addAction("Book de références (plusieurs chantiers)…", lambda: BookDialog(self.ctx, self).exec())
        m.addAction("Galerie web à envoyer…", self.gallery)
        m.addSeparator()
        m.addAction("📝 Compte rendu rédigé automatiquement…", self.compte_rendu)
        m.addAction("📓 Journal de chantier PDF…", lambda: (self.tabs.setCurrentWidget(self.journal), self.journal.pdf()))
        m.addAction("🎞 Timelapse du chantier…", self.timelapse)
        m.addAction("📤 Envoyer vers un autre logiciel (dossier chantier, 3D)…", self.bridge)
        m.addAction("📥 Importer une fiche chantier (JSON)…", self.import_json)
        m.addAction("🔄 Synchroniser avec la base commune (Roseau Gestion, PhytoQuant…)", self.synchro_base)
        m.addSeparator()
        m.addAction("⏱ Importer le pointage des heures…", self.import_pointage)
        m.addAction("📊 Liste des photos du chantier (Excel / CSV)…", self.excel)
        m.addAction("📊 Récapitulatif de tous les chantiers (Excel / CSV)…", self.excel_recap)
        m.addAction("💻 Exporter pour la page Claude (consultation)…", self.claude_export)
        m.addSeparator()
        m.addAction("Réattribuer automatiquement les photos", self.reassign)
        m.addAction("Supprimer le chantier", self.delete)
        more.setMenu(m)
        top.addWidget(more)
        v.addLayout(top)

        split = QSplitter(Qt.Vertical)
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(["Chantier", "Client", "Commune", "Ouvrage", "Début", "Fin", "Statut",
                                              "Photos", "Réserves", "Photos oblig."])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.itemSelectionChanged.connect(self.load_detail)
        self.table.itemDoubleClicked.connect(lambda *_: self.edit())
        split.addWidget(self.table)

        self.tabs = QTabWidget()
        # photos
        w = QWidget()
        wv = QVBoxLayout(w)
        wv.setContentsMargins(0, 0, 0, 0)
        self.sub = QLabel()
        wv.addWidget(self.sub)
        self.grid = PhotoGrid(ctx)
        self.grid.open_photo.connect(lambda pid: self.open_photo.emit(pid, self.grid.model_.ids))
        self.grid.context_menu.connect(self._grid_menu)
        wv.addWidget(self.grid)
        self.tabs.addTab(w, "Photos")
        self.timeline = TimelineWidget(ctx)
        self.timeline.open_photo.connect(self.open_photo)
        self.tabs.addTab(self.timeline, "Frise avant / pendant / après")
        self.plans = PlansWidget(ctx)
        self.plans.open_photo.connect(self.open_photo)
        self.plans.changed.connect(lambda: self.reserves.refresh())
        self.tabs.addTab(self.plans, "Plans")
        self.checklist = ChecklistWidget(ctx)
        self.checklist.open_photo.connect(self.open_photo)
        self.checklist.changed.connect(lambda: self._changed(keep_detail=True))
        self.tabs.addTab(self.checklist, "Photos obligatoires")
        self.journal = JournalWidget(ctx)
        self.journal.open_photo.connect(self.open_photo)
        self.tabs.addTab(self.journal, "Journal")
        self.reserves = ReservesWidget(ctx)
        self.reserves.changed.connect(self._reserves_changed)
        self.reserves.place_on_plan.connect(self._place_reserve)
        self.reserves.reception_pdf.connect(lambda: self.report("reception"))
        self.tabs.addTab(self.reserves, "Réserves")
        split.addWidget(self.tabs)
        split.setSizes([230, 560])
        v.addWidget(split)
        self.actions_ = None       # PhotoActions injectées par la fenêtre principale

    # ------------------------------------------------------------------ liste
    def refresh(self):
        if not self.ctx.lib:
            return
        cur = self.current_id()
        db = self.ctx.lib.db
        rows = db.q("""SELECT c.*, (SELECT COUNT(*) FROM photos p WHERE p.chantier_id=c.id AND p.missing=0
                       AND p.is_rejected=0) n FROM chantiers c ORDER BY c.created_at DESC""")
        self.table.setSortingEnabled(False)
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        sel_row = None
        for r in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            n_res, n_open = reserves.summary(self.ctx.lib, r["id"])
            vals = [r["name"], r["client"], r["city"], r["ouvrage"], r["start_date"], r["end_date"], r["status"]]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val or "")
                if j == 0:
                    it.setData(Qt.UserRole, r["id"])
                self.table.setItem(i, j, it)
            n = QTableWidgetItem()
            n.setData(Qt.DisplayRole, r["n"])
            self.table.setItem(i, 7, n)
            self.table.setItem(i, 8, QTableWidgetItem(f"{n_open} ouverte(s) / {n_res}" if n_res else ""))
            done, total = checklists.completion(self.ctx.lib, r["id"])
            ck = QTableWidgetItem(f"{done}/{total}" if total else "")
            if total:
                from PySide6.QtGui import QColor
                ck.setForeground(QColor("#2e7d32") if done == total else QColor("#e65100"))
            self.table.setItem(i, 9, ck)
            if r["id"] == cur:
                sel_row = i
        self.table.setSortingEnabled(True)
        self.table.blockSignals(False)
        if sel_row is not None:
            self.table.selectRow(sel_row)
        elif self.table.rowCount():
            self.table.selectRow(0)
        self.load_detail()

    def current_id(self):
        r = self.table.currentRow()
        if r < 0 or not self.table.item(r, 0):
            return None
        return self.table.item(r, 0).data(Qt.UserRole)

    def select_chantier(self, cid):
        for i in range(self.table.rowCount()):
            if self.table.item(i, 0).data(Qt.UserRole) == cid:
                self.table.selectRow(i)
                return

    def load_detail(self):
        cid = self.current_id()
        ids = []
        if cid:
            ids = [r[0] for r in self.ctx.lib.db.q("""SELECT id FROM photos WHERE chantier_id=? AND missing=0
                                                       AND is_rejected=0 ORDER BY taken_ts""", (cid,))]
        self.grid.set_ids(ids)
        self.sub.setText(f"{len(ids)} photo(s) — double-clic pour ouvrir, clic droit pour annoter, comparer, "
                         "créer une réserve…" if cid else "Sélectionnez un chantier.")
        self.timeline.set_chantier(cid)
        self.plans.set_chantier(cid)
        self.reserves.set_chantier(cid)
        self.checklist.set_chantier(cid)
        self.journal.set_chantier(cid)

    def _grid_menu(self, pos):
        ids = self.grid.selected_ids()
        if ids and self.actions_:
            m = self.actions_.build_menu(ids)
            m.addSeparator()
            m.addAction("⚠️ Créer une réserve avec ces photos…", lambda: self.reserves.new(ids))
            it = self.checklist.tree.currentItem()
            if it is not None:
                m.addAction(f"✔ Associer à l'étape « {it.text(1)[:40]} »", lambda: self.checklist.assign_photos(ids))
            m.exec(pos)

    # ------------------------------------------------------------------ actions
    def new(self):
        d = ChantierDialog(self.ctx, None, [], self)
        if d.exec():
            if self.ctx.lib.settings.get("checklist_auto", True) and d.cid:
                checklists.apply_template(self.ctx.lib, d.cid, checklists.guess_template(self.ctx.lib, d.cid))
            self._changed()
            self.select_chantier(d.cid)

    def edit(self):
        cid = self.current_id()
        if cid and ChantierDialog(self.ctx, cid, [], self).exec():
            self._changed()

    def delete(self):
        cid = self.current_id()
        if not cid:
            return
        if ask_yes_no(self, "Supprimer", "Supprimer ce chantier, ses plans et ses réserves ?\n"
                                         "Les photos sont conservées (seulement détachées)."):
            db = self.ctx.lib.db
            db.x("UPDATE photos SET chantier_id=NULL, chantier_manual=0 WHERE chantier_id=?", (cid,))
            for p in db.q("SELECT id FROM plans WHERE chantier_id=?", (cid,)):
                from .. import plans
                plans.delete_plan(self.ctx.lib, p[0])
            db.x("DELETE FROM reserves WHERE chantier_id=?", (cid,))
            db.x("DELETE FROM chantiers WHERE id=?", (cid,))
            self._changed()

    def view_photos(self):
        cid = self.current_id()
        if cid:
            from ..search import FilterState
            self.ctx.set_filter(FilterState(chantier_id=cid))
            self.show_photos.emit()

    def satellite(self):
        cid = self.current_id()
        if not cid:
            return
        db = self.ctx.lib.db
        c = db.q1("SELECT lat, lon FROM chantiers WHERE id=?", (cid,))
        lat, lon = (c[0], c[1]) if c and c[0] is not None else (None, None)
        if lat is None:
            r = db.q1("SELECT AVG(lat), AVG(lon) FROM photos WHERE chantier_id=? AND lat IS NOT NULL", (cid,))
            lat, lon = (r[0], r[1]) if r else (None, None)
        if lat is None:
            QMessageBox.information(self, "Vue satellite", "Ni le chantier ni ses photos n'ont de position GPS.")
            return
        from ..search import FilterState
        self.ctx.set_filter(FilterState(chantier_id=cid))
        self.show_on_map.emit(lat, lon)

    def reassign(self):
        n = auto_assign(self.ctx.lib)
        QMessageBox.information(self, "Chantiers", f"{n} photo(s) rattachée(s) automatiquement.")
        self._changed()

    def report(self, template):
        cid = self.current_id()
        if not cid:
            QMessageBox.information(self, "Rapport", "Sélectionnez un chantier.")
            return
        ReportDialog(self.ctx, cid, self.grid.selected_ids(), template, self).exec()

    def gallery(self):
        cid = self.current_id()
        if not cid:
            return
        ids = self.grid.selected_ids() or self.grid.model_.ids
        name = self.ctx.lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (cid,))
        GalleryDialog(self.ctx, ids, name, self).exec()

    def _place_reserve(self, rid):
        self.tabs.setCurrentWidget(self.plans)
        if self.plans.place_reserve(rid, on_done=lambda: self.reserves.refresh()):
            QMessageBox.information(self, "Réserve", "Cliquez sur le plan à l'emplacement de la réserve.")

    def _reserves_changed(self):
        self.plans.draw_pins()
        self._changed(keep_detail=True)

    def _changed(self, keep_detail=False):
        if keep_detail:
            self.ctx.notify_data()
            return
        self.refresh()
        self.ctx.notify_data()

    # ------------------------------------------------------------------ V3.1
    def import_pointage(self):
        from .v31_dialogs import import_pointage
        if import_pointage(self, self.ctx, self.current_id()):
            self.refresh()
            self.ctx.notify_data()

    def excel(self):
        cid = self.current_id()
        if not cid:
            return
        from .. import excel_export
        name = self.ctx.lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (cid,)) or "chantier"
        safe = "".join(c for c in name if c not in '<>:"/\\|?*')
        dest, flt = QFileDialog.getSaveFileName(self, "Liste des photos", str(Path.home() / f"Photos - {safe}.xlsx"),
                                                "Excel (*.xlsx);;CSV pour tableur (*.csv)")
        if dest:
            if "csv" in flt and not dest.lower().endswith(".csv"):
                dest += ".csv"
            excel_export.export_chantier(self.ctx.lib, cid, dest)
            QMessageBox.information(self, "Export", f"Enregistré :\n{dest}")

    def excel_recap(self):
        excel_recap(self, self.ctx)

    def claude_export(self):
        from .v31_dialogs import ClaudeExportDialog
        ClaudeExportDialog(self.ctx, self, self.current_id()).exec()

    # ------------------------------------------------------------------ V3
    def compte_rendu(self):
        cid = self.current_id()
        if cid:
            from .v3_dialogs import CompteRenduDialog
            d = CompteRenduDialog(self.ctx, cid, self)
            d.setAttribute(Qt.WA_DeleteOnClose)
            d.show()

    def timelapse(self):
        cid = self.current_id()
        if not cid:
            return
        from .v3_dialogs import TimelapseDialog
        ids = self.grid.selected_ids() or [i for i in self.grid.model_.ids
                                          if self.ctx.lib.db.scalar("SELECT media_type FROM photos WHERE id=?", (i,)) == "photo"]
        if len(ids) < 2:
            QMessageBox.information(self, "Timelapse", "Il faut au moins 2 photos.")
            return
        name = self.ctx.lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (cid,))
        TimelapseDialog(self.ctx, ids, name, self).exec()

    def bridge(self):
        cid = self.current_id()
        if cid:
            from .v3_dialogs import BridgeDialog
            BridgeDialog(self.ctx, cid, self.grid.selected_ids(), self).exec()

    def import_json(self):
        from PySide6.QtWidgets import QFileDialog
        from pathlib import Path
        from .. import bridge
        f, _ = QFileDialog.getOpenFileName(self, "Fiche chantier", str(Path.home()), "JSON (*.json)")
        if not f:
            return
        try:
            cid = bridge.import_chantier(self.ctx.lib, f)
        except Exception as e:
            QMessageBox.warning(self, "Import", f"Import impossible : {e}")
            return
        self._changed()
        self.select_chantier(cid)

    def synchro_base(self):
        """Chantiers partagés avec les autres logiciels de Didier (Documents/Didail/base-commune.json)."""
        from .. import socle
        try:
            r = socle.synchroniser(self.ctx.lib)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Base commune", f"Synchronisation impossible : {e}")
            return
        self._changed()
        QMessageBox.information(self, "Base commune",
                                f"{r['importes']} chantier(s) ajouté(s) depuis les autres logiciels.\n"
                                f"{r['partages']} chantier(s) de PhotoMaster partagé(s).\n\n"
                                f"Fichier : {socle.dossier_didail() / 'base-commune.json'}")


def excel_recap(parent, ctx):
    from datetime import date
    from .. import excel_export
    dest, flt = QFileDialog.getSaveFileName(parent, "Récapitulatif des chantiers",
                                            str(Path.home() / f"Récapitulatif chantiers {date.today():%Y-%m-%d}.xlsx"),
                                            "Excel (*.xlsx);;CSV pour tableur (*.csv)")
    if dest:
        if "csv" in flt and not dest.lower().endswith(".csv"):
            dest += ".csv"
        excel_export.export_recap(ctx.lib, dest)
        QMessageBox.information(parent, "Export", f"Enregistré :\n{dest}")
