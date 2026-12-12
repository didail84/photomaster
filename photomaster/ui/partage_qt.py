"""
Partager (socle 3.3, version Qt / PySide6) — commun à PhytoQuant, PhotoMaster et TrailMaster Pro.

  envoyer(parent, logiciel, titre, texte, fichiers)   WhatsApp ou mail (pièce jointe en brouillon Outlook sous Windows)
  imprimer(parent, logiciel, widget)                   impression de l'écran avec en-tête et mention ©
  pdf_ecran(logiciel, widget, titre) -> Path           PDF de l'écran (rangé dans Documents/Didail/Envois)
  numeriser(parent, logiciel, dossier) -> [Path]       scanner de l'ordinateur ou fichier, PDF multipage
  documents(parent, logiciel, dossier)                 pièces jointes par dossier

Mêmes fichiers que les logiciels du socle JavaScript : Documents/Didail/contacts.json, Envois, Pièces jointes,
Numérisations. Aucune dépendance en plus de PySide6 (Pillow, s'il est là, améliore le rendu « document »).
"""
from __future__ import annotations

import base64
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QVBoxLayout, QWidget)

MENTION = "© DIDIER BELTRAN — Toute reproduction et modification du logiciel est interdite."
EXT_DOC = re.compile(r"\.(pdf|jpe?g|png|tiff?|bmp|heic|webp)$", re.I)


# ---------------------------------------------------------------- chemins
def racine() -> Path:
    if os.environ.get("DIDAIL_RACINE"):
        return Path(os.environ["DIDAIL_RACINE"])
    try:
        from PySide6.QtCore import QStandardPaths
        d = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        if d:
            return Path(d) / "Didail"
    except Exception:  # noqa: BLE001
        pass
    return Path.home() / "Documents" / "Didail"


def nom_sur(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^\w.-]+", "_", s)[:80] or "logiciel"


def nom_fichier(n: str) -> str:
    b = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", Path(str(n or "document")).name)[:120]
    return b or "document"


def libre(p: Path) -> Path:
    if not p.exists():
        return p
    for i in range(2, 500):
        c = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not c.exists():
            return c
    return p.with_name(f"{p.stem} {int(time.time())}{p.suffix}")


def dossier_envois(logiciel: str) -> Path:
    d = racine() / "Envois" / nom_sur(logiciel) / _dt.date.today().isoformat()
    d.mkdir(parents=True, exist_ok=True)
    return d


def dossier_pieces(logiciel: str, dossier: str = "Général") -> Path:
    d = racine() / "Pièces jointes" / nom_sur(logiciel) / nom_fichier(dossier or "Général")
    d.mkdir(parents=True, exist_ok=True)
    return d


def montrer(p: Path) -> None:
    p = Path(p)
    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", str(p)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))
    except Exception:  # noqa: BLE001
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))


def ouvrir(p: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))


# ---------------------------------------------------------------- contacts communs
def _fichier_contacts() -> Path:
    return racine() / "contacts.json"


def contacts() -> list:
    try:
        l = json.loads(_fichier_contacts().read_text(encoding="utf-8"))
        return l if isinstance(l, list) else []
    except Exception:  # noqa: BLE001
        return []


def noter_contact(c: dict, logiciel: str = "") -> None:
    if not (c.get("tel") or c.get("mail")):
        return
    chiffres = lambda t: re.sub(r"\D", "", t or "")  # noqa: E731
    l = contacts()
    ancien = next((x for x in l if (c.get("tel") and chiffres(x.get("tel")) == chiffres(c["tel"])) or
                   (c.get("mail") and (x.get("mail") or "").lower() == c["mail"].lower())), {})
    neuf = {**ancien, **{k: v for k, v in c.items() if v}, "vu": _dt.datetime.now().isoformat(timespec="seconds"),
            "n": ancien.get("n", 0) + 1, "logiciel": logiciel}
    l = [neuf] + [x for x in l if x is not ancien][:299]
    f = _fichier_contacts(); f.parent.mkdir(parents=True, exist_ok=True)
    t = f.with_suffix(".tmp"); t.write_text(json.dumps(l, ensure_ascii=False, indent=1), encoding="utf-8"); t.replace(f)


