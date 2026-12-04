"""Dialogues V3 : timelapse, compte rendu, livre photo, notes vocales, sauvegarde, passerelle, bibliothèque partagée."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QUrl, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView)

from .. import ai_report, backup, bridge, photobook, timelapse, voice
from .actions import open_external, reveal_in_folder
from .report_dialogs import _run, company
from .workers import FuncWorker


def _save_name(parent, title, default, filt):
    p, _ = QFileDialog.getSaveFileName(parent, title, str(Path.home() / default), filt)
    return p


# =============================================================================== timelapse
class TimelapseDialog(QDialog):
    def __init__(self, ctx, ids, title="", parent=None):
        super().__init__(parent)
        self.ctx, self.ids = ctx, list(ids)
        self.setWindowTitle(f"Timelapse — {len(ids)} photo(s)")
        f = QFormLayout(self)
        f.addRow(QLabel("Une petite vidéo MP4 qui fait défiler les photos dans l'ordre chronologique."))
        self.title = QLineEdit(title)
        f.addRow("Titre (en bas de l'image) :", self.title)
        self.sec = QDoubleSpinBox()
        self.sec.setRange(0.2, 10)
        self.sec.setValue(1.0)
        self.sec.setSuffix(" s par photo")
        f.addRow("Vitesse :", self.sec)
        self.fade = QCheckBox("Fondu enchaîné")
        self.fade.setChecked(True)
        self.align = QCheckBox("Recaler les photos sur la première (cadrage stable)")
        self.align.setChecked(True)
        self.caps = QCheckBox("Afficher la date et le n° de jour")
        self.caps.setChecked(True)
        for w in (self.fade, self.align, self.caps):
            f.addRow("", w)
        self.size = QComboBox()
        for lab, s in (("Full HD 1920×1080", (1920, 1080)), ("HD 1280×720 (léger, pour l'envoi)", (1280, 720)),
                       ("Carré 1080×1080 (réseaux sociaux)", (1080, 1080)), ("Vertical 1080×1920 (téléphone)", (1080, 1920))):
            self.size.addItem(lab, s)
        f.addRow("Format :", self.size)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Créer la vidéo…")
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def go(self):
        dest = _save_name(self, "Timelapse", f"Timelapse {self.title.text() or 'chantier'}.mp4", "Vidéo MP4 (*.mp4)")
        if not dest:
            return
        lib, ids = self.ctx.lib, self.ids
        kw = dict(seconds_per_photo=self.sec.value(), fade=0.4 if self.fade.isChecked() else 0,
                  align=self.align.isChecked(), captions=self.caps.isChecked(), size=self.size.currentData(),
                  title=self.title.text().strip())
        self.accept()
        _run(self.parent(), lambda progress: timelapse.make(lib, ids, dest, progress=progress, **kw), "Timelapse créé :")


# =============================================================================== compte rendu
class CompteRenduDialog(QDialog):
    def __init__(self, ctx, cid, parent=None):
        super().__init__(parent, Qt.Window)
        self.ctx, self.cid = ctx, cid
        db = ctx.lib.db
        self.name = db.scalar("SELECT name FROM chantiers WHERE id=?", (cid,))
        self.setWindowTitle(f"Compte rendu — {self.name}")
        self.resize(900, 760)
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        days = [r[0] for r in db.q("""SELECT DISTINCT substr(taken_at,1,10) FROM photos WHERE chantier_id=? AND
                                      taken_at IS NOT NULL ORDER BY 1""", (cid,))]
        self.d0 = QDateEdit(QDate.fromString(days[-1], "yyyy-MM-dd") if days else QDate.currentDate())
        self.d1 = QDateEdit(QDate.fromString(days[-1], "yyyy-MM-dd") if days else QDate.currentDate())
        for d in (self.d0, self.d1):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd/MM/yyyy")
        row.addWidget(QLabel("Visite du"))
        row.addWidget(self.d0)
        row.addWidget(QLabel("au"))
        row.addWidget(self.d1)
        b = QPushButton("Préparer le brouillon")
        b.setObjectName("primary")
        b.clicked.connect(self.make_draft)
        row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Le brouillon reprend uniquement ce qui est enregistré : notes, notes vocales, journal, "
                                     "réserves, photos obligatoires, météo. Vous pouvez le modifier librement.")
        v.addWidget(self.text, 1)
        self.state = QLabel()
        self.state.setObjectName("understood")
        self.state.setWordWrap(True)
        v.addWidget(self.state)
        row = QHBoxLayout()
        self.ia = QPushButton("✨ Rédiger en texte suivi avec l'IA locale")
        self.ia.clicked.connect(self.rewrite)
        row.addWidget(self.ia)
        row.addStretch()
        for txt, fn in (("Copier", self.copy), ("Enregistrer en PDF…", self.pdf), ("Enregistrer en texte…", self.txt),
                        ("Fermer", self.close)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        llm = ai_report.LocalLLM.get()
        app = ctx.app_settings
        if app.get("redaction_engine") == "gemini":
            self.ia.setText("✨ Rédiger en texte suivi avec Gemini")
            if not (app.get("gemini_key") or "").strip():
                self.ia.setEnabled(False)
                self.state.setText("Rédaction par Gemini : collez d'abord votre clé dans Réglages ▸ Ordinateur et IA. "
                                   "Le brouillon structuré reste disponible.")
            else:
                self.state.setText("Rédaction par Gemini : seul le texte ci-dessus est envoyé à Google (aucune photo). "
                                   "Relisez toujours le texte rédigé.")
        elif not llm.installed():
            self.ia.setEnabled(False)
            self.state.setText("Rédaction par IA locale : option non installée (relancez l'installation et répondez « o » "
                               "à « rédaction des comptes rendus »), ou choisissez Gemini dans Réglages ▸ Ordinateur "
                               "et IA. Le brouillon structuré reste disponible.")
        elif not llm.model_file(app):
            from .. import perf
            size = "≈ 1 Go" if perf.is_light(app) else "≈ 2 Go"
            self.state.setText(f"Rédaction par IA locale : le modèle ({size}) sera téléchargé une seule fois au premier "
                               "usage.")
        self.make_draft()

    def make_draft(self):
        f = ai_report.facts(self.ctx.lib, self.cid, self.d0.date().toString("yyyy-MM-dd"),
                            self.d1.date().toString("yyyy-MM-dd"))
        self.text.setPlainText(ai_report.draft(f))

    def rewrite(self):
        src = self.text.toPlainText()
        self.ia.setEnabled(False)
        self.state.setText("Rédaction en cours par Gemini…" if self.ctx.app_settings.get("redaction_engine") == "gemini"
                           else "Rédaction en cours sur l'ordinateur (30 s à quelques minutes)…")
        app_settings = self.ctx.app_settings
        self._w = FuncWorker(lambda progress, cancel: ai_report.LocalLLM.get().rewrite(src, app_settings))
        self._w.finished_ok.connect(lambda t: (self.text.setPlainText(t), self.ia.setEnabled(True),
                                               self.state.setText("Texte rédigé par l'IA : relisez-le avant envoi.")))
        self._w.failed.connect(lambda e: (self.ia.setEnabled(True), self.state.setText(
            "Échec : " + e.strip().splitlines()[-1].split(": ", 1)[-1])))
        self._w.start()

    def copy(self):
        QApplication.clipboard().setText(self.text.toPlainText())

    def txt(self):
        p = _save_name(self, "Compte rendu", f"Compte rendu - {self.name}.txt", "Texte (*.txt)")
        if p:
            Path(p).write_text(self.text.toPlainText(), encoding="utf-8")

    def pdf(self):
        p = _save_name(self, "Compte rendu", f"Compte rendu - {self.name}.pdf", "PDF (*.pdf)")
        if not p:
            return
        from reportlab.platypus import Paragraph, Spacer
        from ..reports import _Builder, _esc
        B = _Builder(self.ctx.lib, company(self.ctx), f"Compte rendu — {self.name}")
        story = []
        for line in self.text.toPlainText().splitlines():
            if not line.strip():
                story.append(Spacer(1, 6))
            elif line.isupper() or line.startswith("COMPTE RENDU"):
                story.append(Paragraph(_esc(line), B.st["h1"]))
            elif len(line) < 40 and line[:2].strip().rstrip(".").isdigit():
                story.append(Paragraph(_esc(line), B.st["h2"]))
            else:
                story.append(Paragraph(_esc(line), B.st["n"]))
        B.build(p, story)
        open_external(p)


# =============================================================================== livre photo
class PhotobookDialog(QDialog):
    def __init__(self, ctx, ids, title="Notre album", parent=None):
        super().__init__(parent)
        self.ctx, self.ids = ctx, list(ids)
        self.setWindowTitle(f"Livre photo — {len(ids)} photo(s)")
        f = QFormLayout(self)
        f.addRow(QLabel("Un PDF prêt à imprimer (CEWE, Photobox, imprimeur…), mis en page automatiquement."))
        self.title = QLineEdit(title)
        self.sub = QLineEdit()
        self.fmt = QComboBox()
        for k, lab in (("a4_paysage", "A4 paysage (29,7 × 21 cm)"), ("carre_21", "Carré 21 × 21 cm"),
                       ("carre_30", "Carré 30 × 30 cm"), ("a4_portrait", "A4 portrait")):
            self.fmt.addItem(lab, k)
        self.bleed = QCheckBox("Fond perdu de 3 mm (demandé par la plupart des imprimeurs)")
        self.bleed.setChecked(True)
        self.caps = QCheckBox("Légendes (date, lieu, note)")
        self.caps.setChecked(True)
        f.addRow("Titre :", self.title)
        f.addRow("Sous-titre :", self.sub)
        f.addRow("Format :", self.fmt)
        f.addRow("", self.bleed)
        f.addRow("", self.caps)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Créer le livre…")
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def go(self):
        dest = _save_name(self, "Livre photo", f"{self.title.text() or 'Livre photo'}.pdf", "PDF (*.pdf)")
        if not dest:
            return
        lib, ids = self.ctx.lib, self.ids
        kw = dict(title=self.title.text(), subtitle=self.sub.text(), fmt=self.fmt.currentData(),
                  bleed=self.bleed.isChecked(), captions=self.caps.isChecked())
        self.accept()
        _run(self.parent(), lambda progress: photobook.build(lib, ids, dest, progress=progress, **kw), "Livre photo créé :")


# =============================================================================== notes vocales (panneau)
class VoicePanel(QWidget):
    changed = Signal()

    def __init__(self, ctx, pid, parent=None):
        super().__init__(parent)
        self.ctx, self.pid = ctx, pid
        self.rec = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        for n in voice.for_photo(ctx.lib, pid):
            box = QHBoxLayout()
            play = QPushButton("▶")
            play.setFixedWidth(34)
            play.setToolTip("Écouter")
            play.clicked.connect(lambda _=False, p=n["path"]: open_external(p))
            box.addWidget(play)
            when = datetime.fromtimestamp(n["recorded_at"]).strftime("%d/%m %H:%M") if n["recorded_at"] else ""
            txt = n["transcript"] if n["transcript"] is not None else "(transcription en attente)"
            lab = QLabel(f"<small>{when}</small> « {txt} »")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            box.addWidget(lab, 1)
            rm = QPushButton("✕")
            rm.setFixedWidth(28)
            rm.clicked.connect(lambda _=False, vid=n["id"]: (voice.delete(ctx.lib, vid), self.changed.emit()))
            box.addWidget(rm)
            v.addLayout(box)
        row = QHBoxLayout()
        self.rec_btn = QPushButton("🎙 Enregistrer")
        self.rec_btn.setCheckable(True)
        self.rec_btn.toggled.connect(self.record)
        imp = QPushButton("Importer un mémo…")
        imp.clicked.connect(self.import_file)
        row.addWidget(self.rec_btn)
        row.addWidget(imp)
        v.addLayout(row)

    def import_file(self):
        exts = " ".join(f"*{e}" for e in sorted(voice.AUDIO_EXT))
        f, _ = QFileDialog.getOpenFileName(self, "Mémo vocal", str(Path.home()), f"Audio ({exts})")
        if f:
            voice.attach(self.ctx.lib, f, self.pid)
            self._transcribe()

    def record(self, on):
        try:
            from PySide6.QtMultimedia import QAudioInput, QMediaCaptureSession, QMediaFormat, QMediaRecorder
        except Exception:
            QMessageBox.information(self, "Micro", "Enregistrement indisponible sur cet ordinateur.")
            self.rec_btn.setChecked(False)
            return
        if on:
            self._file = Path(self.ctx.lib.dir) / "voice" / f"enregistrement_{int(time.time())}.m4a"
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self.session = QMediaCaptureSession()
            self.audio_in = QAudioInput()
            self.session.setAudioInput(self.audio_in)
            self.rec = QMediaRecorder()
            fmt = QMediaFormat()
            fmt.setFileFormat(QMediaFormat.MPEG4Audio)
            fmt.setAudioCodec(QMediaFormat.AudioCodec.AAC)
            self.rec.setMediaFormat(fmt)
            self.session.setRecorder(self.rec)
            self.rec.setOutputLocation(QUrl.fromLocalFile(str(self._file)))
            self.rec.record()
            self.rec_btn.setText("⏹ Arrêter")
        elif self.rec is not None:
            self.rec.stop()
            self.rec_btn.setText("🎙 Enregistrer")
            QApplication.processEvents()
            out = Path(self.rec.actualLocation().toLocalFile() or self._file)
            if out.exists() and out.stat().st_size > 0:
                voice.attach(self.ctx.lib, str(out), self.pid, when=time.time())
                try:
                    out.unlink()
                except OSError:
                    pass
                self._transcribe()
            self.rec = None

    def _transcribe(self):
        lib = self.ctx.lib
        self._w = FuncWorker(lambda progress, cancel: voice.transcribe_pending(lib, progress, cancel), lib=lib)
        self._w.finished_ok.connect(lambda _: self.changed.emit())
        self._w.failed.connect(lambda _: self.changed.emit())
        self._w.start()
        self.changed.emit()


# =============================================================================== passerelle
class BridgeDialog(QDialog):
    def __init__(self, ctx, cid, selected=(), parent=None):
        super().__init__(parent)
        self.ctx, self.cid, self.sel = ctx, cid, list(selected)
        name = ctx.lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (cid,))
        self.setWindowTitle(f"Envoyer vers un autre logiciel — {name}")
        f = QFormLayout(self)
        self.kind = QComboBox()
        self.kind.addItem("Dossier chantier complet (chantier.json + photos + plans + CSV)", "package")
        self.kind.addItem("Photos pour la 3D / photogrammétrie (Relief3D) — originaux + positions.csv", "3d")
        f.addRow("Contenu :", self.kind)
        self.size = QComboBox()
        for lab, v in (("Photos réduites 2048 px (léger)", 2048), ("Photos originales", None), ("1024 px (très léger)", 1024)):
            self.size.addItem(lab, v)
        f.addRow("Taille des photos :", self.size)
        self.zip = QCheckBox("Compresser en .zip")
        f.addRow("", self.zip)
        self.only = QCheckBox(f"Seulement les {len(self.sel)} photo(s) sélectionnée(s) (3D)")
        self.only.setVisible(bool(self.sel))
        self.only.setChecked(bool(self.sel))
        f.addRow("", self.only)
        row = QHBoxLayout()
        self.folder = QLineEdit(str(Path.home() / "Desktop"))
        b = QPushButton("…")
        b.clicked.connect(lambda: self.folder.setText(QFileDialog.getExistingDirectory(self, "Dossier", self.folder.text())
                                                      or self.folder.text()))
        row.addWidget(self.folder)
        row.addWidget(b)
        f.addRow("Dans :", row)
        hint = QLabel("Le format chantier.json est décrit dans le guide : vos autres logiciels (devis, AquaSol…) "
                      "peuvent le lire, et PhotoMaster sait importer une fiche chantier JSON en retour.")
        hint.setWordWrap(True)
        hint.setObjectName("understood")
        f.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def go(self):
        lib, cid, folder = self.ctx.lib, self.cid, self.folder.text()
        if self.kind.currentData() == "package":
            size, z = self.size.currentData(), self.zip.isChecked()
            fn = lambda progress: bridge.export_package(lib, cid, folder, size, make_zip=z, progress=progress)  # noqa
        else:
            ids = self.sel if self.only.isChecked() else [r[0] for r in lib.db.q(
                "SELECT id FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0 AND media_type='photo'", (cid,))]
            name = lib.db.scalar("SELECT name FROM chantiers WHERE id=?", (cid,))
            dest = Path(folder) / f"{bridge._safe(name)} - photos 3D"
            fn = lambda progress: bridge.export_photogrammetry(lib, ids, dest, progress=progress)  # noqa
        self.accept()
        _run(self.parent(), fn, "Export terminé :", open_path=False)


# =============================================================================== sauvegarde (onglet des réglages)
class BackupWidget(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        app = ctx.app_settings
        f = QFormLayout(self)
        f.addRow(QLabel("Sauvegarde automatique de la base (étiquettes, personnes, chantiers, réserves, journal…) "
                        "vers un disque externe ou un NAS. Les 10 dernières sauvegardes sont conservées."))
        row = QHBoxLayout()
        self.dir = QLineEdit(app.get("backup_dir") or "")
        self.dir.setPlaceholderText("Dossier sur un disque externe ou un NAS")
        b = QPushButton("…")
        b.clicked.connect(lambda: self.dir.setText(QFileDialog.getExistingDirectory(self, "Dossier", self.dir.text())
                                                   or self.dir.text()))
        row.addWidget(self.dir)
        row.addWidget(b)
        f.addRow("Destination :", row)
        self.every = QSpinBox()
        self.every.setRange(0, 90)
        self.every.setSpecialValueText("jamais")
        self.every.setSuffix(" jour(s)")
        self.every.setValue(int(app.get("backup_every_days", 7)))
        f.addRow("Tous les :", self.every)
        self.mirror = QCheckBox("Copier aussi les photos originales (miroir : seuls les nouveaux fichiers sont copiés)")
        self.mirror.setChecked(bool(app.get("backup_mirror")))
        f.addRow("", self.mirror)
        last = app.get("backup_last") or 0
        f.addRow("Dernière sauvegarde :", QLabel(datetime.fromtimestamp(last).strftime("%d/%m/%Y %H:%M") if last else "jamais"))
        b = QPushButton("Sauvegarder maintenant")
        b.clicked.connect(self.run_now)
        f.addRow("", b)
        g = QGroupBox("Contrôle d'intégrité des photos")
        gf = QFormLayout(g)
        gf.addRow(QLabel("Relit chaque photo et compare son empreinte à celle de l'import : détecte les fichiers abîmés "
                         "(disque qui faiblit) ou illisibles."))
        self.integ = QSpinBox()
        self.integ.setRange(0, 365)
        self.integ.setSpecialValueText("jamais")
        self.integ.setSuffix(" jour(s)")
        self.integ.setValue(int(app.get("integrity_every_days", 30)))
        gf.addRow("Tous les :", self.integ)
        b = QPushButton("Vérifier maintenant")
        b.clicked.connect(self.check_now)
        gf.addRow("", b)
        f.addRow(g)

    def values(self):
        return {"backup_dir": self.dir.text().strip(), "backup_every_days": self.every.value(),
                "backup_mirror": self.mirror.isChecked(), "integrity_every_days": self.integ.value()}

    def run_now(self):
        if not self.dir.text().strip():
            QMessageBox.information(self, "Sauvegarde", "Choisissez d'abord un dossier de destination.")
            return
        lib, d, m, app = self.ctx.lib, self.dir.text().strip(), self.mirror.isChecked(), self.ctx.app_settings

        def job(progress):
            r = backup.run_backup(lib, d, m, progress)
            app["backup_last"] = time.time()
            return f"{r['base']}" + (f"\n{r['copied']} photo(s) copiée(s), {r['skipped']} déjà à jour" if m else "")
        _run(self, job, "Sauvegarde terminée :", open_path=False)

    def check_now(self):
        lib, app = self.ctx.lib, self.ctx.app_settings

        def job(progress):
            r = backup.check_integrity(lib, progress)
            app["integrity_last"] = time.time()
            return (f"{r['ok']} photo(s) intacte(s), {len(r['corrompue'])} abîmée(s), {len(r['illisible'])} illisible(s)."
                    + ("\nVoir « Fichiers abîmés » dans la barre de gauche." if r["corrompue"] or r["illisible"] else ""))
        _run(self, job, "Contrôle terminé :", open_path=False)


# =============================================================================== bibliothèque partagée
class SharedLibraryDialog(QDialog):
    """Ouvrir une bibliothèque existante (sur le NAS) et indiquer comment ce poste voit les photos."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Ouvrir une bibliothèque existante / partagée")
        self.resize(720, 460)
        f = QFormLayout(self)
        f.addRow(QLabel("Choisissez le dossier d'une bibliothèque PhotoMaster (celui qui contient database.sqlite), par "
                        "exemple sur le NAS. Un seul poste à la fois peut la modifier ; les autres l'ouvrent en lecture."))
        row = QHBoxLayout()
        self.dir = QLineEdit()
        b = QPushButton("…")
        b.clicked.connect(self.pick)
        row.addWidget(self.dir)
        row.addWidget(b)
        f.addRow("Dossier :", row)
        self.name = QLineEdit()
        f.addRow("Nom ici :", self.name)
        self.kind = QComboBox()
        self.kind.addItems(["chantier", "famille"])
        f.addRow("Type :", self.kind)
        self.shared = QCheckBox("Bibliothèque partagée entre plusieurs postes (verrou + mode compatible réseau)")
        self.shared.setChecked(True)
        f.addRow("", self.shared)
        f.addRow(QLabel("Si les photos sont vues sous un autre chemin sur ce poste (ex. \\\\NAS\\photos sur Windows, "
                        "/Volumes/photos sur Mac), indiquez la correspondance :"))
        self.maps = QTableWidget(3, 2)
        self.maps.setHorizontalHeaderLabels(["Chemin enregistré dans la base", "Chemin sur ce poste"])
        self.maps.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        f.addRow(self.maps)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.ok)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def pick(self):
        d = QFileDialog.getExistingDirectory(self, "Bibliothèque PhotoMaster", str(Path.home()))
        if not d:
            return
        self.dir.setText(d)
        if not self.name.text():
            self.name.setText(Path(d).name)
        # chemins enregistrés : on propose les dossiers surveillés
        try:
            import json
            folders = json.loads((Path(d) / "settings.json").read_text(encoding="utf-8")).get("folders", [])
            for i, fo in enumerate(folders[:3]):
                self.maps.setItem(i, 0, QTableWidgetItem(fo))
                if Path(fo).exists():
                    self.maps.setItem(i, 1, QTableWidgetItem(fo))
        except Exception:
            pass

    def ok(self):
        d = Path(self.dir.text())
        if not (d / "database.sqlite").exists():
            QMessageBox.warning(self, "Bibliothèque", "Ce dossier ne contient pas de bibliothèque PhotoMaster (database.sqlite).")
            return
        name = self.name.text().strip() or d.name
        app = self.ctx.app_settings
        if app.library_entry(name):
            QMessageBox.warning(self, "Bibliothèque", "Ce nom est déjà utilisé.")
            return
        app.data["libraries"].append({"name": name, "path": str(d), "kind": self.kind.currentText(),
                                      "shared": self.shared.isChecked()})
        maps = []
        for i in range(self.maps.rowCount()):
            a, b = self.maps.item(i, 0), self.maps.item(i, 1)
            if a and b and a.text().strip() and b.text().strip() and a.text().strip() != b.text().strip():
                maps.append([a.text().strip(), b.text().strip()])
        pm = dict(app.get("path_maps") or {})
        pm[str(d)] = maps
        app.data["path_maps"] = pm
        app.save()
        self.lib_name = name
        self.accept()
