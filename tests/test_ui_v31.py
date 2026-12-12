"""Test de l'interface V3.1 hors écran + captures.

    QT_QPA_PLATFORM=offscreen python tests/test_ui_v31.py [dossier_captures]
"""
import json
import os
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="pm_ui31_"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else TMP / "shots")
OUT.mkdir(parents=True, exist_ok=True)

from make_samples import main as make_samples  # noqa: E402
from make_samples_v2 import add_v2  # noqa: E402
from make_samples_v3 import add_v3  # noqa: E402
from fake_clip import FakeClip  # noqa: E402
from fakes_v3 import FakeWhisper, fake_weather  # noqa: E402
from PySide6.QtCore import Qt, QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QTabWidget, QMessageBox, QInputDialog, QDialog  # noqa: E402

QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication(sys.argv)

from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from photomaster.config import AppSettings  # noqa: E402
from photomaster.library import Library  # noqa: E402
from photomaster import voice, weather, diagnostic, updates, gemini, species, pointage, profiles  # noqa: E402

ClipEngine.get().backend = FakeClip()
voice.Transcriber.get().backend = FakeWhisper()
weather._fetcher = fake_weather
import urllib.error  # noqa: E402
diagnostic._opener = lambda url, t: (_ for _ in ()).throw(urllib.error.URLError("hors ligne (test)"))
S = TMP / "samples"
make_samples(S)
add_v2(S)
add_v3(S)
st = AppSettings()
st.data["current_library"] = "Chantiers"
st.data.update({"company_name": "Ressource en eau — Aménagements", "reception_port": 18765,
                "update_check": False})
st.save()
entry = st.library_entry("Chantiers")
L0 = Library("Chantiers", entry["path"], "chantier")
L0.add_folder(str(S))
L0.db.x("""INSERT INTO chantiers(name, client, city, lat, lon, radius_m, start_date, end_date, ouvrage, status, created_at)
           VALUES('Phyto Bédoin','Commune de Bédoin','Bédoin',44.1243,5.1804,500,'2025-06-01','2025-06-30',
           'Phyto-épuration','En cours',1)""")
L0.close()

from photomaster.ui.main_window import MainWindow  # noqa: E402

infos = []
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else "") or QMessageBox.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: infos.append("ATTENTION " + (a[2] if len(a) > 2 else "")) or QMessageBox.Ok)


def pump(sec=0.3):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def wait(w, limit=300):
    t0 = time.time()
    while w is None or w.isRunning():
        pump(0.2)
        if time.time() - t0 > limit:
            raise SystemExit("trop long")


def until(cond, limit=60):
    t0 = time.time()
    while not cond():
        pump(0.2)
        if time.time() - t0 > limit:
            raise SystemExit("délai dépassé")


w = MainWindow()
w.resize(1500, 940)
w.show()
pump(0.5)
from PySide6.QtWidgets import QLabel  # noqa: E402
_m = w.statusBar().findChild(QLabel, "mention")
assert _m is not None and _m.text() == "© DIDIER BELTRAN — Toute reproduction et modification du logiciel est interdite.", "mention de propriété absente"
print("✓ mention de propriété en bas de la fenêtre")
_m2 = [a.text().replace("&", "") for a in w.menuBar().actions()]
assert "Partager" in _m2, _m2
print("✓ menu Partager (envoyer, imprimer, numériser, documents)")
w.start_analysis(scan=True)
wait(w.worker)
pump(1)
lib, db = w.ctx.lib, w.ctx.lib.db
cid = db.scalar("SELECT id FROM chantiers")
q = lambda fn: db.scalar("SELECT id FROM photos WHERE filename=?", (fn,))  # noqa: E731

# --- espèces, photo privée, pointage, récupération
species.ensure_base(lib)
iris = db.scalar("SELECT id FROM species WHERE latin='Iris pseudacorus'")
jussie = db.scalar("SELECT id FROM species WHERE latin='Ludwigia grandiflora'")
species.add(lib, [q("chantier_1.jpg"), q("chantier_3.jpg")], iris)
species.add(lib, [q("chantier_3.jpg")], jussie)
w.actions_.set_private([q("chantier_5.jpg")], True)
pf = TMP / "pointage.csv"
pf.write_text("Date;Nom;Chantier;Heures;Activité\n05/06/2025;Paul Martin;Phyto Bédoin;7,5;Terrassement\n"
              "05/06/2025;Marc Roux;Phyto Bédoin;7,5;Terrassement\n", encoding="utf-8")
from PySide6.QtWidgets import QFileDialog  # noqa: E402
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(pf), ""))
w.import_pointage()
print("pointage :", infos[-1].splitlines()[0])
assert "2 ligne(s) importée(s)" in infos[-1]