def tel_international(t: str) -> str:
    d = re.sub(r"[^\d+]", "", t or "")
    if d.startswith("+"):
        return d[1:]
    if d.startswith("00"):
        return d[2:]
    if len(d) == 10 and d.startswith("0"):
        return "33" + d[1:]
    return d


# ---------------------------------------------------------------- mail .eml
def eml(a: str, sujet: str, corps: str, pieces: list) -> bytes:
    front = "didail-" + str(int(time.time() * 1000))
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    lignes = lambda b: "\r\n".join(re.findall(".{1,76}", b64(b))) + "\r\n"  # noqa: E731
    dest = re.sub(r"[\r\n]", "", a or "")
    h = (f"X-Unsent: 1\r\nTo: {dest}\r\nSubject: =?UTF-8?B?{b64(sujet.encode())}?=\r\n"
         f"MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=\"{front}\"\r\n\r\n")
    h += f"--{front}\r\nContent-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n" + lignes(corps.encode())
    for p in pieces:
        p = Path(p); n = b64(p.name.encode())
        h += (f"--{front}\r\nContent-Type: application/octet-stream; name=\"=?UTF-8?B?{n}?=\"\r\nContent-Transfer-Encoding: base64\r\n"
              f"Content-Disposition: attachment; filename=\"=?UTF-8?B?{n}?=\"\r\n\r\n") + lignes(p.read_bytes())
    return (h + f"--{front}--\r\n").encode()


def whatsapp(tel: str, texte: str) -> str:
    url = f"https://wa.me/{tel_international(tel)}?text={urllib.parse.quote(texte or '')}"
    QDesktopServices.openUrl(QUrl(url))
    return url


def mail(logiciel: str, a: str, sujet: str, corps: str, pieces: list) -> Path | str:
    if pieces and sys.platform.startswith("win"):
        p = libre(dossier_envois(logiciel) / "Brouillon mail.eml")
        p.write_bytes(eml(a, sujet, corps, pieces))
        os.startfile(str(p))  # type: ignore[attr-defined]  # Outlook ouvre le brouillon avec la pièce jointe
        return p
    url = "mailto:" + urllib.parse.quote(a or "") + "?subject=" + urllib.parse.quote(sujet or "") + "&body=" + urllib.parse.quote(corps or "")
    QDesktopServices.openUrl(QUrl(url))
    if pieces:
        montrer(pieces[0])
    return url


# ---------------------------------------------------------------- PDF et impression de l'écran
def _peindre_page(painter: QPainter, page: QRectF, image: QImage, logiciel: str, titre: str) -> None:
    f = QFont(); f.setPointSizeF(7.5); painter.setFont(f)
    h = painter.fontMetrics().height() * 1.6
    painter.drawText(QRectF(page.left(), page.top(), page.width(), h), Qt.AlignLeft | Qt.AlignVCenter, logiciel)
    painter.drawText(QRectF(page.left(), page.top(), page.width(), h), Qt.AlignCenter, titre)
    painter.drawText(QRectF(page.left(), page.top(), page.width(), h), Qt.AlignRight | Qt.AlignVCenter, _dt.date.today().strftime("%d/%m/%Y"))
    f.setBold(True); painter.setFont(f)
    painter.drawText(QRectF(page.left(), page.bottom() - h, page.width(), h), Qt.AlignCenter, MENTION)
    zone = QRectF(page.left(), page.top() + h * 1.2, page.width(), page.height() - h * 2.6)
    s = image.size().scaled(zone.size().toSize(), Qt.KeepAspectRatio)
    cible = QRectF(zone.left() + (zone.width() - s.width()) / 2, zone.top(), s.width(), s.height())
    painter.drawImage(cible, image)


def image_ecran(widget: QWidget) -> QImage:
    return widget.grab().toImage()


