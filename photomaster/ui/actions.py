"""Actions sur une sélection de photos (menu contextuel, visionneuse, barre d'outils)."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMenu, QMessageBox, QProgressDialog

from .. import duplicates
from ..chantiers import PHASES, set_manual
from .dialogs import ChantierDialog, ExportDialog, NoteDialog, TagEditorDialog, ask_yes_no


def reveal_in_folder(path: str):
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        elif sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.Popen(["xdg-open", str(Path(path).parent)])
    except Exception:
        pass


def open_external(path: str):
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
        elif sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


class PhotoActions(QObject):
    open_viewer = Signal(int)
    changed = Signal()                  # la base a changé → rafraîchir
    place_on_map = Signal(list)         # positionner à la main sur la carte
    new_reserve = Signal(list, int)     # photos, chantier

    def __init__(self, ctx, parent_widget):
        super().__init__(parent_widget)
        self.ctx = ctx
        self.w = parent_widget

    @property
    def db(self):
        return self.ctx.lib.db

    # ------------------------------------------------------------------ menu
    def build_menu(self, ids: list[int], menu: QMenu | None = None) -> QMenu:
        m = menu or QMenu(self.w)
        if not ids:
            return m
        n = len(ids)
        one = n == 1
        rejected_view = self.ctx.filter.view == "rejected"
        if one:
            m.addAction("Ouvrir", lambda: self.open_viewer.emit(ids[0]))
        if not self.ctx.can_modify:
            # profil enfant ou bibliothèque en lecture seule : consultation et exports seulement
            if one:
                m.addAction("🔍 Photos similaires", lambda: self.find_similar(ids[0]))
            if not self.ctx.is_child:
                m.addAction(f"⤓ Exporter {n} photo(s)…", lambda: self.export(ids))
                m.addAction("🌐 Galerie web à envoyer…", lambda: self.gallery(ids))
                if n >= 2:
                    m.addAction(f"📖 Livre photo de {n} photos…", lambda: self.photobook(ids))
            return m
        fav = all(self.db.scalar("SELECT favorite FROM photos WHERE id=?", (i,)) for i in ids)
        m.addAction("☆ Retirer des favoris" if fav else "★ Ajouter aux favoris", lambda: self.set_favorite(ids, not fav))
        rate = m.addMenu("Note")
        for k in range(6):
            rate.addAction("Aucune" if k == 0 else "★" * k, lambda k=k: self.set_rating(ids, k))
        m.addSeparator()
        if one:
            p1 = self.db.photo(ids[0])
            m.addAction("✏️ Annoter (flèches, cotes, mesure, flou)…", lambda: self.annotate(ids[0]))
            if p1["media_type"] == "photo":
                m.addAction("🎨 Retoucher (copie)…", lambda: self.edit(ids[0]))
            if p1["is_pano"]:
                m.addAction("🌐 Vue 360°", lambda: self.pano(ids[0]))
            if p1["copy_of"]:
                m.addAction("♊ Ouvrir l'original de cette copie", lambda: self.open_viewer.emit(p1["copy_of"]))
            m.addAction("🎙 Ajouter un mémo vocal…", lambda: self.add_voice(ids[0]))
        if n == 2:
            m.addAction("⇆ Comparer ces 2 photos (avant / après)", lambda: self.compare(ids[0], ids[1]))
        m.addAction("🏷️ Étiquettes…", lambda: self.edit_tags(ids))
        m.addAction("✎ Note / phase de chantier…", lambda: self.edit_note(ids))
        # albums
        am = m.addMenu("🗂️ Ajouter à un album")
        for r in self.db.q("SELECT id, name FROM albums ORDER BY name COLLATE NOCASE"):
            am.addAction(r["name"], lambda aid=r["id"]: self.add_to_album(ids, aid))
        am.addSeparator()
        am.addAction("Nouvel album…", lambda: self.add_to_album(ids, None))
        if self.ctx.filter.album_id:
            m.addAction("Retirer de cet album", lambda: self.remove_from_album(ids, self.ctx.filter.album_id))
        # chantiers
        cm = m.addMenu("🏗️ Chantier")
        for r in self.db.q("SELECT id, name FROM chantiers ORDER BY created_at DESC LIMIT 25"):
            cm.addAction(r["name"], lambda cid=r["id"]: self.set_chantier(ids, cid))
        cm.addSeparator()
        cm.addAction("Nouveau chantier avec ces photos…", lambda: self.new_chantier(ids))
        cm.addAction("Détacher du chantier", lambda: self.set_chantier(ids, None))
        cm.addAction("Rattachement automatique", lambda: self.auto_chantier(ids))
        pm = m.addMenu("Phase")
        for ph in PHASES:
            pm.addAction(ph or "Aucune", lambda ph=ph: self.set_phase(ids, ph or None))
        cids = {self.db.scalar("SELECT chantier_id FROM photos WHERE id=?", (i,)) for i in ids}
        if len(cids) == 1 and None not in cids:
            m.addAction("⚠️ Créer une réserve avec ces photos…", lambda c=cids.pop(): self.new_reserve.emit(ids, c))
        m.addAction("📍 Repère (même point de vue)…", lambda: self.set_repere(ids))
        sm = m.addMenu("🌿 Espèce végétale")
        from .. import species as _sp
        for r in _sp.used(self.ctx.lib)[:15]:
            act = sm.addAction(("⚠ " if r["invasive"] else "") + _sp.label(r),
                               lambda sid=r["id"]: self.add_species(ids, sid))
        sm.addSeparator()
        sm.addAction("Choisir ou retirer une espèce…", lambda: self.choose_species(ids))
        priv = all(self.db.scalar("SELECT COALESCE(private,0) FROM photos WHERE id=?", (i,)) for i in ids)
        m.addAction("🔓 Rendre visible par les enfants" if priv else "🔒 Rendre privée (masquée aux enfants)",
                    lambda: self.set_private(ids, not priv))
        gm = m.addMenu("🌍 Position")
        gm.addAction("Placer sur la carte…", lambda: self.place_on_map.emit(ids))
        gm.addAction("Estimer d'après les photos voisines", lambda: self.geo_neighbors(ids))
        gm.addAction("Effacer la position estimée", lambda: self.clear_geo(ids))
        m.addSeparator()
        if one:
            m.addAction("🔍 Photos similaires", lambda: self.find_similar(ids[0]))
            m.addAction("📂 Afficher dans le dossier",
                        lambda: reveal_in_folder(self.ctx.lib.real_path(self.db.photo(ids[0])["path"])))
            m.addAction("Ouvrir avec l'application par défaut",
                        lambda: open_external(self.ctx.lib.real_path(self.db.photo(ids[0])["path"])))
        m.addAction(f"⤓ Exporter {n} photo(s)…", lambda: self.export(ids))
        m.addAction("🌐 Galerie web à envoyer…", lambda: self.gallery(ids))
        if n >= 2:
            m.addAction(f"🎞 Timelapse de {n} photos…", lambda: self.timelapse(ids))
            m.addAction(f"📖 Livre photo de {n} photos…", lambda: self.photobook(ids))
        om = m.addMenu("Plus")
        om.addAction("Lire le texte des photos (OCR)", lambda: self.run_ocr(ids))
        om.addAction("Écrire les métadonnées XMP", lambda: self.write_xmp(ids))
        om.addAction("Réanalyser", lambda: self.reanalyze(ids))
        m.addSeparator()
        if rejected_view:
            m.addAction("↩ Restaurer", lambda: self.restore(ids))
            m.addAction("🗑️ Supprimer définitivement (corbeille du système)…", lambda: self.empty_trash(ids))
        else:
            m.addAction("🗑️ Mettre à la corbeille de PhotoMaster", lambda: self.reject(ids))
        return m

    # ------------------------------------------------------------------ actions
    def _done(self):
        self.changed.emit()

    def set_favorite(self, ids, value: bool):
        self.db.set_many(ids, favorite=1 if value else 0)
        self._done()

    def toggle_favorite(self, ids):
        fav = all(self.db.scalar("SELECT favorite FROM photos WHERE id=?", (i,)) for i in ids)
        self.set_favorite(ids, not fav)

    def set_rating(self, ids, k):
        self.db.set_many(ids, rating=k)
        self._done()

    def edit_tags(self, ids):
        TagEditorDialog(self.ctx, ids, self.w).exec()
        self._done()

    def edit_note(self, ids):
        if NoteDialog(self.ctx, ids, self.w).exec():
            self._done()

    def set_phase(self, ids, phase):
        self.db.set_many(ids, phase=phase)
        self._done()

    def add_to_album(self, ids, album_id):
        if album_id is None:
            name, ok = QInputDialog.getText(self.w, "Nouvel album", "Nom de l'album :")
            if not ok or not name.strip():
                return
            r = self.db.q1("SELECT id FROM albums WHERE name=?", (name.strip(),))
            album_id = r[0] if r else self.db.x("INSERT INTO albums(name, created_at) VALUES(?,?)",
                                                (name.strip(), datetime.now().timestamp())).lastrowid
        now = datetime.now().timestamp()
        self.db.xm("INSERT OR IGNORE INTO album_photos(album_id, photo_id, added_at) VALUES(?,?,?)",
                   [(album_id, i, now) for i in ids])
        self._done()

    def remove_from_album(self, ids, album_id):
        self.db.xm("DELETE FROM album_photos WHERE album_id=? AND photo_id=?", [(album_id, i) for i in ids])
        self._done()

    def set_chantier(self, ids, cid):
        set_manual(self.ctx.lib, ids, cid)
        self._done()

    def auto_chantier(self, ids):
        self.db.set_many(ids, chantier_manual=0)
        from ..chantiers import auto_assign
        auto_assign(self.ctx.lib)
        self._done()

    def new_chantier(self, ids):
        if ChantierDialog(self.ctx, None, ids, self.w).exec():
            self._done()

    def find_similar(self, pid):
        f = self.ctx.filter.copy()
        from ..search import FilterState
        f = FilterState(similar_to=pid, similar_label=self.db.photo(pid)["filename"])
        self.ctx.set_filter(f)

    def export(self, ids):
        d = ExportDialog(len(ids), self.w)
        if not d.exec():
            return
        v = d.values()
        from ..export import export_photos
        prog = QProgressDialog("Export en cours…", "Annuler", 0, len(ids), self.w)
        prog.setWindowTitle("Export")
        prog.setMinimumDuration(300)
        cancelled = []

        def progress(_s, a, b):
            prog.setValue(a)
            if prog.wasCanceled():
                raise KeyboardInterrupt

        try:
            done, errors = export_photos(self.ctx.lib, ids, v["folder"], v["max_side"], v["quality"],
                                         v["rename_by_date"], progress, v["use_annotated"], v["stamp"], v["anonymize"])
        except KeyboardInterrupt:
            cancelled.append(True)
            done, errors = 0, []
        prog.close()
        if not cancelled:
            msg = f"{done} photo(s) exportée(s) dans :\n{v['folder']}"
            if errors:
                msg += "\n\nErreurs :\n" + "\n".join(errors[:10])
            QMessageBox.information(self.w, "Export", msg)
            reveal_in_folder(v["folder"])

    def reanalyze(self, ids):
        self.db.set_many(ids, stage=0, faces_done=0, ai_sig=None, description=None, error=None)
        self.db.xm("DELETE FROM embeddings WHERE photo_id=?", [(i,) for i in ids])
        self.db.xm("DELETE FROM faces WHERE photo_id=? AND locked=0", [(i,) for i in ids])
        for i in ids:
            self.ctx.thumbs.invalidate(str(i))
        self._done()
        if hasattr(self.w, "start_analysis"):
            self.w.start_analysis(scan=False)

    def reject(self, ids):
        duplicates.reject(self.ctx.lib, ids, "manuel")
        self._done()

    def restore(self, ids):
        duplicates.restore(self.ctx.lib, ids)
        self._done()

    def empty_trash(self, ids):
        if not ask_yes_no(self.w, "Supprimer définitivement",
                          f"Envoyer {len(ids)} fichier(s) dans la corbeille de l'ordinateur ?\n\n"
                          "Ils resteront récupérables depuis la corbeille du système tant qu'elle n'est pas vidée."):
            return
        done, errors = duplicates.empty_trash(self.ctx.lib, ids)
        msg = f"{done} fichier(s) envoyé(s) à la corbeille du système."
        if errors:
            msg += "\n\nErreurs :\n" + "\n".join(errors[:10])
        QMessageBox.information(self.w, "Corbeille", msg)
        self._done()

    # ------------------------------------------------------------------ V2
    def annotate(self, pid):
        from .annotator import AnnotationEditor
        d = AnnotationEditor(self.ctx.lib, pid, self.w)
        d.exec()
        if d.changed:
            self.ctx.thumbs.invalidate(str(pid))
            self._done()

    def compare(self, a, b):
        from .compare import CompareDialog
        d = CompareDialog(self.ctx, a, b, None, self.w)
        d.show()

    def set_repere(self, ids):
        existing = [r[0] for r in self.db.q("SELECT DISTINCT repere FROM photos WHERE repere IS NOT NULL ORDER BY 1")]
        cur = self.db.scalar("SELECT repere FROM photos WHERE id=?", (ids[0],)) or ""
        name, ok = QInputDialog.getItem(self.w, "Repère", "Nom du point de vue (ex. « Bassin depuis le portail »)\n"
                                        "— vide pour retirer :", [cur] + [e for e in existing if e != cur], 0, True)
        if ok:
            self.db.set_many(ids, repere=name.strip() or None)
            self._done()

    def geo_neighbors(self, ids):
        from .. import geotag
        mins = float(self.ctx.lib.settings.get("geo_neighbor_minutes", 15))
        n = geotag.from_neighbors(self.ctx.lib, mins, ids)
        QMessageBox.information(self.w, "Position", f"{n} photo(s) positionnée(s) d'après les photos prises "
                                                    f"à moins de {mins:.0f} min.")
        self._done()

    def clear_geo(self, ids):
        rows = [i for i in ids if self.db.scalar("SELECT geo_source FROM photos WHERE id=?", (i,)) in
                ("gpx", "voisine", "manuel")]
        self.db.set_many(rows, lat=None, lon=None, alt=None, geo_source=None, place_city=None, place_dept=None,
                         place_region=None, place_country=None, place_poi=None)
        QMessageBox.information(self.w, "Position", f"{len(rows)} position(s) estimée(s) effacée(s). "
                                                    "Les positions GPS d'origine ne sont jamais effacées.")
        self._done()

    def gallery(self, ids):
        from .report_dialogs import GalleryDialog
        GalleryDialog(self.ctx, ids, "Photos", self.w).exec()

    def run_ocr(self, ids):
        from .. import ocr
        if not ocr.OcrEngine.get().available():
            QMessageBox.information(self.w, "OCR", "Le module de lecture du texte n'est pas installé "
                                                   "(rapidocr_onnxruntime).")
            return
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt as _Qt
        QApplication.setOverrideCursor(_Qt.WaitCursor)
        try:
            ocr.run(self.ctx.lib, ids=ids)
        finally:
            QApplication.restoreOverrideCursor()
        txt = self.db.scalar("SELECT ocr_text FROM photos WHERE id=?", (ids[0],)) or "(aucun texte trouvé)"
        QMessageBox.information(self.w, "Texte lu", txt[:1500])
        self._done()

    def write_xmp(self, ids):
        from .. import xmp
        mode = self.ctx.lib.settings.get("xmp_mode", "off")
        if mode == "off":
            mode = "sidecar"
        res = xmp.write_many(self.ctx.lib, ids, mode)
        msg = f"{res['sidecar']} fichier(s) annexe(s) .xmp, {res['embed']} JPEG mis à jour."
        if res["errors"]:
            msg += "\n\n" + "\n".join(res["errors"][:8])
        QMessageBox.information(self.w, "Métadonnées XMP", msg)

    # ------------------------------------------------------------------ V3
    def edit(self, pid):
        from .edit_dialog import EditDialog
        d = EditDialog(self.ctx.lib, pid, self.w)
        d.exec()
        if d.saved:
            self._done()

    def pano(self, pid):
        from .pano_view import PanoDialog
        d = PanoDialog(self.ctx.lib, pid, self.w)
        d.setAttribute(Qt.WA_DeleteOnClose)
        d.show()

    def timelapse(self, ids):
        from .v3_dialogs import TimelapseDialog
        rep = self.db.scalar("SELECT repere FROM photos WHERE id=?", (ids[0],)) or ""
        TimelapseDialog(self.ctx, ids, rep, self.w).exec()

    def photobook(self, ids):
        from .v3_dialogs import PhotobookDialog
        PhotobookDialog(self.ctx, ids, "Notre album", self.w).exec()

    def add_species(self, ids, sid):
        from .. import species
        species.add(self.ctx.lib, ids, sid)
        self._done()

    def choose_species(self, ids):
        from .v31_dialogs import SpeciesDialog
        if SpeciesDialog(self.ctx, ids, self.w).exec():
            self._done()

    def set_private(self, ids, value: bool):
        self.db.set_many(ids, private=1 if value else 0)
        self._done()

    def add_voice(self, pid):
        from .. import voice
        exts = " ".join(f"*{e}" for e in sorted(voice.AUDIO_EXT))
        f, _ = QFileDialog.getOpenFileName(self.w, "Mémo vocal", str(Path.home()), f"Audio ({exts})")
        if not f:
            return
        voice.attach(self.ctx.lib, f, pid)
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            n = voice.transcribe_pending(self.ctx.lib)
        finally:
            QApplication.restoreOverrideCursor()
        t = self.db.scalar("SELECT transcript FROM voice_notes WHERE photo_id=? ORDER BY id DESC", (pid,))
        QMessageBox.information(self.w, "Mémo vocal", f"Mémo ajouté.\n\nTranscription : {t}" if n and t else
                                "Mémo ajouté. La transcription nécessite le module de reconnaissance vocale "
                                "(voir le guide d'installation).")
        self._done()