from photomaster.ui.v31_dialogs import (DiagnosticDialog, ReceptionDialog, ClaudeExportDialog, SpeciesDialog,  # noqa: E402
                                        RecupDialog, UninstallDialog, SimpleMode, check_updates)
rec = TMP / "recup" / "recup_dir.1"
rec.mkdir(parents=True)
from make_samples import save_with_exif, scene  # noqa: E402
from datetime import datetime  # noqa: E402
save_with_exif(scene(999), rec / "f0002000.jpg", datetime(2019, 8, 14, 10, 30, 5), None, model="iPhone 8")
from PIL import Image  # noqa: E402
Image.new("RGB", (64, 64), "red").save(rec / "f0001300.png")
rd = RecupDialog(w.ctx, w)
rd.src.setText(str(rec.parent))
rd.dest.setText(str(TMP / "Récupérées"))
rd.show()
rd.run()
wait(rd._w)
pump(0.3)
rd.grab().save(str(OUT / "01_recup.png"))
print("récupération :", rd.result_stats)
assert rd.result_stats["copies"] == 1 and rd.result_stats["petites"] == 1
rd.close()
w.start_analysis(scan=True)
wait(w.worker)
w.refresh_all()
pump(1)
assert db.scalar("SELECT COUNT(*) FROM photos WHERE recovered_from IS NOT NULL") == 1
w.ctx.update_filter(species_id=jussie)
pump(0.5)
print("filtre jussie :", len(w.ctx.result.ids), [c[1] for c in w.ctx.chips()])
assert len(w.ctx.result.ids) == 1
w.grab().save(str(OUT / "02_especes_barre.png"))
w.ctx.clear_filter()

# --- menu clic droit
m = w.actions_.build_menu([q("chantier_3.jpg")])
txt = [a.text() for a in m.actions() if a.text()]
print("menu :", [t for t in txt if "Espèce" in t or "privée" in t or "enfants" in t])
assert any("Espèce végétale" in t for t in txt) and any("privée" in t for t in txt)

sd = SpeciesDialog(w.ctx, [q("chantier_3.jpg")], w)
sd.show()
sd.search.setText("iris")
pump(0.3)
sd.search.setText("")
pump(0.3)
sd.grab().save(str(OUT / "03_especes.png"))
sd.close()

# --- visionneuse avec espèces
w.open_viewer(q("chantier_3.jpg"))
pump(1.2)
v = w.viewers[-1]
v.grab().save(str(OUT / "04_visionneuse_especes.png"))
v.close()

# --- journal avec pointage
w.tabs.setCurrentWidget(w.chantiers)
pump(0.3)
w.chantiers.select_chantier(cid)
pump(0.4)
w.chantiers.tabs.setCurrentWidget(w.chantiers.journal)
pump(0.3)
for i in range(w.chantiers.journal.days.count()):
    if w.chantiers.journal.days.item(i).data(Qt.UserRole) == "2025-06-05":
        w.chantiers.journal.days.setCurrentRow(i)
pump(0.6)
print("journal :", w.chantiers.journal.effectif.text(), "|", w.chantiers.journal.pointage.text())
assert "2 pers." in w.chantiers.journal.effectif.text() and "Paul Martin 7,5 h" in w.chantiers.journal.pointage.text()
w.grab().save(str(OUT / "05_journal_pointage.png"))

# --- diagnostic
dd = DiagnosticDialog(w.ctx, w)
dd.show()
until(lambda: dd.again.isEnabled() and dd.results and dd.results[-1]["nom"].startswith("Affichage 3D"), 90)
pump(0.3)
dd.grab().save(str(OUT / "06_diagnostic.png"))
print("diagnostic :", [(r["nom"], r["etat"]) for r in dd.results][-4:])
dd.close()

# --- réception Wi-Fi : dialogue ouvert + envoi réel d'un fichier
recv = ReceptionDialog(w.ctx, w, on_close=lambda n: infos.append(f"fermé {n}"))
recv.show()
pump(0.5)
url = recv.server.url
key = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["k"][0]
body = next(S.rglob("chantier_0.jpg")).read_bytes()[:-20] + b"x" * 20
req = urllib.request.Request(f"http://127.0.0.1:18765/envoi?k={key}", data=body, method="POST",
                             headers={"X-Nom": "IMG_7001.JPG", "X-Date": "0"})
print("envoi :", urllib.request.urlopen(req).read().decode())
until(lambda: recv.count == 1, 10)
pump(0.3)
recv.grab().save(str(OUT / "07_reception.png"))
recv.accept()
pump(0.3)
assert infos[-1] == "fermé 1"
assert str(Path(lib.dir) / "Reçues par Wi-Fi") in lib.folders()

