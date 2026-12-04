"""Test de l'interface hors écran + captures d'écran de chaque onglet.

    QT_QPA_PLATFORM=offscreen python tests/test_ui.py [dossier_captures]
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="pm_ui_"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else TMP / "shots")
OUT.mkdir(parents=True, exist_ok=True)

from make_samples import main as make_samples  # noqa: E402
from fake_clip import FakeClip  # noqa: E402
from PySide6.QtCore import Qt, QCoreApplication, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication(sys.argv)

from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from photomaster.config import AppSettings  # noqa: E402
from photomaster.library import Library  # noqa: E402

ClipEngine.get().backend = FakeClip()
samples = TMP / "samples"
make_samples(samples)
st = AppSettings()
lib_entry = st.library_entry("Famille")
Library("Famille", lib_entry["path"]).add_folder(str(samples))

from photomaster.ui.main_window import MainWindow  # noqa: E402
from photomaster.search import FilterState  # noqa: E402


def pump(sec=0.3):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


w = MainWindow()
w.resize(1440, 900)
w.show()
pump(0.5)
w.start_analysis(scan=True)
t0 = time.time()
while w.worker is None or w.worker.isRunning():
    pump(0.2)
    if time.time() - t0 > 180:
        raise SystemExit("analyse trop longue")
pump(1.0)
print("statut :", w.status_label.text())
print("photos affichées :", len(w.ctx.result.ids))
assert len(w.ctx.result.ids) == 40

# chantier + nom de personne pour de belles captures
db = w.ctx.lib.db
db.x("""INSERT INTO chantiers(name, client, city, lat, lon, radius_m, start_date, end_date, ouvrage, status, created_at)
        VALUES('Bassin Bédoin','Mairie de Bédoin','Bédoin',44.1243,5.1804,500,'2025-06-01','2025-06-30','Bassin','Terminé',1)""")
from photomaster.chantiers import auto_assign  # noqa: E402
auto_assign(w.ctx.lib)
pid = db.scalar("SELECT id FROM persons LIMIT 1")
if pid:
    db.x("UPDATE persons SET name='Noémie' WHERE id=?", (pid,))
db.x("UPDATE photos SET favorite=1, rating=4 WHERE filename IN ('IMG_0003.jpg','IMG_0006.jpg')")
db.x("UPDATE photos SET phase='Avant', note='Terrassement avant pose de la bâche' WHERE filename='chantier_0.jpg'")
w.refresh_all()
pump(1.5)
w.grab().save(str(OUT / "1_photos.png"))

w.search.setText("photos prises au Mont Ventoux")
w.do_search()
pump(1.5)
print("recherche Ventoux :", len(w.ctx.result.ids), w.ctx.result.understood)
w.grab().save(str(OUT / "2_recherche.png"))

# similaires
ref = db.scalar("SELECT id FROM photos WHERE filename='IMG_0001.jpg'")
w.actions_.find_similar(ref)
pump(1.0)
print("similaires :", len(w.ctx.result.ids))
w.ctx.clear_filter()
pump(0.5)

# visionneuse
w.open_viewer(db.scalar("SELECT id FROM photos WHERE filename='portrait_1.jpg'"))
pump(2.0)
v = w.viewers[-1]
v.faces_btn.click()
pump(1.0)
v.grab().save(str(OUT / "3_visionneuse.png"))
v.next()
pump(0.5)
v.close()
pump(0.3)

# onglets
w.tabs.setCurrentWidget(w.people)
pump(0.5)
if w.people.persons.count() > 1:
    w.people.persons.item(1).setSelected(True)
pump(0.5)
w.grab().save(str(OUT / "4_personnes.png"))

w.tabs.setCurrentWidget(w.triage)
w.triage.run()
t0 = time.time()
while w.triage.worker.isRunning() and time.time() - t0 < 60:
    pump(0.2)
pump(0.8)
w.triage.tabs.setCurrentIndex(1)
pump(0.5)
w.grab().save(str(OUT / "5_doublons.png"))

w.tabs.setCurrentWidget(w.chantiers)
pump(0.5)
w.chantiers.table.selectRow(0)
pump(0.8)
w.grab().save(str(OUT / "6_chantiers.png"))

w.tabs.setCurrentWidget(w.map)
pump(6.0)
w.grab().save(str(OUT / "7_carte.png"))

# dialogues
from photomaster.ui.dialogs import SettingsDialog, ChantierDialog, TagEditorDialog  # noqa: E402
d = SettingsDialog(w.ctx, w)
d.show()
pump(0.5)
d.grab().save(str(OUT / "8_reglages.png"))
d.close()
d = ChantierDialog(w.ctx, db.scalar("SELECT id FROM chantiers"), [], w)
d.show()
pump(0.3)
d.grab().save(str(OUT / "9_fiche_chantier.png"))
d.close()
d = TagEditorDialog(w.ctx, [ref], w)
d.show()
pump(0.2)
d.close()

# menu contextuel construit sans erreur
m = w.actions_.build_menu([ref])
print("menu :", len(m.actions()), "entrées")

# thème sombre
from photomaster.ui.theme import apply_theme  # noqa: E402
apply_theme(app, "dark")
w.tabs.setCurrentIndex(0)
w.ctx.update_filter(chantier_id=db.scalar("SELECT id FROM chantiers"))
pump(1.5)
w.grab().save(str(OUT / "10_sombre_chantier.png"))
print("captures :", OUT)
w.close()
pump(0.5)
print("TEST INTERFACE OK ✔")