def pdf_ecran(logiciel: str, widget: QWidget, titre: str = "") -> Path:
    titre = titre or widget.window().windowTitle() or logiciel
    img = image_ecran(widget)
    p = libre(dossier_envois(logiciel) / (nom_fichier(titre) + " " + _dt.date.today().isoformat() + ".pdf"))
    w = QPdfWriter(str(p)); w.setResolution(150)
    paysage = img.width() > img.height()
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape if paysage else QPageLayout.Portrait, QMarginsF(10, 10, 10, 10), QPageLayout.Millimeter))
    pt = QPainter(w)
    _peindre_page(pt, QRectF(0, 0, w.width(), w.height()), img, logiciel, titre)
    pt.end()
    return p


def imprimer(parent: QWidget, logiciel: str, widget: QWidget | None = None, titre: str = "") -> bool:
    from PySide6.QtPrintSupport import QPrintDialog, QPrinter
    widget = widget or parent.window()
    img = image_ecran(widget)
    pr = QPrinter(QPrinter.HighResolution)
    pr.setPageOrientation(QPageLayout.Landscape if img.width() > img.height() else QPageLayout.Portrait)
    d = QPrintDialog(pr, parent); d.setWindowTitle("Imprimer")
    if d.exec() != QDialog.Accepted:
        return False
    pt = QPainter(pr)
    zone = pr.pageLayout().paintRectPixels(pr.resolution())
    _peindre_page(pt, QRectF(0, 0, zone.width(), zone.height()), img, logiciel, titre or widget.windowTitle() or logiciel)
    pt.end()
    return True


def images_en_pdf(images: list, sortie: Path) -> Path:
    w = QPdfWriter(str(sortie)); w.setResolution(150)
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(6, 6, 6, 6), QPageLayout.Millimeter))
    pt = QPainter(w)
    for i, im in enumerate(images):
        if i:
            w.newPage()
        zone = QRectF(0, 0, w.width(), w.height())
        s = im.size().scaled(zone.size().toSize(), Qt.KeepAspectRatio)
        pt.drawImage(QRectF((zone.width() - s.width()) / 2, (zone.height() - s.height()) / 2, s.width(), s.height()), im)
    pt.end()
    return sortie


def nettoyer(chemin: Path) -> QImage:
    """Rendu « document » : gris contrasté (avec Pillow s'il est installé)."""
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(chemin)).convert("L")
        im = ImageOps.autocontrast(im, cutoff=(2, 8))
        im.thumbnail((2400, 2400))
        b = im.convert("RGB").tobytes()
        q = QImage(b, im.width, im.height, im.width * 3, QImage.Format_RGB888)
        return q.copy()
    except Exception:  # noqa: BLE001
        q = QImage(str(chemin))
        return q.convertToFormat(QImage.Format_Grayscale8) if not q.isNull() else q


# ---------------------------------------------------------------- numérisation
def dossiers_scan() -> list:
    from PySide6.QtCore import QStandardPaths as Q
    h = Path.home(); doc = Path(Q.writableLocation(Q.DocumentsLocation) or h / "Documents")
    l = [doc / "Documents numérisés", doc / "Scanned Documents", doc / "Numérisations", racine() / "Numérisations",
         Path(Q.writableLocation(Q.PicturesLocation) or h / "Pictures"), Path(Q.writableLocation(Q.DesktopLocation) or h / "Desktop"),
         Path(Q.writableLocation(Q.DownloadLocation) or h / "Downloads")]
    vus, r = set(), []
    for d in l:
        if str(d) not in vus:
            vus.add(str(d)); r.append(d)
    return r


def nouveaux_fichiers(depuis: float) -> list:
    r = []
    for d in dossiers_scan():
        try:
            for p in d.iterdir():
                if p.is_file() and EXT_DOC.search(p.name):
                    st = p.stat()
                    if st.st_mtime >= depuis and 0 < st.st_size < 80e6:
                        r.append(p)
        except OSError:
            pass
    return sorted(r, key=lambda p: p.stat().st_mtime, reverse=True)[:30]