# --- export page Claude
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(TMP / "consultation.json"), ""))
ce = ClaudeExportDialog(w.ctx, w, cid)
ce.show()
pump(0.3)
ce.export()
wait(ce._w)
pump(0.3)
ce.grab().save(str(OUT / "08_export_claude.png"))
data = json.loads((TMP / "consultation.json").read_text(encoding="utf-8"))
print("export Claude :", len(data["chantiers"][0]["photos"]), "photos")
assert data["chantiers"][0]["photos"]
ce.close()
import shutil  # noqa: E402
shutil.copy(TMP / "consultation.json", OUT / "exemple_consultation.json")

# --- compte rendu par Gemini (simulé)
gemini._post = lambda url, body, key, timeout=90: {"candidates": [{"content": {"parts": [{"text": "Texte Gemini."}]}}]}
w.ctx.app_settings.data.update(redaction_engine="gemini", gemini_key="CLE")
from photomaster.ui.v3_dialogs import CompteRenduDialog  # noqa: E402
cr = CompteRenduDialog(w.ctx, cid, w)
cr.show()
assert cr.ia.isEnabled() and "Gemini" in cr.ia.text()
cr.rewrite()
wait(cr._w)
pump(0.3)
assert cr.text.toPlainText() == "Texte Gemini."
cr.close()
w.ctx.app_settings.data.update(redaction_engine="local")

# --- mises à jour (simulées)
updates._opener = lambda src: json.dumps({"tag_name": "v3.5.0", "html_url": "https://github.com/didail84/photomaster",
                                          "body": "• Nouveautés de test"}).encode()
shown = []
QMessageBox.exec = lambda self: shown.append(self.text()) or 0
check_updates(w, w.ctx, manual=True)
wait(w._update_worker)
pump(0.3)
print("mise à jour :", shown)
assert shown and "3.5.0" in shown[0]

# --- réglages v3.1
from photomaster.ui.dialogs import SettingsDialog  # noqa: E402
sd = SettingsDialog(w.ctx, w)
sd.show()
tw = sd.findChildren(QTabWidget)[0]
names = [tw.tabText(i) for i in range(tw.count())]
print("onglets :", names)
for i, n in enumerate(names):
    if n in ("Ordinateur et IA", "Espèces", "Profils", "Mises à jour"):
        tw.setCurrentIndex(i)
        pump(0.3)
        sd.grab().save(str(OUT / f"09_reglages_{n.replace(' ', '_')}.png"))
sd.close()

ud = UninstallDialog(w.ctx, w)
ud.show()
pump(0.2)
ud.grab().save(str(OUT / "10_desinstaller.png"))
ud.close()

w.close()
pump(0.5)

# --- profils : enfant en mode simple
st = AppSettings()
st.data["profiles"] = [profiles.make("Didier", "adulte", pin="1984"),
                       profiles.make("Petit", "enfant", libraries=["Chantiers"], simple=True)]
st.data["update_check"] = False
st.save()
from photomaster.ui import v31_dialogs  # noqa: E402


def choose(self):
    self.chosen = profiles.get(self.app_settings, "Petit")
    return QDialog.Accepted


v31_dialogs.ProfileChooser.exec = choose
w2 = MainWindow()
w2.resize(1400, 900)
pump(1.0)
print("enfant :", w2.ctx.profile["name"], "lecture seule :", w2.ctx.lib.read_only,
      "| outils visibles :", w2.tools_menu.menuAction().isVisible(), "| privées masquées :", w2.ctx.filter.hide_private)
assert w2.ctx.is_child and w2.ctx.lib.read_only and not w2.tools_menu.menuAction().isVisible()
assert q("chantier_5.jpg") not in w2.ctx.result.ids
m = w2.actions_.build_menu([q("chantier_3.jpg")])
assert not any("corbeille" in a.text() for a in m.actions())
assert w2.simple is not None
sm = w2.simple
sm.resize(1280, 820)
pump(0.5)
sm.grab().save(str(OUT / "11_mode_simple_accueil.png"))
sm.show_years()
pump(0.4)
sm.grid.grab()
sm._item_clicked(sm.grid.item(0))
pump(0.4)
sm.grab().save(str(OUT / "12_mode_simple_annee.png"))
sm.open_photo(0)
pump(0.6)
sm.grab().save(str(OUT / "13_mode_simple_photo.png"))
assert q("chantier_5.jpg") not in sm.ids
# quitter : code parent
QInputDialog.getText = staticmethod(lambda *a, **k: ("0000", True))
sm.try_quit()
assert w2.simple is not None                     # mauvais code : reste en mode simple
QInputDialog.getText = staticmethod(lambda *a, **k: ("1984", True))
v31_dialogs.ProfileChooser.exec = lambda self: QDialog.Rejected
sm.try_quit()
pump(0.4)
assert w2.simple is None and w2.isVisible()
w2.close()
pump(0.3)
print("captures :", OUT)
print("TEST INTERFACE V3.1 OK ✔")
