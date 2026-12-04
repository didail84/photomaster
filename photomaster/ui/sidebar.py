"""Barre latérale : collections, chronologie, personnes, catégories, chantiers, lieux, albums…

Clic = remplace ce critère ; Ctrl/Cmd + clic = ajoute le critère (personnes, étiquettes).
Les critères de types différents se combinent toujours.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QInputDialog, QMenu, QMessageBox, QTreeWidget, QTreeWidgetItem)

from ..ai.faces import person_label
from ..imaging import COLOR_NAMES
from ..search import MOIS_AFF


class Sidebar(QTreeWidget):
    show_people_tab = Signal()
    show_chantiers_tab = Signal()
    show_inbox_tab = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setMinimumWidth(230)
        self.setAnimated(True)
        self.itemClicked.connect(self._clicked)
        self.itemExpanded.connect(self._remember)
        self.itemCollapsed.connect(self._remember)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self._expanded = {"Bibliothèque", "Chronologie", "Personnes", "Catégories", "Chantiers"}

    def _remember(self, item):
        key = item.data(0, Qt.UserRole + 1)
        if key:
            (self._expanded.add if item.isExpanded() else self._expanded.discard)(key)

    def _section(self, title, key):
        it = QTreeWidgetItem([title])
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
        it.setData(0, Qt.UserRole + 1, key)
        it.setFlags(Qt.ItemIsEnabled)
        self.addTopLevelItem(it)
        it.setExpanded(key in self._expanded)
        return it

    def _add(self, parent, text, facet, count=None):
        label = f"{text}   {count}" if count is not None else text
        it = QTreeWidgetItem([label])
        it.setData(0, Qt.UserRole, facet)
        it.setData(0, Qt.UserRole + 1, f"{facet}")
        parent.addChild(it)
        return it

    def refresh(self):
        if not self.ctx.lib:
            return
        db = self.ctx.lib.db
        scroll = self.verticalScrollBar().value()
        self.clear()
        base = "missing=0 AND is_rejected=0 AND stage>=1"
        child = getattr(self.ctx, "is_child", False)
        if child:
            base += " AND COALESCE(private,0)=0"

        s = self._section("📚 Bibliothèque", "Bibliothèque")
        total = db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base}", default=0)
        self._add(s, "Toutes les photos", ("all", None), total)
        self._add(s, "⭐ Favoris", ("favorite", True), db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND favorite=1", default=0))
        n_inbox = db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND reviewed=0", default=0)
        if n_inbox:
            it = self._add(s, "📥 À trier", ("tab", "inbox"), n_inbox)
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
        self._add(s, "🕘 Ajoutées récemment", ("view", "recent"))
        nv = db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND media_type='video'", default=0)
        if nv:
            self._add(s, "🎬 Vidéos", ("media", "video"), nv)
        nd = db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND is_drone=1", default=0)
        if nd:
            self._add(s, "🚁 Drone", ("media", "drone"), nd)
        na = db.scalar(f"SELECT COUNT(*) FROM photos p WHERE {base.replace('missing', 'p.missing')} "
                       "AND p.id IN (SELECT photo_id FROM annotations)", default=0)
        if na:
            self._add(s, "✏️ Annotées", ("annotated", True), na)
        self._add(s, "📅 Sans date fiable", ("view", "nodate"),
                  db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND date_source='fichier'", default=0))
        self._add(s, "📍 Sans position GPS", ("view", "nogps"),
                  db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND lat IS NULL", default=0))
        self._add(s, "🗑️ Corbeille", ("view", "rejected"),
                  db.scalar("SELECT COUNT(*) FROM photos WHERE is_rejected=1 AND missing=0", default=0))
        miss = db.scalar("SELECT COUNT(*) FROM photos WHERE missing=1", default=0)
        if miss:
            self._add(s, "⚠️ Introuvables (disque débranché ?)", ("view", "missing"), miss)

        n_dmg = db.scalar("SELECT COUNT(*) FROM photos WHERE integrity LIKE 'corrompue%' OR integrity LIKE 'illisible%'",
                          default=0)
        if n_dmg:
            it = self._add(s, "⚠️ Fichiers abîmés", ("view", "damaged"), n_dmg)
            it.setForeground(0, Qt.red)
        for view, lab, sql in (("pano", "🌐 Photos 360°", f"SELECT COUNT(*) FROM photos WHERE {base} AND is_pano=1"),
                               ("edited", "🎨 Retouchées", "SELECT COUNT(*) FROM edits"),
                               ("voice", "🎙 Avec note vocale",
                                "SELECT COUNT(DISTINCT photo_id) FROM voice_notes WHERE photo_id IS NOT NULL")):
            n = db.scalar(sql, default=0)
            if n:
                self._add(s, lab, ("view", view), n)
        n_rec = db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND recovered_from IS NOT NULL", default=0)
        if n_rec:
            it = self._add(s, "🛟 Récupérées (RecupMaster)", ("view", "recovered"), n_rec)
            it.setToolTip(0, "Photos retrouvées par RecupMaster ou PhotoRec et importées dans la bibliothèque")
        n_priv = db.scalar("SELECT COUNT(*) FROM photos WHERE missing=0 AND is_rejected=0 AND COALESCE(private,0)=1",
                           default=0)
        if n_priv and not child:
            it = self._add(s, "🔒 Photos privées", ("view", "private"), n_priv)
            it.setToolTip(0, "Photos masquées aux profils enfants")

        # provenance
        from ..sources import SOURCES
        s = self._section("📥 Provenance", "Provenance")
        for r in db.q(f"SELECT source, COUNT(*) n FROM photos WHERE {base} AND source IS NOT NULL GROUP BY source "
                      "ORDER BY n DESC"):
            ic, lab = SOURCES.get(r[0], SOURCES["inconnue"])
            self._add(s, f"{ic} {lab}", ("source", r[0]), r[1])
        nc = db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND copy_of IS NOT NULL", default=0)
        if nc:
            it = self._add(s, "♊ Copies dont j'ai l'original", ("copies", True), nc)
            it.setToolTip(0, "Photos reçues (WhatsApp, messageries…) dont l'original est déjà dans la bibliothèque")

        # espèces végétales
        sp = db.q(f"""SELECT s.id, s.nom, s.latin, s.invasive, COUNT(*) n FROM photo_species ps
                      JOIN species s ON s.id=ps.species_id JOIN photos p ON p.id=ps.photo_id
                      WHERE {base.replace('missing', 'p.missing').replace('is_rejected', 'p.is_rejected')
                             .replace('stage', 'p.stage').replace('COALESCE(private', 'COALESCE(p.private')}
                      GROUP BY s.id ORDER BY s.invasive DESC, s.nom""")
        if sp:
            s = self._section("🌿 Espèces végétales", "Espèces")
            for r in sp:
                it = self._add(s, ("⚠ " if r["invasive"] else "") + (r["nom"] or r["latin"]), ("species", r["id"]), r["n"])
                it.setToolTip(0, r["latin"] + (" — espèce invasive" if r["invasive"] else ""))
                if r["invasive"]:
                    it.setForeground(0, Qt.red)

        # chronologie
        s = self._section("📅 Chronologie", "Chronologie")
        years = db.q(f"""SELECT substr(taken_at,1,4) y, COUNT(*) n FROM photos WHERE {base} AND taken_at IS NOT NULL
                         GROUP BY y ORDER BY y DESC""")
        months = db.q(f"""SELECT substr(taken_at,1,4) y, substr(taken_at,6,2) m, COUNT(*) n FROM photos
                          WHERE {base} AND taken_at IS NOT NULL GROUP BY y, m ORDER BY y DESC, m DESC""")
        by_year = {}
        for r in months:
            by_year.setdefault(r["y"], []).append(r)
        for y in years:
            yi = self._add(s, y["y"], ("year", int(y["y"])), y["n"])
            yi.setData(0, Qt.UserRole + 1, f"year{y['y']}")
            for m in by_year.get(y["y"], []):
                self._add(yi, MOIS_AFF[int(m["m"])].capitalize(), ("month", (int(y["y"]), int(m["m"]))), m["n"])
            yi.setExpanded(f"year{y['y']}" in self._expanded)

        # personnes
        s = self._section("👤 Personnes", "Personnes")
        rows = db.q(f"""SELECT pe.id, pe.name, COUNT(DISTINCT f.photo_id) n FROM persons pe
                        JOIN faces f ON f.person_id=pe.id JOIN photos p ON p.id=f.photo_id
                        WHERE pe.hidden=0 AND f.ignored=0 AND p.missing=0 AND p.is_rejected=0
                        GROUP BY pe.id ORDER BY (pe.name IS NULL), n DESC LIMIT 40""")
        for r in rows:
            self._add(s, person_label(r), ("person", r["id"]), r["n"])
        more = self._add(s, "Toutes les personnes et visages…", ("tab", "people"))
        more.setForeground(0, self.palette().link())

        # catégories
        s = self._section("🏷️ Catégories", "Catégories")
        counts = {r["name"]: r["n"] for r in db.q(f"""SELECT t.name, COUNT(*) n FROM photo_tags pt
                   JOIN tags t ON t.id=pt.tag_id JOIN photos p ON p.id=pt.photo_id
                   WHERE pt.source<>'removed' AND p.missing=0 AND p.is_rejected=0 GROUP BY t.id""")}
        catcounts = {r["category"]: r["n"] for r in db.q(f"""SELECT t.category, COUNT(DISTINCT pt.photo_id) n
                     FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id JOIN photos p ON p.id=pt.photo_id
                     WHERE pt.source<>'removed' AND p.missing=0 AND p.is_rejected=0 AND t.category IS NOT NULL
                     GROUP BY t.category""")}
        for cat in self.ctx.lib.taxonomy.categories():
            ci = self._add(s, f"{cat.get('icon', '')} {cat['category']}".strip(), ("category", cat["category"]),
                           catcounts.get(cat["category"], 0))
            ci.setData(0, Qt.UserRole + 1, f"cat{cat['category']}")
            for lab in cat["labels"]:
                n = counts.get(lab["name"], 0)
                if n:
                    self._add(ci, lab["name"], ("tag", lab["name"]), n)
            ci.setExpanded(f"cat{cat['category']}" in self._expanded)
        free = db.q("""SELECT t.name, COUNT(*) n FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id
                       WHERE t.category IS NULL AND pt.source<>'removed' GROUP BY t.id ORDER BY t.name""")
        if free:
            fi = self._add(s, "✍️ Mes étiquettes", ("none", None))
            fi.setData(0, Qt.UserRole + 1, "freetags")
            for r in free:
                self._add(fi, r["name"], ("tag", r["name"]), r["n"])
            fi.setExpanded("freetags" in self._expanded)

        # chantiers
        s = self._section("🏗️ Chantiers", "Chantiers")
        for r in db.q("""SELECT c.id, c.name, (SELECT COUNT(*) FROM photos p WHERE p.chantier_id=c.id AND p.missing=0
                         AND p.is_rejected=0) n FROM chantiers c ORDER BY c.created_at DESC"""):
            self._add(s, r["name"], ("chantier", r["id"]), r["n"])
        self._add(s, "Sans chantier", ("view", "nochantier"))
        m = self._add(s, "Gérer les chantiers…", ("tab", "chantiers"))
        m.setForeground(0, self.palette().link())

        # lieux
        s = self._section("📍 Lieux", "Lieux")
        for r in db.q(f"""SELECT place_poi, COUNT(*) n FROM photos WHERE {base} AND place_poi IS NOT NULL
                          GROUP BY place_poi ORDER BY n DESC"""):
            self._add(s, f"⛰️ {r[0]}", ("place", ("place_poi", r[0])), r[1])
        tree = {}
        for r in db.q(f"""SELECT place_country c, place_dept d, place_city v, COUNT(*) n FROM photos
                          WHERE {base} AND place_city IS NOT NULL GROUP BY c, d, v ORDER BY c, d, n DESC"""):
            tree.setdefault(r["c"], {}).setdefault(r["d"], []).append((r["v"], r["n"]))
        for country, depts in tree.items():
            ci = self._add(s, country or "?", ("place", ("place_country", country)),
                           sum(n for d in depts.values() for _, n in d))
            ci.setData(0, Qt.UserRole + 1, f"country{country}")
            for dept, cities in depts.items():
                di = self._add(ci, dept or "—", ("place", ("place_dept", dept)), sum(n for _, n in cities))
                di.setData(0, Qt.UserRole + 1, f"dept{dept}")
                for v, n in cities:
                    self._add(di, v, ("place", ("place_city", v)), n)
                di.setExpanded(f"dept{dept}" in self._expanded)
            ci.setExpanded(f"country{country}" in self._expanded)

        # points de vue repères
        reps = db.q(f"SELECT repere, COUNT(*) n FROM photos WHERE {base} AND repere IS NOT NULL GROUP BY repere ORDER BY repere")
        if reps:
            s = self._section("📍 Points de vue", "Reperes")
            for r in reps:
                self._add(s, r[0], ("repere", r[0]), r[1])

        # albums intelligents
        saved = db.q("SELECT id, name FROM saved_searches ORDER BY name COLLATE NOCASE")
        if saved:
            s = self._section("✨ Albums intelligents", "Intelligents")
            for r in saved:
                self._add(s, r["name"], ("saved", r["id"]))

        # albums
        s = self._section("🗂️ Albums", "Albums")
        for r in db.q("""SELECT a.id, a.name, COUNT(ap.photo_id) n FROM albums a
                         LEFT JOIN album_photos ap ON ap.album_id=a.id GROUP BY a.id ORDER BY a.name COLLATE NOCASE"""):
            self._add(s, r["name"], ("album", r["id"]), r["n"])
        self._add(s, "＋ Nouvel album", ("new_album", None))

        # appareils
        s = self._section("📷 Appareils", "Appareils")
        for r in db.q(f"""SELECT camera_model, COUNT(*) n FROM photos WHERE {base} AND camera_model IS NOT NULL
                          GROUP BY camera_model ORDER BY n DESC"""):
            self._add(s, r[0], ("camera", r[0]), r[1])

        # couleurs
        s = self._section("🎨 Couleurs dominantes", "Couleurs")
        for c in COLOR_NAMES:
            n = db.scalar(f"SELECT COUNT(*) FROM photos WHERE {base} AND (',' || colors || ',') LIKE ?",
                          (f"%,{c},%",), default=0)
            if n:
                self._add(s, c.capitalize(), ("color", c), n)

        self.verticalScrollBar().setValue(scroll)

    # ------------------------------------------------------------------ clic
    def _clicked(self, item, _col):
        facet = item.data(0, Qt.UserRole)
        if not facet:
            item.setExpanded(not item.isExpanded())
            return
        kind, value = facet
        add = bool(QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.MetaModifier))
        ctx = self.ctx
        f = ctx.filter.copy()
        db = ctx.lib.db
        if kind == "tab":
            {"people": self.show_people_tab, "chantiers": self.show_chantiers_tab,
             "inbox": self.show_inbox_tab}[value].emit()
            return
        if kind == "saved":
            from ..search import FilterState
            fj = db.scalar("SELECT filter_json FROM saved_searches WHERE id=?", (value,))
            ctx.set_filter(FilterState.from_json(fj))
            return
        if kind == "none":
            return
        if kind == "new_album":
            name, ok = QInputDialog.getText(self, "Nouvel album", "Nom de l'album :")
            if ok and name.strip():
                try:
                    from datetime import datetime
                    db.x("INSERT INTO albums(name, created_at) VALUES(?,?)", (name.strip(), datetime.now().timestamp()))
                except Exception:
                    QMessageBox.warning(self, "Album", "Un album porte déjà ce nom.")
                self.refresh()
            return
        if kind == "all":
            ctx.clear_filter()
            return
        if kind == "view":
            f.view = value
        elif kind == "favorite":
            f.favorite = True
        elif kind == "year":
            f.year, f.month, f.months, f.day = value, None, [], None
            f.date_from = f.date_to = None
        elif kind == "month":
            f.year, f.month, f.months, f.day = value[0], value[1], [], None
            f.date_from = f.date_to = None
        elif kind == "person":
            f.person_ids = (f.person_ids + [value]) if add and value not in f.person_ids else [value]
        elif kind == "category":
            f.categories = (f.categories + [value]) if add and value not in f.categories else [value]
            if not add:
                f.tag_ids = []
        elif kind == "tag":
            tid = db.scalar("SELECT id FROM tags WHERE name=?", (value,))
            if tid is None:
                return
            f.tag_ids = (f.tag_ids + [tid]) if add and tid not in f.tag_ids else [tid]
            if not add:
                f.categories = []
        elif kind == "chantier":
            f.chantier_id = value
        elif kind == "place":
            f.place = value
            f.bbox = None
        elif kind == "album":
            f.album_id = value
        elif kind == "camera":
            f.camera = value
        elif kind == "color":
            f.color = value
        elif kind == "media":
            f.media = value
        elif kind == "source":
            f.source = value
        elif kind == "copies":
            f.copies = True
        elif kind == "species":
            f.species_id = value
        elif kind == "annotated":
            f.annotated = True
        elif kind == "repere":
            f.repere = value
        ctx.set_filter(f)

    def _menu(self, pos):
        item = self.itemAt(pos)
        if not item:
            return
        facet = item.data(0, Qt.UserRole)
        if not facet:
            return
        kind, value = facet
        db = self.ctx.lib.db
        m = QMenu(self)
        if kind == "album":
            def rename():
                name, ok = QInputDialog.getText(self, "Renommer l'album", "Nouveau nom :")
                if ok and name.strip():
                    db.x("UPDATE albums SET name=? WHERE id=?", (name.strip(), value))
                    self.refresh()

            def delete():
                if QMessageBox.question(self, "Supprimer l'album",
                                        "Supprimer l'album ? (les photos ne sont pas supprimées)") == QMessageBox.Yes:
                    db.x("DELETE FROM albums WHERE id=?", (value,))
                    if self.ctx.filter.album_id == value:
                        self.ctx.update_filter(album_id=None)
                    self.refresh()
            m.addAction("Renommer…", rename)
            m.addAction("Supprimer l'album", delete)
        elif kind == "person":
            def rename():
                name, ok = QInputDialog.getText(self, "Nommer la personne", "Nom :")
                if ok:
                    db.x("UPDATE persons SET name=? WHERE id=?", (name.strip() or None, value))
                    self.refresh()
            m.addAction("Nommer / renommer…", rename)
            m.addAction("Ajouter au filtre (Ctrl+clic)", lambda: self.ctx.update_filter(
                person_ids=list(dict.fromkeys(self.ctx.filter.person_ids + [value]))))
        elif kind == "saved":
            def delete():
                db.x("DELETE FROM saved_searches WHERE id=?", (value,))
                self.refresh()

            def rename():
                name, ok = QInputDialog.getText(self, "Renommer", "Nouveau nom :")
                if ok and name.strip():
                    db.x("UPDATE saved_searches SET name=? WHERE id=?", (name.strip(), value))
                    self.refresh()
            m.addAction("Renommer…", rename)
            m.addAction("Supprimer l'album intelligent", delete)
        elif kind in ("tag", "category"):
            m.addAction("Ajouter au filtre (Ctrl+clic)", lambda: (self._add_modifier_click(item)))
        else:
            return
        m.exec(self.viewport().mapToGlobal(pos))

    def _add_modifier_click(self, item):
        kind, value = item.data(0, Qt.UserRole)
        f = self.ctx.filter.copy()
        if kind == "tag":
            tid = self.ctx.lib.db.scalar("SELECT id FROM tags WHERE name=?", (value,))
            if tid and tid not in f.tag_ids:
                f.tag_ids.append(tid)
        elif value not in f.categories:
            f.categories.append(value)
        self.ctx.set_filter(f)