def lancer_scanner() -> tuple:
    (racine() / "Numérisations").mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform.startswith("win"):
            sysd = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
            for exe, nom in (("WFS.exe", "Télécopie et numérisation Windows"), ("wiaacmgr.exe", "Assistant de numérisation Windows")):
                if (sysd / exe).exists():
                    subprocess.Popen([str(sysd / exe)])
                    return True, nom
            QDesktopServices.openUrl(QUrl("ms-windows-store://pdp/?productid=9WZDNCRFJ3PV"))
            return False, "Scanner Windows (Microsoft Store)"
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-a", "Image Capture"])
            return True, "Transfert d’images"
        for c in ("simple-scan", "skanlite", "xsane"):
            if shutil.which(c):
                subprocess.Popen([c]); return True, c
    except Exception:  # noqa: BLE001
        pass
    return False, "outil de numérisation"


class FenetreNumeriser(QDialog):
    def __init__(self, parent, logiciel: str, dossier: str = "Général"):
        super().__init__(parent)
        self.logiciel, self.dossier, self.resultat = logiciel, dossier, []
        self.setWindowTitle("Numériser un document"); self.resize(520, 520)
        v = QVBoxLayout(self)
        h = QHBoxLayout()
        b1 = QPushButton("🖨 Scanner"); b1.clicked.connect(self._scanner); h.addWidget(b1)
        b2 = QPushButton("🖼 Photo ou PDF…"); b2.clicked.connect(self._fichier); h.addWidget(b2)
        v.addLayout(h)
        self.etat = QLabel("« Scanner » ouvre l’outil de numérisation de l’ordinateur ; dès que le document est enregistré, il apparaît ci-dessous.")
        self.etat.setWordWrap(True); v.addWidget(self.etat)
        self.trouves = QListWidget(); self.trouves.itemDoubleClicked.connect(self._ajouter_trouve); v.addWidget(QLabel("Nouveaux documents repérés (double-clic pour ajouter) :")); v.addWidget(self.trouves)
        self.pages = QListWidget(); v.addWidget(QLabel("Pages du document :")); v.addWidget(self.pages)
        self.nb = QCheckBox("Rendu « document » (gris contrasté)"); self.nb.setChecked(True); v.addWidget(self.nb)
        f = QFormLayout(); self.nom = QLineEdit("Document " + _dt.date.today().isoformat()); f.addRow("Nom", self.nom); v.addLayout(f)
        ok = QPushButton("✔ Créer le PDF"); ok.clicked.connect(self._fini); v.addWidget(ok)
        self.fichiers: list[Path] = []
        self.depuis = time.time() - 5
        self.minuterie = QTimer(self); self.minuterie.timeout.connect(self._chercher)

    def _scanner(self):
        self.depuis = time.time() - 2
        ok, outil = lancer_scanner()
        self.etat.setText(f"{outil} est ouvert : numérisez, enregistrez, puis revenez ici." if ok else
                          f"Outil de numérisation introuvable ({outil}). Enregistrez le document dans Documents › Didail › Numérisations, ou choisissez un fichier.")
        self.minuterie.start(2500)

    def _chercher(self):
        deja = {self.trouves.item(i).data(Qt.UserRole) for i in range(self.trouves.count())}
        for p in nouveaux_fichiers(self.depuis):
            if str(p) not in deja:
                it = QListWidgetItem("🆕 " + p.name + "  (" + p.parent.name + ")"); it.setData(Qt.UserRole, str(p)); self.trouves.addItem(it)

    def _ajouter_trouve(self, it):
        self._ajouter(Path(it.data(Qt.UserRole))); self.trouves.takeItem(self.trouves.row(it))

    def _fichier(self):
        l, _ = QFileDialog.getOpenFileNames(self, "Photo ou PDF", str(Path.home()), "Documents (*.pdf *.jpg *.jpeg *.png *.tif *.tiff *.bmp *.webp)")
        for x in l:
            self._ajouter(Path(x))

    def _ajouter(self, p: Path):
        self.fichiers.append(p); self.pages.addItem(("📄 " if p.suffix.lower() == ".pdf" else "🖼 ") + p.name)

    def _fini(self):
        if not self.fichiers:
            return
        self.minuterie.stop()
        dest = dossier_pieces(self.logiciel, self.dossier); nom = nom_fichier(self.nom.text()) or "Document"
        images = [p for p in self.fichiers if p.suffix.lower() != ".pdf"]
        if images:
            ims = [nettoyer(p) if self.nb.isChecked() else QImage(str(p)) for p in images]
            self.resultat.append(images_en_pdf([i for i in ims if not i.isNull()], libre(dest / (nom + ".pdf"))))
        for i, p in enumerate(x for x in self.fichiers if x.suffix.lower() == ".pdf"):
            c = libre(dest / (nom + (f" ({i + 2})" if images or i else "") + ".pdf")); shutil.copy2(p, c); self.resultat.append(c)
        self.accept()

    def closeEvent(self, e):  # noqa: N802
        self.minuterie.stop(); super().closeEvent(e)


