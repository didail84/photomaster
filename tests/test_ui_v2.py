"""Test de l'interface V2 hors écran + captures.

    QT_QPA_PLATFORM=offscreen python tests/test_ui_v2.py [dossier_captures]
"""
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="pm_ui2_"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else TMP / "shots")
OUT.mkdir(parents=True, exist_ok=True)

from make_samples import main as make_samples, scene, save_with_exif  # noqa: E402
from make_samples_v2 import add_v2  # noqa: E402
from fake_clip import FakeClip  # noqa: E402
from PySide6.QtCore import Qt, QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication(sys.argv)

from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from photomaster.config import AppSettings  # noqa: E402
from photomaster.library import Library  # noqa: E402

ClipEngine.get().backend = FakeClip()
S = TMP / "samples"
make_samples(S)
add_v2(S)
st = AppSettings()
st.data["current_library"] = "Chantiers"
st.data.update({"company_name": "Ressource en eau — Aménagements", "company_address": "84410 Bédoin",
                "company_logo": str(ROOT / "photomaster/assets/icon.png")})
st.save()
entry = st.library_entry("Chantiers")
Library("Chantiers", entry["path"], "chantier").add_folder(str(S))

from photomaster.ui.main_window import MainWindow  # noqa: E402
from photomaster import plans, reserves, annotations  # noqa: E402
from photomaster.chantiers import auto_assign  # noqa: E402


def pump(sec=0.3):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def wait_worker(w, limit=240):
    t0 = time.time()
    while w is None or w.isRunning():
        pump(0.2)
        if time.time() - t0 > limit:
            raise SystemExit("trop long")


w = MainWindow()
w.resize(1480, 920)
w.show()
pump(0.5)
w.start_analysis(scan=True)
wait_worker(w.worker)
pump(1)
print("statut :", w.status_label.text(), "| photos :", len(w.ctx.result.ids))
lib = w.ctx.lib
db = lib.db
cid = db.x("""INSERT INTO chantiers(name, client, city, lat, lon, radius_m, start_date, end_date, ouvrage, status,
              materiaux, maitre_ouvrage, description, created_at)
              VALUES('Bassin Bédoin','Mairie de Bédoin','Bédoin',44.1243,5.1804,500,'2025-06-01','2025-06-30','Bassin',
              'Terminé','Géomembrane EPDM, gabions','Commune de Bédoin','Bassin de rétention paysager.',1)""").lastrowid
auto_assign(lib)
ids = [r[0] for r in db.q("SELECT id FROM photos WHERE chantier_id=? ORDER BY taken_ts", (cid,))]
db.set_many(ids[:3], phase="Avant")
db.set_many(ids[3:7], phase="Pendant")
db.set_many(ids[7:], phase="Après")
db.set_many([ids[0], ids[-1]], repere="Bassin depuis le portail")
annotations.save(lib, ids[1], [{"type": "arrow", "pts": [[0.1, 0.1], [0.45, 0.45]], "color": "#e53935"},
                               {"type": "cote", "pts": [[0.2, 0.85], [0.8, 0.85]], "color": "#fdd835", "text": "4,50 m"},
                               {"type": "text", "pts": [[0.5, 0.4]], "text": "Trop-plein", "color": "#ffffff"}])
pl = plans.import_plan(lib, cid, str(S / "plan_bassin.pdf"), "Plan masse")
for k, i in enumerate(ids[:5]):
    plans.set_pin(lib, pl, i, 0.25 + 0.12 * k, 0.55)
r1 = reserves.create(lib, cid, "Bâche plissée angle nord", "", "Angle nord", "Entreprise X", "2025-07-15", [ids[0]])
reserves.create(lib, cid, "Gabion déformé", "", "Talus est", "Sous-traitant Y", "2025-07-30", [ids[1]])
reserves.lift(lib, r1, [ids[2]])
reserves.update(lib, r1, plan_id=pl, x=0.7, y=0.3)
save_with_exif(scene(801), S / "Chantiers" / "Bedoin_bassin" / "nouvelle_iphone.jpg", datetime(2025, 6, 20, 10, 0),
               None, model="iPhone 15")
w.start_analysis(scan=True)
wait_worker(w.worker)
pump(1)
w.refresh_all()
pump(1)
w.grab().save(str(OUT / "01_photos.png"))

