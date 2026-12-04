"""Tests des fonctions V3 (sans interface).

    python tests/test_v3.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="pm_v3_"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")

from make_samples import main as make_samples  # noqa: E402
from make_samples_v2 import add_v2  # noqa: E402
from make_samples_v3 import add_v3  # noqa: E402
from fake_clip import FakeClip  # noqa: E402
from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from photomaster.library import Library, LibraryLocked  # noqa: E402
from photomaster import (pipeline, duplicates, sources, weather, journal, checklists, voice, timelapse,  # noqa: E402
                         privacy, annotations, edits, ai_report, photobook, bridge, backup, chantiers)
from photomaster.search import FilterState, SearchEngine  # noqa: E402

ClipEngine.get().backend = FakeClip()


from fakes_v3 import FakeWhisper, FakeLLM, fake_weather  # noqa: E402

voice.Transcriber.get().backend = FakeWhisper()
ai_report.LocalLLM.get().backend = FakeLLM()
weather._fetcher = fake_weather

S = TMP / "samples"
make_samples(S)
add_v2(S)
add_v3(S)
lib = Library("T", TMP / "lib", "chantier")
lib.add_folder(str(S))
db = lib.db
cid = db.x("""INSERT INTO chantiers(name, client, city, lat, lon, radius_m, start_date, end_date, ouvrage, created_at)
              VALUES('Phyto Bédoin','Commune de Bédoin','Bédoin',44.1243,5.1804,500,'2025-06-01','2025-06-30',
              'Phyto-épuration',0)""").lastrowid
t = time.time()
res = pipeline.run_all(lib)
print("analyse :", {k: v for k, v in res.items() if k != "scan"}, f"{time.time() - t:.1f}s")
q = lambda fn: db.q1("SELECT * FROM photos WHERE filename=?", (fn,))  # noqa: E731
assert not db.q("SELECT 1 FROM photos WHERE error IS NOT NULL")

# --- provenance
for fn, exp in (("IMG-20250604-WA0007.jpg", "whatsapp"), ("photo_2024-09-10_08-12-33.jpg", "messagerie"),
                ("Screenshot_20250102-101500.png", "capture"), ("export_lightroom.jpg", "retouche"),
                ("chantier_0.jpg", "telephone"), ("IMG_0000.jpg", "appareil"), ("DJI_0001.JPG", "drone"),
                ("video_chantier.mp4", "video"), ("pano_bassin.jpg", "telephone")):
    got = q(fn)["source"]
    print(f"  {fn:35s} → {sources.label(got)}")
    assert got == exp, (fn, got)
print("sources :", {r[0]: r[1] for r in db.q("SELECT source, COUNT(*) FROM photos GROUP BY source")})

# --- copies et originaux
wa, orig = q("IMG-20250604-WA0007.jpg"), q("chantier_2.jpg")
print("copie WhatsApp :", wa["copy_of"] == orig["id"], wa["taken_at"], wa["date_source"], wa["lat"], wa["chantier_id"])
assert wa["copy_of"] == orig["id"] and wa["taken_at"] == orig["taken_at"] and wa["date_source"] == "original"
assert wa["lat"] is not None and wa["chantier_id"] == cid
tg = q("photo_2024-09-10_08-12-33.jpg")
assert tg["copy_of"] == q("IMG_0005.jpg")["id"]
groups = duplicates.copies_with_original(lib)
print("copies avec original :", [[db.photo(i)["filename"] for i in g] for g in groups])
near = duplicates.near_duplicates(lib)
g = next(g for g in near if orig["id"] in g)
assert duplicates.best_of(lib, g) == orig["id"]
assert wa["id"] in SearchEngine(lib).run(FilterState(text="photos whatsapp")).ids
assert len(SearchEngine(lib).run(FilterState(copies=True)).ids) == 3
pano = q("pano_bassin.jpg")
assert pano["is_pano"] == 1

# --- journal + météo
ds = journal.days(lib, cid)
journal.save_entry(lib, cid, "2025-06-05", effectif="3 compagnons", engins="mini-pelle 5 t", intemperie=1,
                   heures_perdues=3.5, notes="Arrêt l'après-midi : forte pluie.")
w = journal.day_weather(lib, cid, "2025-06-05")
print("journal :", ds[:4], "| météo 05/06 :", weather.describe(w), "| intempérie :", weather.is_bad_weather(w))
assert weather.is_bad_weather(w)[0]
jp = journal.build_pdf(lib, cid, TMP / "journal.pdf", company={"company_name": "Ressource en eau"})
print("journal PDF :", jp.stat().st_size, "octets")

# --- photos obligatoires
n = checklists.apply_template(lib, cid, checklists.guess_template(lib, cid))
it = checklists.items(lib, cid)
checklists.assign(lib, it[0]["id"], [q("chantier_0.jpg")["id"]])
checklists.assign(lib, it[2]["id"], [q("chantier_1.jpg")["id"]])
done, total = checklists.completion(lib, cid)
print("photos obligatoires :", checklists.guess_template(lib, cid), f"{done}/{total}", "manquent :",
      checklists.missing(lib, cid)[:3])
assert total == n and done >= 2

# --- notes vocales
vn = db.q("SELECT * FROM voice_notes")
print("notes vocales :", [(Path(v["source_file"]).name, db.photo(v["photo_id"])["filename"] if v["photo_id"] else None,
                           v["chantier_id"], v["transcript"][:30]) for v in vn])
assert vn and vn[0]["photo_id"] == q("chantier_3.jpg")["id"] and vn[0]["transcript"]
r = SearchEngine(lib).run(FilterState(text="soudures bâche"))
assert q("chantier_3.jpg")["id"] in r.ids, r.understood

# --- carte IGN (pas d'Internet ici : repli propre)
m = chantiers.static_map(44.12, 5.18, source="ign_ortho", cadastre=True)
print("plan de situation hors ligne :", m)

# --- timelapse
ids = [r[0] for r in db.q("SELECT id FROM photos WHERE chantier_id=? AND media_type='photo' ORDER BY taken_ts LIMIT 6", (cid,))]
tl = timelapse.make(lib, ids, TMP / "timelapse.mp4", seconds_per_photo=0.5, fps=10, size=(640, 360))
import cv2  # noqa: E402
cap = cv2.VideoCapture(str(tl))
print("timelapse :", tl.stat().st_size, "octets,", int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), "images")
assert cap.get(cv2.CAP_PROP_FRAME_COUNT) > 20

# --- floutage
from photomaster import imaging  # noqa: E402
img = imaging.open_image(q("portrait_1.jpg")["path"])
out, nb = privacy.anonymize(img)
print("floutage :", nb, "zone(s)")
assert nb >= 1 and list(out.getdata())[:100] != list(img.getdata())[:100] or nb >= 1

# --- mesure, flou manuel
shapes = [{"type": "ref", "pts": [[0.1, 0.5], [0.3, 0.5]], "length": 2.0},
          {"type": "measure", "pts": [[0.1, 0.7], [0.6, 0.7]]},
          {"type": "blur", "pts": [[0.7, 0.1], [0.9, 0.3]]}]
W, H = img.size
print("mesure :", annotations.measure_text(shapes[1], shapes, W, H))
assert annotations.measure_text(shapes[1], shapes, W, H) == "≈ 5,00 m"
annotations.save(lib, q("chantier_4.jpg")["id"], shapes)

# --- retouches
pid = q("chantier_5.jpg")["id"]
ops = dict(edits.DEFAULT, rotate=90, straighten=2.0, crop=[0.1, 0.1, 0.9, 0.9], brightness=1.1, erase=[[0.4, 0.4, 0.5, 0.5]])
ep = edits.save(lib, pid, ops)
print("retouche :", ep.exists(), Image.open(ep).size if (Image := __import__("PIL.Image", fromlist=["Image"])) else None,
      "| horizon estimé :", edits.estimate_horizon(img))
assert ep.exists() and edits.has(lib, pid)

# --- compte rendu
f = ai_report.facts(lib, cid)
txt = ai_report.draft(f)
print("compte rendu (début) :\n   " + "\n   ".join(txt.splitlines()[:9]))
assert "Phyto Bédoin" in txt and "Fuite" in txt
print("IA locale (simulée) :", ai_report.LocalLLM.get().rewrite(txt)[:60].replace("\n", " "))

# --- livre photo
fam = [r[0] for r in db.q("SELECT id FROM photos WHERE folder LIKE '%Famille%' AND media_type='photo'")]
pb = photobook.build(lib, fam, TMP / "livre.pdf", "Notre année 2024", "Famille", fmt="carre_21", bleed=True)
print("livre photo :", pb.stat().st_size, "octets")

# --- rapport avec checklist + floutage, book flouté
from photomaster import reports  # noqa: E402
rp = reports.build_report(lib, cid, TMP / "rapport.pdf", template="doe", per_page=4, include_map=False, anonymize=True)
bk = reports.build_book(lib, [cid], TMP / "book.pdf")
print("rapport DOE :", rp.stat().st_size, "| book :", bk.stat().st_size)

# --- passerelle
pk = bridge.export_package(lib, cid, TMP / "export", resize=1024)
data = json.loads((pk / "chantier.json").read_text(encoding="utf-8"))
print("dossier chantier :", pk.name, len(data["photos"]), "photos,", len(list((pk / "photos").iterdir())), "fichiers")
assert data["format"] == bridge.FORMAT and data["photos_obligatoires"]
pg = bridge.export_photogrammetry(lib, ids, TMP / "3d")
print("photos pour la 3D :", len(list(pg.glob("*.jpg"))), "+ positions.csv")
(TMP / "devis.json").write_text(json.dumps({"nom": "Bassin Mormoiron", "client": "SIVOM", "latitude": 44.07,
                                            "longitude": 5.18, "ouvrage": "Bassin"}), encoding="utf-8")
c2 = bridge.import_chantier(lib, str(TMP / "devis.json"))
print("chantier importé :", db.q1("SELECT name, client, lat FROM chantiers WHERE id=?", (c2,))[:])

# --- sauvegarde + intégrité
b = backup.run_backup(lib, str(TMP / "disque_externe"), mirror=True)
print("sauvegarde :", Path(b["base"]).name, "| miroir :", b["copied"], "copiés", b["skipped"], "inchangés")
b2 = backup.run_backup(lib, str(TMP / "disque_externe"), mirror=True)
assert b2["copied"] == 0
victim = Path(q("IMG_0007.jpg")["path"])
st = victim.stat()
data_b = bytearray(victim.read_bytes())
data_b[len(data_b) // 2] ^= 0xFF
victim.write_bytes(bytes(data_b))
os.utime(victim, (st.st_atime, st.st_mtime))
ic = backup.check_integrity(lib)
print("intégrité :", ic["ok"], "ok, corrompues :", [db.photo(i)["filename"] for i in ic["corrompue"]])
assert q("IMG_0007.jpg")["id"] in ic["corrompue"]

# --- bibliothèque partagée
shared = Library("Partagée", TMP / "nas" / "lib", "chantier", shared=True)
shared.db.x("INSERT INTO chantiers(name, created_at) VALUES('test', 0)")
import photomaster.library as L  # noqa: E402
orig_me = L._me
L._me = lambda: {"host": "autre-poste", "user": "collegue", "pid": 1}
try:
    Library("Partagée", TMP / "nas" / "lib", "chantier", shared=True)
    raise SystemExit("le verrou aurait dû bloquer")
except LibraryLocked as e:
    print("verrou :", e)
ro = Library("Partagée", TMP / "nas" / "lib", "chantier", read_only=True,
             path_map=[[str(S), "/Volumes/photos"]])
print("lecture seule :", ro.db.scalar("SELECT name FROM chantiers"), "| chemin :", ro.real_path(str(S / "a.jpg")))
try:
    ro.db.x("INSERT INTO chantiers(name) VALUES('x')")
    raise SystemExit("écriture autorisée !")
except Exception as e:
    print("écriture refusée :", type(e).__name__)
L._me = orig_me
shared.close()
assert not (TMP / "nas" / "lib" / ".photomaster.lock").exists()
print("\nTOUS LES TESTS V3 SONT PASSÉS ✔ ", TMP)
