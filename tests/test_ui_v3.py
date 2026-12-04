"""Test de l'interface V3 hors écran + captures.

    QT_QPA_PLATFORM=offscreen python tests/test_ui_v3.py [dossier_captures]
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="pm_ui3_"))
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
from PySide6.QtWidgets import QApplication, QTabWidget  # noqa: E402

QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication(sys.argv)

from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from photomaster.config import AppSettings  # noqa: E402
from photomaster.library import Library  # noqa: E402
from photomaster import voice, weather  # noqa: E402

ClipEngine.get().backend = FakeClip()
voice.Transcriber.get().backend = FakeWhisper()
weather._fetcher = fake_weather
S = TMP / "samples"
make_samples(S)
add_v2(S)
add_v3(S)
st = AppSettings()
st.data["current_library"] = "Chantiers"
st.data.update({"company_name": "Ressource en eau — Aménagements", "map_source": "ign_ortho"})
st.save()
entry = st.library_entry("Chantiers")
L0 = Library("Chantiers", entry["path"], "chantier")
L0.add_folder(str(S))
L0.db.x("""INSERT INTO chantiers(name, client, city, lat, lon, radius_m, start_date, end_date, ouvrage, status, created_at)
           VALUES('Phyto Bédoin','Commune de Bédoin','Bédoin',44.1243,5.1804,500,'2025-06-01','2025-06-30',
           'Phyto-épuration','En cours',1)""")
L0.close()

from photomaster.ui.main_window import MainWindow  # noqa: E402
from photomaster import checklists, journal  # noqa: E402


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


w = MainWindow()
w.resize(1500, 940)
w.show()
pump(0.5)
w.start_analysis(scan=True)
wait(w.worker)
pump(1)
lib, db = w.ctx.lib, w.ctx.lib.db
cid = db.scalar("SELECT id FROM chantiers")
checklists.apply_template(lib, cid, "Phyto-épuration")
it = checklists.items(lib, cid)
q = lambda fn: db.scalar("SELECT id FROM photos WHERE filename=?", (fn,))  # noqa: E731
checklists.assign(lib, it[0]["id"], [q("chantier_0.jpg")])
checklists.assign(lib, it[2]["id"], [q("chantier_1.jpg")])
journal.save_entry(lib, cid, "2025-06-05", effectif="3 compagnons", engins="mini-pelle 5 t", intemperie=1,
                   heures_perdues=3.5, notes="Arrêt l'après-midi : forte pluie.")
w.refresh_all()
pump(1)
print("statut :", w.status_label.text())
w.grab().save(str(OUT / "01_photos_provenance.png"))

w.ctx.update_filter(source="whatsapp")
pump(0.6)
print("WhatsApp :", len(w.ctx.result.ids))
w.ctx.clear_filter()
w.ctx.update_filter(copies=True)
pump(0.6)
print("copies :", len(w.ctx.result.ids))
w.grab().save(str(OUT / "02_copies.png"))
w.ctx.clear_filter()

w.tabs.setCurrentWidget(w.triage)
w.triage.run()
wait(w.triage.worker)
pump(0.8)
w.triage.tabs.setCurrentIndex(0)
pump(0.5)
w.grab().save(str(OUT / "03_tri_copies.png"))

w.tabs.setCurrentWidget(w.chantiers)
pump(0.4)
w.chantiers.select_chantier(cid)
pump(0.6)
w.chantiers.tabs.setCurrentWidget(w.chantiers.checklist)
pump(0.6)
w.grab().save(str(OUT / "04_photos_obligatoires.png"))
w.chantiers.tabs.setCurrentWidget(w.chantiers.journal)
pump(0.3)
for i in range(w.chantiers.journal.days.count()):
    if w.chantiers.journal.days.item(i).data(Qt.UserRole) == "2025-06-05":
        w.chantiers.journal.days.setCurrentRow(i)
pump(0.8)
w.grab().save(str(OUT / "05_journal.png"))

from photomaster.ui.v3_dialogs import (CompteRenduDialog, TimelapseDialog, PhotobookDialog, BridgeDialog,  # noqa: E402
                                       SharedLibraryDialog)
cr = CompteRenduDialog(w.ctx, cid, w)
cr.d0.setDate(cr.d0.date().fromString("2025-06-01", "yyyy-MM-dd"))
cr.d1.setDate(cr.d1.date().fromString("2025-06-30", "yyyy-MM-dd"))
cr.make_draft()
cr.show()
pump(0.6)
cr.grab().save(str(OUT / "06_compte_rendu.png"))
cr.close()

from photomaster.ui.edit_dialog import EditDialog  # noqa: E402
ed = EditDialog(lib, q("chantier_5.jpg"), w)
ed.show()
ed.ops.update(rotate=0, straighten=3.0, brightness=1.15, erase=[[0.3, 0.3, 0.45, 0.45]])
ed.preview()
pump(0.6)
ed.grab().save(str(OUT / "07_retouche.png"))
ed.save()

from photomaster.ui.annotator import AnnotationEditor  # noqa: E402
an = AnnotationEditor(lib, q("chantier_4.jpg"), w)
an.show()
an.shapes = []
an.add_shape({"type": "ref", "pts": [[0.15, 0.6], [0.35, 0.6]], "length": 2.0})
an.add_shape({"type": "measure", "pts": [[0.15, 0.75], [0.75, 0.75]]})
an.add_shape({"type": "blur", "pts": [[0.65, 0.1], [0.9, 0.35]]})
pump(0.6)
an.grab().save(str(OUT / "08_mesure.png"))
an.save()

for name, d in (("09_timelapse", TimelapseDialog(w.ctx, [q("chantier_0.jpg"), q("chantier_1.jpg")], "Phyto", w)),
                ("10_livre", PhotobookDialog(w.ctx, [q("IMG_0001.jpg")], "Été 2024", w)),
                ("11_passerelle", BridgeDialog(w.ctx, cid, [], w)), ("12_partagee", SharedLibraryDialog(w.ctx, w))):
    d.show()
    pump(0.3)
    d.grab().save(str(OUT / f"{name}.png"))
    d.close()

from photomaster.ui.pano_view import PanoDialog  # noqa: E402
pd = PanoDialog(lib, q("pano_bassin.jpg"), w)
pd.show()
pump(4)
pd.grab().save(str(OUT / "13_vue_360.png"))
pd.close()

w.open_viewer(q("chantier_3.jpg"))
pump(1.5)
v = w.viewers[-1]
v.panel.verticalScrollBar().setValue(300)
pump(0.3)
v.grab().save(str(OUT / "14_visionneuse_voix.png"))
v.close()
w.open_viewer(q("IMG-20250604-WA0007.jpg"))
pump(1.2)
w.viewers[-1].grab().save(str(OUT / "15_visionneuse_copie.png"))
w.viewers[-1].close()

from photomaster.ui.dialogs import SettingsDialog  # noqa: E402
sd = SettingsDialog(w.ctx, w)
sd.show()
tw = sd.findChildren(QTabWidget)[0]
for i in range(tw.count()):
    if tw.tabText(i) in ("Photos obligatoires", "Sauvegarde", "Rapports et entreprise"):
        tw.setCurrentIndex(i)
        pump(0.3)
        sd.grab().save(str(OUT / f"16_reglages_{i}.png"))
sd.close()
m = w.actions_.build_menu([q("IMG-20250604-WA0007.jpg")])
print("menu :", [a.text() for a in m.actions() if a.text()][:8])

w.maintenance()
pump(1)
w.close()
pump(0.5)

# bibliothèque verrouillée par un autre poste : ouverture en lecture seule
import json  # noqa: E402
st = AppSettings()
st.data["libraries"].append({"name": "NAS", "path": str(TMP / "nas"), "kind": "chantier", "shared": True})
st.save()
Library("NAS", TMP / "nas", "chantier", shared=True).db.close()
(TMP / "nas" / ".photomaster.lock").write_text(json.dumps({"host": "PC-BUREAU", "user": "collegue", "pid": 1,
                                                           "time": time.time()}))
from PySide6.QtWidgets import QMessageBox  # noqa: E402
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
w2 = MainWindow()
w2.show()
pump(0.5)
w2.lib_combo.setCurrentText("NAS")
pump(0.8)
print("titre :", w2.windowTitle(), "| lecture seule :", w2.ctx.lib.read_only)
assert w2.ctx.lib.read_only
w2.close()
pump(0.3)
print("captures :", OUT)
print("TEST INTERFACE V3 OK ✔")
