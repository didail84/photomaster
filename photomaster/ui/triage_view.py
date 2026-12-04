"""Onglet Tri : doublons exacts, quasi-doublons, photos floues / sombres / surexposées."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
                               QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from .. import duplicates
from .photo_grid import PhotoGrid
from .viewer import human_size
from .workers import FuncWorker

PAGE = 40


class GroupCard(QFrame):
    def __init__(self, ctx, ids, best, open_cb):
        super().__init__()
        self.setObjectName("card")
        self.checks = {}
        h = QHBoxLayout(self)
        db = ctx.lib.db
        for pid in ids:
            p = db.photo(pid)
            if p is None:
                continue
            v = QVBoxLayout()
            img = QLabel()
            img.setFixedSize(190, 150)
            img.setAlignment(Qt.AlignCenter)
            pm = QPixmap(str(ctx.lib.thumb_path(pid)))
            if not pm.isNull():
                img.setPixmap(pm.scaled(186, 146, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            img.mousePressEvent = lambda e, pid=pid: open_cb(pid)
            img.setCursor(Qt.PointingHandCursor)
            v.addWidget(img)
            d = datetime.fromisoformat(p["taken_at"]).strftime("%d/%m/%Y %H:%M") if p["taken_at"] else "—"
            qs = f" · note {p['quality_score']:.0f}/100" if p["quality_score"] is not None else ""
            eyes = " · 😑 yeux fermés" if p["eyes_closed"] else ""
            from ..sources import label as src_label
            src = src_label(p["source"]) if p["source"] else ""
            info = QLabel(f"<b>{p['filename']}</b><br>{src}<br>{p['width']}×{p['height']} · {human_size(p['size'] or 0)}"
                          f"<br>{d} · netteté {p['blur'] or 0:.0f}{qs}{eyes}<br><small>{p['folder']}</small>")
            info.setWordWrap(True)
            info.setFixedWidth(190)
            info.setToolTip(p["path"])
            v.addWidget(info)
            c = QCheckBox("Garder" + (" (conseillé)" if pid == best else ""))
            c.setChecked(pid == best)
            v.addWidget(c)
            self.checks[pid] = c
            h.addLayout(v)
        h.addStretch()

    def to_reject(self):
        keep = [p for p, c in self.checks.items() if c.isChecked()]
        if not keep:          # sécurité : on garde toujours au moins une photo
            return []
        return [p for p, c in self.checks.items() if not c.isChecked()]


class GroupsPage(QWidget):
    def __init__(self, ctx, kind, open_cb, parent=None, best_fn=None):
        super().__init__(parent)
        self.ctx, self.kind, self.open_cb = ctx, kind, open_cb
        self.best_fn = best_fn or duplicates.best_of
        self.groups = []
        self.shown = 0
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.label = QLabel("Cliquez sur « Lancer l'analyse ».")
        top.addWidget(self.label, 1)
        self.apply_btn = QPushButton("Écarter les photos non cochées")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.clicked.connect(self.apply)
        top.addWidget(self.apply_btn)
        v.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.inner = QWidget()
        self.inner_lay = QVBoxLayout(self.inner)
        self.inner_lay.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        v.addWidget(self.scroll)
        if kind == "copies":
            allb = QPushButton("Écarter TOUTES les copies (garder les originaux)")
            allb.clicked.connect(self.reject_all_copies)
            top.addWidget(allb)
        self.more = QPushButton("Afficher plus de groupes")
        self.more.clicked.connect(self.show_more)
        v.addWidget(self.more)
        self.cards = []

    def set_groups(self, groups):
        self.groups = groups
        self.shown = 0
        for c in self.cards:
            c.deleteLater()
        self.cards = []
        n = sum(len(g) - 1 for g in groups)
        what = "rafale(s)" if self.kind == "burst" else "groupe(s)"
        if self.kind == "copies":
            self.label.setText(f"{n} photo(s) reçue(s) (WhatsApp, messageries, e-mail, téléchargements…) dont "
                               f"l'original (appareil photo, téléphone) est déjà là. L'original est coché ; la copie a "
                               "déjà repris sa date et sa position." if groups else "Aucune copie en double 🎉")
            self.show_more()
            return
        self.label.setText(f"{len(groups)} {what} — {n} photo(s) en trop. La photo conseillée est la plus nette, "
                           "la mieux exposée, sans yeux fermés. Les photos écartées vont dans la corbeille de "
                           "PhotoMaster (rien n'est supprimé sans confirmation)." if groups
                           else "Rien à trier 🎉")
        self.show_more()

    def show_more(self):
        for g in self.groups[self.shown:self.shown + PAGE]:
            card = GroupCard(self.ctx, g, self.best_fn(self.ctx.lib, g), self.open_cb)
            self.inner_lay.addWidget(card)
            self.cards.append(card)
        self.shown = min(len(self.groups), self.shown + PAGE)
        self.more.setVisible(self.shown < len(self.groups))

    def reject_all_copies(self):
        ids = [p for g in self.groups for p in g[1:]]
        if not ids:
            return
        if QMessageBox.question(self, "Copies", f"Mettre {len(ids)} copie(s) reçue(s) dans la corbeille de PhotoMaster ?\n"
                                "Les originaux (appareil photo, téléphone) sont conservés.") != QMessageBox.Yes:
            return
        duplicates.reject(self.ctx.lib, ids, "copie reçue")
        self.set_groups([])
        self.ctx.notify_data()

    def apply(self):
        ids = [p for c in self.cards for p in c.to_reject()]
        if not ids:
            QMessageBox.information(self, "Doublons", "Rien à écarter (décochez les photos à écarter).")
            return
        duplicates.reject(self.ctx.lib, ids, {"exact": "doublon", "near": "quasi-doublon",
                                              "copies": "copie reçue"}.get(self.kind, "rafale"))
        QMessageBox.information(self, "Doublons", f"{len(ids)} photo(s) déplacée(s) dans la corbeille de PhotoMaster.")
        done = {p for c in self.cards for p in c.checks}
        self.set_groups([g for g in self.groups if not set(g) & done])
        self.ctx.notify_data()


class QualityPage(QWidget):
    def __init__(self, ctx, kind, open_cb, parent=None):
        super().__init__(parent)
        self.ctx, self.kind = ctx, kind
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.label = QLabel()
        top.addWidget(self.label, 1)
        b1 = QPushButton("C'est voulu (ne plus signaler)")
        b1.clicked.connect(self.ok)
        b2 = QPushButton("Écarter la sélection")
        b2.setObjectName("primary")
        b2.clicked.connect(self.reject)
        top.addWidget(b1)
        top.addWidget(b2)
        v.addLayout(top)
        self.grid = PhotoGrid(ctx)
        self.grid.open_photo.connect(open_cb)
        v.addWidget(self.grid)

    def set_ids(self, ids):
        self.grid.set_ids(ids)
        self.label.setText(f"{len(ids)} photo(s). Sélectionnez (Ctrl+A pour tout) puis choisissez une action.")

    def ok(self):
        ids = self.grid.selected_ids()
        self.ctx.lib.db.set_many(ids, quality_ok=1)
        self._remove(ids)

    def reject(self):
        ids = self.grid.selected_ids()
        duplicates.reject(self.ctx.lib, ids, {"blur": "floue", "dark": "sombre", "bright": "surexposée"}[self.kind])
        self._remove(ids)
        self.ctx.notify_data()

    def _remove(self, ids):
        s = set(ids)
        self.set_ids([i for i in self.grid.model_.ids if i not in s])


class TriageView(QWidget):
    open_photo = Signal(int, list)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        t = QLabel("Doublons et photos ratées")
        t.setObjectName("h2")
        top.addWidget(t)
        top.addStretch()
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setFixedWidth(260)
        top.addWidget(self.progress)
        self.run_btn = QPushButton("🔍 Lancer l'analyse")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run)
        top.addWidget(self.run_btn)
        v.addLayout(top)
        self.tabs = QTabWidget()
        oc = lambda pid: self.open_photo.emit(pid, [pid])  # noqa: E731
        from ..ai import aesthetic
        self.copies = GroupsPage(ctx, "copies", oc, best_fn=lambda lib, g: g[0])
        self.exact = GroupsPage(ctx, "exact", oc)
        self.near = GroupsPage(ctx, "near", oc)
        self.burst = GroupsPage(ctx, "burst", oc, best_fn=aesthetic.best_in)
        self.blur = QualityPage(ctx, "blur", self._open_from(lambda: self.blur))
        self.dark = QualityPage(ctx, "dark", self._open_from(lambda: self.dark))
        self.bright = QualityPage(ctx, "bright", self._open_from(lambda: self.bright))
        self.tabs.addTab(self.copies, "Copies WhatsApp / reçues")
        self.tabs.addTab(self.exact, "Doublons exacts")
        self.tabs.addTab(self.near, "Quasi-doublons")
        self.tabs.addTab(self.burst, "Rafales")
        self.tabs.addTab(self.blur, "Floues")
        self.tabs.addTab(self.dark, "Trop sombres")
        self.tabs.addTab(self.bright, "Surexposées")
        v.addWidget(self.tabs)
        self.worker = None

    def _open_from(self, page_getter):
        def f(pid):
            ids = page_getter().grid.model_.ids
            self.open_photo.emit(pid, ids)
        return f

    def run(self):
        if self.worker and self.worker.isRunning():
            return
        lib = self.ctx.lib

        def job(progress, cancel):
            from ..ai import aesthetic
            progress("Notes de qualité", 0, 0)
            aesthetic.compute_scores(lib)
            progress("Recherche des originaux des photos reçues", 0, 0)
            duplicates.link_copies(lib, progress=progress, cancel=cancel)
            return {"copies": duplicates.copies_with_original(lib),
                    "burst": aesthetic.bursts(lib, float(lib.settings.get("burst_seconds", 3))),
                    "exact": duplicates.exact_duplicates(lib),
                    "near": duplicates.near_duplicates(lib, progress, cancel),
                    "quality": duplicates.quality_lists(lib)}

        self.run_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.worker = FuncWorker(job, lib=lib)
        self.worker.progress.connect(self._prog)
        self.worker.finished_ok.connect(self._done)
        self.worker.failed.connect(lambda e: (QMessageBox.critical(self, "Erreur", e[-800:]), self._end()))
        self.worker.start()

    def _prog(self, stage, a, b):
        self.progress.setFormat(f"{stage} %p %")
        if b:
            self.progress.setRange(0, b)
            self.progress.setValue(a)

    def _end(self):
        self.run_btn.setEnabled(True)
        self.progress.setVisible(False)

    def _done(self, res):
        self._end()
        self.copies.set_groups(res["copies"])
        self.exact.set_groups(res["exact"])
        self.near.set_groups(res["near"])
        self.burst.set_groups(res["burst"])
        self.blur.set_ids(res["quality"]["blur"])
        self.dark.set_ids(res["quality"]["dark"])
        self.bright.set_ids(res["quality"]["bright"])
        self.tabs.setTabText(0, f"Copies WhatsApp / reçues ({len(res['copies'])})")
        self.tabs.setTabText(1, f"Doublons exacts ({len(res['exact'])})")
        self.tabs.setTabText(2, f"Quasi-doublons ({len(res['near'])})")
        self.tabs.setTabText(3, f"Rafales ({len(res['burst'])})")
        self.tabs.setTabText(4, f"Floues ({len(res['quality']['blur'])})")
        self.tabs.setTabText(5, f"Trop sombres ({len(res['quality']['dark'])})")
        self.tabs.setTabText(6, f"Surexposées ({len(res['quality']['bright'])})")
