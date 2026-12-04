"""Test de bout en bout du cœur (sans interface).

    python tests/test_core.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

TMP = Path(tempfile.mkdtemp(prefix="pm_test_"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")

from make_samples import main as make_samples  # noqa: E402
from photomaster.library import Library  # noqa: E402
from photomaster import pipeline, duplicates, chantiers, export  # noqa: E402
from photomaster.search import FilterState, SearchEngine, QueryParser  # noqa: E402
from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from photomaster.ai.faces import merge_persons  # noqa: E402

use_fake = "--real-clip" not in sys.argv
if use_fake:
    from fake_clip import FakeClip
    ClipEngine.get().backend = FakeClip()

samples = TMP / "samples"
make_samples(samples)

lib = Library("Test", TMP / "lib", "famille")
lib.add_folder(str(samples))
lib.settings["ai_description"] = True


def prog(stage, a, b):
    pass


res = pipeline.run_all(lib, prog)
print("analyse :", res)
db = lib.db
n = db.scalar("SELECT COUNT(*) FROM photos")
errs = db.q("SELECT filename, error FROM photos WHERE error IS NOT NULL")
print("photos :", n, "erreurs :", [tuple(e) for e in errs])
assert n == 40, n
assert not errs

p = db.q1("SELECT * FROM photos WHERE filename='IMG_0000.jpg'")
print("IMG_0000 :", p["taken_at"], p["lat"], p["lon"], p["place_city"], p["place_dept"], p["place_poi"], p["colors"])
assert p["place_poi"] == "Mont Ventoux"
assert p["taken_at"].startswith("2024-07-14")
w = db.q1("SELECT * FROM photos WHERE filename LIKE 'WhatsApp%'")
print("WhatsApp :", w["taken_at"], w["date_source"])
assert w["taken_at"].startswith("2022-05-14") and w["date_source"] == "nom"
c = db.q1("SELECT * FROM photos WHERE filename='chantier_0.jpg'")
print("chantier_0 :", c["place_city"], c["place_dept"], c["camera_model"])

# étiquettes
print("étiquettes (faux CLIP) :", db.scalar("SELECT COUNT(*) FROM photo_tags"))
print("description :", db.q1("SELECT description FROM photos WHERE filename='IMG_0000.jpg'")[0])

# visages
nf = db.scalar("SELECT COUNT(*) FROM faces")
persons = db.q("SELECT id, (SELECT COUNT(*) FROM faces f WHERE f.person_id=p.id) AS n FROM persons p")
print("visages :", nf, "personnes :", [tuple(r) for r in persons])
assert nf >= 3, "visages non détectés"
assert len(persons) >= 1
pid = persons[0]["id"]
db.x("UPDATE persons SET name='Noémie' WHERE id=?", (pid,))

# doublons
ex = duplicates.exact_duplicates(lib)
near = duplicates.near_duplicates(lib)
q = duplicates.quality_lists(lib)
names = lambda ids: [db.photo(i)["filename"] for i in ids]
print("doublons exacts :", [names(g) for g in ex])
print("quasi-doublons :", [names(g) for g in near][:5])
print("floues :", names(q["blur"]), "sombres :", names(q["dark"]))
assert any("copie_IMG_0000.jpg" in names(g) for g in ex)
assert any("IMG_0001_petit.jpg" in names(g) for g in near)
assert "floue.jpg" in names(q["blur"])
assert "sombre.jpg" in names(q["dark"])

# chantiers
cid = db.x("""INSERT INTO chantiers(name, client, city, lat, lon, radius_m, start_date, end_date, ouvrage, created_at)
              VALUES('Bassin Bédoin','Mairie de Bédoin','Bédoin',44.1243,5.1804,500,'2025-06-01','2025-06-30','Bassin',0)""").lastrowid
nassign = chantiers.auto_assign(lib)
print("photos rattachées au chantier :", nassign)
assert nassign == 8
pdf = chantiers.build_report(lib, cid, TMP / "rapport.pdf")
print("rapport :", pdf, pdf.stat().st_size, "octets")

# recherche
se = SearchEngine(lib)
for text in ["photos prises au Mont Ventoux", "Noémie", "photos de 2025", "chantier Bassin Bédoin",
             "terrasses en bois réalisées en 2025", "Noémie et les enfants été 2024", "photos floues",
             "passerelle en bois au-dessus de l'eau", "juillet 2024"]:
    r = se.run(FilterState(text=text))
    print(f"« {text} » → {len(r.ids)} photos | compris : {r.understood}")
r = se.run(FilterState(text="photos prises au Mont Ventoux"))
assert len(r.ids) == 8 + 1 - 0 or len(r.ids) >= 8
r = se.run(FilterState(text="Noémie"))
assert len(r.ids) >= 3
r = se.run(FilterState(text="photos de 2025 chantier Bassin Bédoin"))
assert len(r.ids) == 8, r.ids

# similaires
ref = db.q1("SELECT id FROM photos WHERE filename='IMG_0001.jpg'")[0]
r = se.run(FilterState(similar_to=ref))
print("similaires à IMG_0001 :", [(db.photo(i)["filename"], round(r.scores[i], 2)) for i in r.ids[:4]])
assert db.photo(r.ids[0])["filename"] == "IMG_0001_petit.jpg"

# zone géographique
r = se.run(FilterState(bbox=(44.0, 5.0, 44.3, 5.4)))
print("zone Ventoux/Bédoin :", len(r.ids))

# retag après modification de la taxonomie
lib.taxonomy.add_label("Gabions", "Gabion test", ["un test"], ["zzz"])
pipeline.retag(lib)

# export + sauvegarde
done, errs = export.export_photos(lib, r.ids[:3], TMP / "export", max_side=1024)
print("export :", done, errs)
b = export.backup(lib, TMP / "sauvegarde.zip")
print("sauvegarde :", b.stat().st_size, "octets")

# fusion de personnes
if len(persons) > 1:
    merge_persons(db, persons[0]["id"], persons[1]["id"])

# rescan : fichier supprimé
(samples / "Famille" / "sombre.jpg").unlink()
print("rescan :", pipeline.scan_folders(lib))
assert db.scalar("SELECT missing FROM photos WHERE filename='sombre.jpg'") == 1

# corbeille
duplicates.reject(lib, [ref], "test")
assert se.run(FilterState(view="rejected")).ids == [ref]
duplicates.restore(lib, [ref])
print("\nTOUS LES TESTS DU CŒUR SONT PASSÉS ✔  (dossier :", TMP, ")")