def numeriser(parent, logiciel: str, dossier: str = "Général") -> list:
    f = FenetreNumeriser(parent, logiciel, dossier)
    f.exec()
    return f.resultat


# ---------------------------------------------------------------- envoyer
class FenetreEnvoyer(QDialog):
    def __init__(self, parent, logiciel: str, titre: str, texte: str, fichiers: list, a: str = ""):
        super().__init__(parent)
        self.logiciel, self.titre, self.fichiers = logiciel, titre, [Path(x) for x in fichiers if x]
        self.setWindowTitle("Envoyer"); self.resize(480, 420)
        v = QVBoxLayout(self); v.addWidget(QLabel("<b>" + titre + "</b>"))
        self.cts = contacts()
        self.choix = QComboBox(); self.choix.addItem("— nouveau —")
        for x in self.cts[:40]:
            self.choix.addItem(" · ".join(t for t in (x.get("nom"), x.get("tel"), x.get("mail")) if t))
        self.choix.currentIndexChanged.connect(self._choisir)
        f = QFormLayout(); f.addRow("Destinataire récent", self.choix)
        self.nom, self.tel, self.ml = QLineEdit(), QLineEdit(), QLineEdit(a)
        self.tel.setPlaceholderText("06 12 34 56 78"); self.ml.setPlaceholderText("nom@exemple.fr")
        f.addRow("Nom", self.nom); f.addRow("Téléphone (WhatsApp)", self.tel); f.addRow("Mail", self.ml); v.addLayout(f)
        self.msg = QPlainTextEdit(texte); v.addWidget(self.msg)
        self.pj = QCheckBox("Joindre : " + ", ".join(p.name for p in self.fichiers)); self.pj.setChecked(bool(self.fichiers)); self.pj.setVisible(bool(self.fichiers)); v.addWidget(self.pj)
        h = QHBoxLayout()
        for t, fn in (("🟢 WhatsApp", self._wa), ("✉️ Mail", self._mail), ("📋 Copier le texte", self._copier)):
            b = QPushButton(t); b.clicked.connect(fn); h.addWidget(b)
        v.addLayout(h)
        aide = QLabel("WhatsApp s’ouvre avec le message prêt ; le fichier est montré dans son dossier : glissez-le dans la conversation."
                      + (" Le mail s’ouvre en brouillon avec la pièce jointe (Outlook)." if sys.platform.startswith("win") else " Le mail s’ouvre avec le message ; le fichier est montré, à glisser dans le mail."))
        aide.setWordWrap(True); aide.setStyleSheet("color:#666;font-size:11px"); v.addWidget(aide)

    def _choisir(self, i):
        if i <= 0:
            return
        x = self.cts[i - 1]; self.nom.setText(x.get("nom", "")); self.tel.setText(x.get("tel", "")); self.ml.setText(x.get("mail", ""))

    def _noter(self):
        noter_contact({"nom": self.nom.text().strip(), "tel": self.tel.text().strip(), "mail": self.ml.text().strip()}, self.logiciel)

    def _pieces(self):
        return self.fichiers if self.pj.isChecked() else []

    def _wa(self):
        self._noter(); whatsapp(self.tel.text(), self.msg.toPlainText())
        if self._pieces():
            montrer(self._pieces()[0])
        self.accept()

    def _mail(self):
        self._noter(); mail(self.logiciel, self.ml.text().strip(), self.titre, self.msg.toPlainText(), self._pieces()); self.accept()

    def _copier(self):
        QGuiApplication.clipboard().setText(self.msg.toPlainText())


