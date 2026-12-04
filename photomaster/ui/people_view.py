"""Onglet Personnes : nommer, fusionner, corriger les regroupements de visages."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget)

from ..ai.faces import merge_persons, person_label, recompute_person

UNSORTED = -1


class PeopleView(QWidget):
    show_photos = Signal(int)          # id personne → onglet Photos filtré

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        lay = QHBoxLayout(self)
        split = QSplitter()
        lay.addWidget(split)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(self._h("Personnes"))
        self.persons = QListWidget()
        self.persons.setViewMode(QListWidget.IconMode)
        self.persons.setIconSize(QSize(96, 96))
        self.persons.setGridSize(QSize(128, 140))
        self.persons.setResizeMode(QListWidget.Adjust)
        self.persons.setMovement(QListWidget.Static)
        self.persons.setWordWrap(True)
        self.persons.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.persons.itemSelectionChanged.connect(self.load_faces)
        self.persons.itemDoubleClicked.connect(self._open_person)
        self.persons.setContextMenuPolicy(Qt.CustomContextMenu)
        self.persons.customContextMenuRequested.connect(self._person_menu)
        lv.addWidget(self.persons)
        row = QHBoxLayout()
        for txt, fn in (("Nommer…", self.rename), ("Fusionner", self.merge), ("Voir les photos", self.open_photos),
                        ("Masquer", self.hide)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        lv.addLayout(row)
        self.show_hidden = QCheckBox("Afficher les personnes masquées")
        self.show_hidden.toggled.connect(self.refresh)
        self.show_unnamed = QCheckBox("Afficher les groupes sans nom")
        self.show_unnamed.setChecked(True)
        self.show_unnamed.toggled.connect(self.refresh)
        lv.addWidget(self.show_unnamed)
        lv.addWidget(self.show_hidden)
        tip = QLabel("Astuce : sélectionnez deux groupes de la même personne puis « Fusionner ». "
                     "Nommer une personne permet de la retrouver en tapant son nom dans la recherche.")
        tip.setWordWrap(True)
        tip.setObjectName("understood")
        lv.addWidget(tip)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        self.faces_title = self._h("Visages")
        rv.addWidget(self.faces_title)
        self.faces = QListWidget()
        self.faces.setViewMode(QListWidget.IconMode)
        self.faces.setIconSize(QSize(88, 88))
        self.faces.setGridSize(QSize(100, 104))
        self.faces.setResizeMode(QListWidget.Adjust)
        self.faces.setMovement(QListWidget.Static)
        self.faces.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.faces.setContextMenuPolicy(Qt.CustomContextMenu)
        self.faces.customContextMenuRequested.connect(self._face_menu)
        self.faces.itemDoubleClicked.connect(self._open_face_photo)
        rv.addWidget(self.faces)
        row = QHBoxLayout()
        for txt, fn in (("Attribuer à…", self.assign), ("Retirer de cette personne", self.detach),
                        ("Ce n'est pas un visage", self.ignore), ("Définir comme vignette", self.set_cover)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        rv.addLayout(row)
        split.addWidget(right)
        split.setSizes([520, 700])
        self.open_photo_cb = None

    @staticmethod
    def _h(t):
        l = QLabel(t)
        l.setObjectName("h2")
        return l

    @property
    def db(self):
        return self.ctx.lib.db

    # ------------------------------------------------------------------ chargement
    def refresh(self):
        if not self.ctx.lib:
            return
        sel = {it.data(Qt.UserRole) for it in self.persons.selectedItems()}
        self.persons.blockSignals(True)
        self.persons.clear()
        n_unsorted = self.db.scalar("""SELECT COUNT(*) FROM faces f JOIN photos p ON p.id=f.photo_id
                                       WHERE f.person_id IS NULL AND f.ignored=0 AND p.missing=0""", default=0)
        it = QListWidgetItem(f"Visages non classés\n({n_unsorted})")
        it.setData(Qt.UserRole, UNSORTED)
        self.persons.addItem(it)
        cond = "" if self.show_hidden.isChecked() else "AND pe.hidden=0"
        if not self.show_unnamed.isChecked():
            cond += " AND pe.name IS NOT NULL"
        rows = self.db.q(f"""SELECT pe.*, COUNT(f.id) n FROM persons pe JOIN faces f ON f.person_id=pe.id
                             WHERE f.ignored=0 {cond} GROUP BY pe.id ORDER BY (pe.name IS NULL), n DESC""")
        for r in rows:
            txt = f"{person_label(r)}\n({r['n']})" + (" 🙈" if r["hidden"] else "")
            it = QListWidgetItem(txt)
            it.setData(Qt.UserRole, r["id"])
            if r["cover_face_id"]:
                pm = QPixmap(str(self.ctx.lib.face_path(r["cover_face_id"])))
                if not pm.isNull():
                    it.setIcon(QIcon(pm))
            self.persons.addItem(it)
            if r["id"] in sel:
                it.setSelected(True)
        self.persons.blockSignals(False)
        self.load_faces()

    def selected_persons(self) -> list[int]:
        return [it.data(Qt.UserRole) for it in self.persons.selectedItems()]

    def load_faces(self):
        self.faces.clear()
        sel = self.selected_persons()
        if len(sel) != 1:
            self.faces_title.setText("Visages — sélectionnez une personne" if not sel
                                     else f"{len(sel)} personnes sélectionnées")
            return
        pid = sel[0]
        if pid == UNSORTED:
            rows = self.db.q("""SELECT f.id, f.photo_id FROM faces f JOIN photos p ON p.id=f.photo_id
                                WHERE f.person_id IS NULL AND f.ignored=0 AND p.missing=0
                                ORDER BY f.score DESC LIMIT 1500""")
            self.faces_title.setText(f"Visages non classés ({len(rows)})")
        else:
            rows = self.db.q("""SELECT f.id, f.photo_id FROM faces f WHERE f.person_id=? AND f.ignored=0
                                ORDER BY f.id DESC""", (pid,))
            name = self.db.q1("SELECT * FROM persons WHERE id=?", (pid,))
            self.faces_title.setText(f"{person_label(name)} — {len(rows)} visage(s)")
        for r in rows:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, r["id"])
            it.setData(Qt.UserRole + 1, r["photo_id"])
            pm = QPixmap(str(self.ctx.lib.face_path(r["id"])))
            if not pm.isNull():
                it.setIcon(QIcon(pm))
            self.faces.addItem(it)

    def selected_faces(self) -> list[int]:
        return [it.data(Qt.UserRole) for it in self.faces.selectedItems()]

    # ------------------------------------------------------------------ personnes
    def rename(self):
        sel = [p for p in self.selected_persons() if p != UNSORTED]
        if len(sel) != 1:
            QMessageBox.information(self, "Nommer", "Sélectionnez une seule personne.")
            return
        cur = self.db.scalar("SELECT name FROM persons WHERE id=?", (sel[0],)) or ""
        name, ok = QInputDialog.getText(self, "Nommer la personne", "Prénom / nom :", text=cur)
        if not ok:
            return
        name = name.strip()
        other = self.db.q1("SELECT id FROM persons WHERE name=? AND id<>?", (name, sel[0])) if name else None
        if other and QMessageBox.question(self, "Même nom",
                                          f"« {name} » existe déjà. Fusionner les deux ?") == QMessageBox.Yes:
            merge_persons(self.db, other[0], sel[0])
        else:
            self.db.x("UPDATE persons SET name=? WHERE id=?", (name or None, sel[0]))
        self._changed()

    def merge(self):
        sel = [p for p in self.selected_persons() if p != UNSORTED]
        if len(sel) < 2:
            QMessageBox.information(self, "Fusionner", "Sélectionnez au moins deux groupes (Ctrl/Cmd + clic).")
            return
        rows = self.db.q(f"SELECT id, name FROM persons WHERE id IN ({','.join('?' * len(sel))})", sel)
        names = [person_label(r) for r in rows]
        choice, ok = QInputDialog.getItem(self, "Fusionner", "Garder le nom :", names, 0, False)
        if not ok:
            return
        keep = rows[names.index(choice)]["id"]
        for r in rows:
            if r["id"] != keep:
                merge_persons(self.db, keep, r["id"])
        self._changed()

    def hide(self):
        for pid in self.selected_persons():
            if pid != UNSORTED:
                self.db.x("UPDATE persons SET hidden=1-hidden WHERE id=?", (pid,))
        self._changed()

    def open_photos(self):
        sel = [p for p in self.selected_persons() if p != UNSORTED]
        if sel:
            self.ctx.update_filter(person_ids=sel)
            self.show_photos.emit(sel[0])

    def _open_person(self, item):
        pid = item.data(Qt.UserRole)
        if pid != UNSORTED:
            self.ctx.update_filter(person_ids=[pid])
            self.show_photos.emit(pid)

    def _person_menu(self, pos):
        m = QMenu(self)
        m.addAction("Nommer…", self.rename)
        m.addAction("Fusionner la sélection", self.merge)
        m.addAction("Voir les photos", self.open_photos)
        m.addAction("Masquer / afficher", self.hide)
        m.exec(self.persons.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ visages
    def _pick_person(self) -> int | None:
        rows = self.db.q("SELECT id, name FROM persons WHERE name IS NOT NULL ORDER BY name COLLATE NOCASE")
        names = [r["name"] for r in rows] + ["➕ Nouvelle personne…"]
        choice, ok = QInputDialog.getItem(self, "Attribuer", "Personne :", names, 0, True)
        if not ok or not choice.strip():
            return None
        if choice in names[:-1]:
            return rows[names.index(choice)]["id"]
        if choice == names[-1]:
            choice, ok = QInputDialog.getText(self, "Nouvelle personne", "Prénom / nom :")
            if not ok or not choice.strip():
                return None
        r = self.db.q1("SELECT id FROM persons WHERE name=?", (choice.strip(),))
        if r:
            return r[0]
        return self.db.x("INSERT INTO persons(name, hidden, created_at) VALUES(?,0,?)",
                         (choice.strip(), self.db.now())).lastrowid

    def assign(self):
        faces = self.selected_faces()
        if not faces:
            return
        target = self._pick_person()
        if target is None:
            return
        old = {r[0] for r in self.db.q(f"SELECT DISTINCT person_id FROM faces WHERE id IN ({','.join('?' * len(faces))}) "
                                       "AND person_id IS NOT NULL", faces)}
        self.db.xm("UPDATE faces SET person_id=?, locked=1 WHERE id=?", [(target, f) for f in faces])
        for pid in old | {target}:
            recompute_person(self.db, pid)
        self._changed()

    def detach(self):
        faces = self.selected_faces()
        if not faces:
            return
        old = {r[0] for r in self.db.q(f"SELECT DISTINCT person_id FROM faces WHERE id IN ({','.join('?' * len(faces))}) "
                                       "AND person_id IS NOT NULL", faces)}
        self.db.xm("UPDATE faces SET person_id=NULL, locked=1 WHERE id=?", [(f,) for f in faces])
        for pid in old:
            recompute_person(self.db, pid)
        self._changed()

    def ignore(self):
        faces = self.selected_faces()
        if not faces:
            return
        old = {r[0] for r in self.db.q(f"SELECT DISTINCT person_id FROM faces WHERE id IN ({','.join('?' * len(faces))}) "
                                       "AND person_id IS NOT NULL", faces)}
        self.db.xm("UPDATE faces SET ignored=1, person_id=NULL WHERE id=?", [(f,) for f in faces])
        for pid in old:
            recompute_person(self.db, pid)
        self._changed()

    def set_cover(self):
        faces = self.selected_faces()
        sel = self.selected_persons()
        if len(faces) == 1 and len(sel) == 1 and sel[0] != UNSORTED:
            self.db.x("UPDATE persons SET cover_face_id=? WHERE id=?", (faces[0], sel[0]))
            self._changed()

    def _face_menu(self, pos):
        m = QMenu(self)
        m.addAction("Attribuer à…", self.assign)
        m.addAction("Retirer de cette personne", self.detach)
        m.addAction("Ce n'est pas un visage", self.ignore)
        m.addAction("Définir comme vignette", self.set_cover)
        m.addAction("Ouvrir la photo", lambda: self._open_face_photo(self.faces.currentItem()))
        m.exec(self.faces.viewport().mapToGlobal(pos))

    def _open_face_photo(self, item):
        if item is not None and self.open_photo_cb:
            self.open_photo_cb(item.data(Qt.UserRole + 1))

    def _changed(self):
        self.refresh()
        self.ctx.notify_data()