# chantier : photos, frise, plans, réserves
w.tabs.setCurrentWidget(w.chantiers)
pump(0.5)
w.chantiers.select_chantier(cid)
pump(0.8)
for k, name in ((1, "02_frise"), (2, "03_plan"), (3, "04_reserves")):
    w.chantiers.tabs.setCurrentIndex(k)
    pump(1.0)
    if k == 2:
        w.chantiers.plans.fit()
        pump(0.3)
    w.grab().save(str(OUT / f"{name}.png"))

# à trier, souvenirs, rafales
w.tabs.setCurrentWidget(w.inbox)
pump(0.8)
print("à trier :", w.tabs.tabText(w.tabs.indexOf(w.inbox)))
w.grab().save(str(OUT / "05_a_trier.png"))
w.tabs.setCurrentWidget(w.memories)
pump(0.8)
w.grab().save(str(OUT / "06_souvenirs.png"))
w.tabs.setCurrentWidget(w.triage)
w.triage.run()
wait_worker(w.triage.worker)
pump(0.8)
w.triage.tabs.setCurrentIndex(2)
pump(0.5)
w.grab().save(str(OUT / "07_rafales.png"))

# annotateur
from photomaster.ui.annotator import AnnotationEditor  # noqa: E402
ed = AnnotationEditor(lib, ids[1], w)
ed.resize(1200, 800)
ed.show()
pump(0.8)
ed.add_shape({"type": "ellipse", "pts": [[0.55, 0.55], [0.8, 0.8]], "color": "#43a047"})
ed.add_shape({"type": "number", "pts": [[0.9, 0.12]], "text": "1", "color": "#1e88e5"})
pump(0.5)
ed.grab().save(str(OUT / "08_annotation.png"))
ed.save()
pump(0.3)

# comparateur
from photomaster.ui.compare import CompareDialog, side_by_side_image  # noqa: E402
cd = CompareDialog(w.ctx, ids[0], ids[-1], ids, w)
cd.resize(1200, 780)
cd.show()
pump(1.0)
cd.grab().save(str(OUT / "09_comparer_rideau.png"))
cd.mode.setCurrentIndex(1)
pump(0.5)
cd.grab().save(str(OUT / "10_comparer_cote.png"))
side_by_side_image(lib, ids[0], ids[-1]).save(OUT / "avant_apres.jpg")
cd.close()

# visionneuse : photo annotée + vidéo
w.open_viewer(ids[1], ids)
pump(1.5)
w.viewers[-1].grab().save(str(OUT / "11_visionneuse_annotee.png"))
w.viewers[-1].close()
vid = db.scalar("SELECT id FROM photos WHERE media_type='video'")
w.open_viewer(vid, [vid])
pump(1.5)
w.viewers[-1].grab().save(str(OUT / "12_video.png"))
w.viewers[-1].close()
pump(0.3)

# dialogues
from photomaster.ui.report_dialogs import ReportDialog, BookDialog, GalleryDialog  # noqa: E402
from photomaster.ui.reserves_view import ReserveDialog  # noqa: E402
from photomaster.ui.dialogs import SettingsDialog  # noqa: E402
for name, d in (("13_rapport", ReportDialog(w.ctx, cid, [], "visite", w)), ("14_book", BookDialog(w.ctx, w)),
                ("15_reserve", ReserveDialog(w.ctx, cid, r1, (), w)), ("16_galerie", GalleryDialog(w.ctx, ids, "Bassin", w))):
    d.show()
    pump(0.4)
    d.grab().save(str(OUT / f"{name}.png"))
    d.close()
sd = SettingsDialog(w.ctx, w)
sd.show()
tabs = sd.findChildren(type(w.tabs))[0]
for i in range(tabs.count()):
    if tabs.tabText(i) in ("Rapports et entreprise", "Automatisations", "Analyse et sensibilité"):
        tabs.setCurrentIndex(i)
        pump(0.3)
        sd.grab().save(str(OUT / f"17_reglages_{i}.png"))
sd.close()

# menu contextuel + recherche
m = w.actions_.build_menu(ids[:2])
print("menu :", [a.text() for a in m.actions() if a.text()][:14])
w.tabs.setCurrentIndex(0)
w.search.setText("bon de livraison pvc")
w.do_search()
pump(1)
print("recherche :", len(w.ctx.result.ids), w.ctx.result.understood)
w.ctx.update_filter(text="", media="video")
pump(0.5)
print("vidéos :", len(w.ctx.result.ids))
w.ctx.clear_filter()
pump(0.5)

# carte satellite
w.chantiers.select_chantier(cid)
w.chantiers.satellite()
pump(5)
w.grab().save(str(OUT / "18_carte.png"))
w.close()
pump(0.5)
print("captures :", OUT)
print("TEST INTERFACE V2 OK ✔")