def envoyer(parent, logiciel: str, titre: str, texte: str = "", fichiers: list | None = None, a: str = "") -> None:
    FenetreEnvoyer(parent, logiciel, titre, texte or f"{titre} — {logiciel}", fichiers or [], a).exec()


def envoyer_ecran(parent, logiciel: str, widget: QWidget | None = None, titre: str = "") -> None:
    w = widget or parent.window()
    titre = titre or w.windowTitle() or logiciel
    envoyer(parent, logiciel, titre, f"{titre} — {logiciel}", [pdf_ecran(logiciel, w, titre)])


# ---------------------------------------------------------------- documents (pièces jointes)
class FenetreDocuments(QDialog):
    def __init__(self, parent, logiciel: str, dossier: str = ""):
        super().__init__(parent)
        self.logiciel = logiciel
        self.setWindowTitle("Documents et photos"); self.resize(560, 460)
        v = QVBoxLayout(self)
        h = QHBoxLayout(); self.dos = QComboBox(); self.dos.setEditable(False)
        b = QPushButton("Nouveau dossier…"); b.clicked.connect(self._nouveau)
        h.addWidget(QLabel("Dossier")); h.addWidget(self.dos, 1); h.addWidget(b); v.addLayout(h)
        self.liste = QListWidget(); self.liste.itemDoubleClicked.connect(lambda it: ouvrir(Path(it.data(Qt.UserRole)))); v.addWidget(self.liste)
        h2 = QHBoxLayout()
        for t, fn in (("➕ Ajouter des fichiers", self._ajouter), ("🖨 Numériser", self._numeriser), ("📤 Envoyer", self._envoyer), ("🗑 Corbeille", self._supprimer), ("📂 Ouvrir le dossier", self._dossier)):
            x = QPushButton(t); x.clicked.connect(fn); h2.addWidget(x)
        v.addLayout(h2)
        aide = QLabel(f"Rangés dans Documents › Didail › Pièces jointes › {logiciel}. Double-clic pour ouvrir."); aide.setStyleSheet("color:#666;font-size:11px"); v.addWidget(aide)
        self._remplir_dossiers(dossier or "Général")
        self.dos.currentTextChanged.connect(lambda _: self._remplir())

    def _base(self) -> Path:
        d = racine() / "Pièces jointes" / nom_sur(self.logiciel); d.mkdir(parents=True, exist_ok=True); return d

    def _remplir_dossiers(self, choisi: str):
        noms = sorted((p.name for p in self._base().iterdir() if p.is_dir() and not p.name.startswith("_")), key=str.lower)
        if choisi not in noms:
            noms.insert(0, choisi)
        self.dos.blockSignals(True); self.dos.clear(); self.dos.addItems(noms); self.dos.setCurrentText(choisi); self.dos.blockSignals(False)
        self._remplir()

    def _courant(self) -> Path:
        return dossier_pieces(self.logiciel, self.dos.currentText() or "Général")

    def _remplir(self):
        self.liste.clear()
        for p in sorted(self._courant().iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
            if p.is_file() and not p.name.startswith("."):
                it = QListWidgetItem(("📄 " if p.suffix.lower() == ".pdf" else "🖼 " if EXT_DOC.search(p.name) else "📎 ") + p.name + f"   ({max(1, p.stat().st_size // 1000)} ko)")
                it.setData(Qt.UserRole, str(p)); self.liste.addItem(it)

    def _nouveau(self):
        n, ok = QInputDialog.getText(self, "Nouveau dossier", "Nom (ex. Chantier Dupont) :")
        if ok and n.strip():
            self._remplir_dossiers(nom_fichier(n.strip()))

    def _ajouter(self):
        l, _ = QFileDialog.getOpenFileNames(self, "Ajouter des fichiers", str(Path.home()))
        for x in l:
            shutil.copy2(x, libre(self._courant() / nom_fichier(Path(x).name)))
        self._remplir()

    def _numeriser(self):
        numeriser(self, self.logiciel, self.dos.currentText()); self._remplir()

    def _choisis(self) -> list:
        return [Path(it.data(Qt.UserRole)) for it in self.liste.selectedItems()] or ([Path(self.liste.item(0).data(Qt.UserRole))] if self.liste.count() else [])

    def _envoyer(self):
        l = self._choisis()
        if l:
            envoyer(self, self.logiciel, l[0].stem, f"{l[0].name} — {self.logiciel}", l)

    def _supprimer(self):
        for p in [Path(it.data(Qt.UserRole)) for it in self.liste.selectedItems()]:
            if QMessageBox.question(self, "Corbeille", f"Mettre « {p.name} » à la corbeille ?") == QMessageBox.Yes:
                d = racine() / "Pièces jointes" / "_Corbeille" / nom_sur(self.logiciel); d.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(libre(d / p.name)))
        self._remplir()

    def _dossier(self):
        ouvrir(self._courant())


def documents(parent, logiciel: str, dossier: str = "") -> None:
    FenetreDocuments(parent, logiciel, dossier).exec()


# ---------------------------------------------------------------- menu prêt à l'emploi
def ajouter_menu(fenetre, logiciel: str, barre=None, imprimer_raccourci: bool = True, widget_fn=None):
    """Ajoute un menu « Partager » (Envoyer, Imprimer, Numériser, Documents) à une QMainWindow."""
    from PySide6.QtGui import QAction, QKeySequence
    wf = widget_fn or (lambda: fenetre.centralWidget() or fenetre)
    m = (barre or fenetre.menuBar()).addMenu("&Partager")
    def act(t, fn, rac=None):
        a = QAction(t, fenetre); a.triggered.connect(fn)
        if rac:
            a.setShortcut(QKeySequence(rac))
        m.addAction(a); return a
    act("📤 Envoyer l’écran (WhatsApp, mail)…", lambda: envoyer_ecran(fenetre, logiciel, wf()), "Ctrl+Shift+E")
    act("🖨 Imprimer l’écran…", lambda: imprimer(fenetre, logiciel, wf()), "Ctrl+P" if imprimer_raccourci else None)
    act("📄 Enregistrer l’écran en PDF", lambda: montrer(pdf_ecran(logiciel, wf())))
    m.addSeparator()
    act("🖨 Numériser un document…", lambda: numeriser(fenetre, logiciel))
    act("📎 Documents et photos…", lambda: documents(fenetre, logiciel), "Ctrl+Shift+J")
    return m


# ---------------------------------------------------------------- sauvegarde automatique d'une base SQLite
def sauvegarde_sqlite(logiciel: str, chemin_base, garder: int = 14, ecart_heures: float = 20) -> Path | None:
    """Copie cohérente de la base (API de sauvegarde SQLite) dans Documents/Didail/Sauvegardes/<logiciel>/,
    au plus une fois toutes les `ecart_heures`, en gardant les `garder` plus récentes."""
    import sqlite3
    src = Path(chemin_base)
    if not src.exists() or src.stat().st_size == 0:
        return None
    d = racine() / "Sauvegardes" / nom_sur(logiciel); d.mkdir(parents=True, exist_ok=True)
    anciennes = sorted(d.glob("auto-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    if anciennes and time.time() - anciennes[0].stat().st_mtime < ecart_heures * 3600:
        return None
    cible = d / ("auto-" + _dt.datetime.now().strftime("%Y-%m-%d_%H%M") + ".db")
    tmp = cible.with_suffix(".tmp")
    a = sqlite3.connect(str(src)); b = sqlite3.connect(str(tmp))
    try:
        a.backup(b)
    finally:
        b.close(); a.close()
    tmp.replace(cible)
    for p in sorted(d.glob("auto-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)[garder:]:
        try:
            p.unlink()
        except OSError:
            pass
    return cible
