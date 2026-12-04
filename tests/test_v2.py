"""Tests des fonctions V2 (sans interface).

    python tests/test_v2.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="pm_v2_"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")

from make_samples import main as make_samples, scene, save_with_exif  # noqa: E402
from make_samples_v2 import add_v2  # noqa: E402
from fake_clip import FakeClip  # noqa: E402
from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from photomaster.library import Library  # noqa: E402
from photomaster import (pipeline, annotations, plans, reserves, reports, gallery, xmp, rules, memories,  # noqa: E402
                         inbox, geotag, ocr, export)
from photomaster.ai import aesthetic  # noqa: E402
from photomaster.search import FilterState, SearchEngine  # noqa: E402
from photomaster.chantiers import auto_assign  # noqa: E402

ClipEngine.get().backend = FakeClip()
S = TMP / "samples"
make_samples(S)
add_v2(S)
lib = Library("T", TMP / "lib", "chantier")
lib.add_folder(str(S))
lib.settings["ocr_mode"] = "all"
t = time.time()
res = pipeline.run_all(lib)
print("analyse :", {k: v for k, v in res.items() if k != "scan"}, f"{time.time() - t:.1f}s")
db = lib.db
q = lambda fn: db.q1("SELECT * FROM photos WHERE filename=?", (fn,))  # noqa: E731
errs = [tuple(r) for r in db.q("SELECT filename, error FROM photos WHERE error IS NOT NULL")]
assert not errs, errs

# vidéo
v = q("video_chantier.mp4")
print("vidéo :", v["media_type"], v["duration"], v["width"], v["height"], lib.thumb_path(v["id"]).exists())
assert v["media_type"] == "video" and 2.5 < v["duration"] < 3.5
# drone
dj = q("DJI_0001.JPG")
print("drone :", dj["is_drone"], dj["rel_alt"], dj["gimbal_pitch"])
assert dj["is_drone"] == 1 and abs(dj["rel_alt"] - 52.3) < 0.01
# OCR
bl = q("bon_livraison.jpg")
print("OCR :", (bl["ocr_text"] or "").replace("\n", " | "))
assert "PVC" in (bl["ocr_text"] or "")
r = SearchEngine(lib).run(FilterState(text="pvc 110"))
assert bl["id"] in r.ids, r.understood
print("recherche « pvc 110 » →", [db.photo(i)["filename"] for i in r.ids], r.understood)
# position estimée d'après les voisines
nb = q("reflex_sans_gps.jpg")
print("voisine :", nb["lat"], nb["geo_source"], nb["place_city"])
assert nb["geo_source"] == "voisine"
# GPX
gp = q("reflex_gpx.jpg")
from datetime import datetime as _dt, timezone as _tz
# la photo est à 14:10 heure de Paris (UTC+2) = 12:10Z, quel que soit le fuseau de la machine de test
offset = (_dt(2025, 6, 6, 12, 10, tzinfo=_tz.utc).timestamp() - _dt(2025, 6, 6, 14, 10).timestamp()) / 60
out = geotag.apply_gpx(lib, [str(S / "trace.gpx")], offset_minutes=offset)
gp = q("reflex_gpx.jpg")
print("GPX :", out, gp["lat"], gp["lon"], gp["geo_source"])
assert gp["geo_source"] == "gpx" and abs(gp["lat"] - 44.205) < 0.002
# rafales + meilleure
groups = aesthetic.bursts(lib, 3)
names = [[db.photo(i)["filename"] for i in g] for g in groups]
best = db.photo(aesthetic.best_in(lib, groups[0]))["filename"]
print("rafales :", names, "meilleure :", best)
assert any("rafale_1.jpg" in g for g in names) and best != "rafale_1.jpg"
# annotations
pid = q("chantier_0.jpg")["id"]
shapes = [{"type": "arrow", "pts": [[0.1, 0.1], [0.5, 0.5]], "color": "#e53935", "width": 0.006},
          {"type": "cote", "pts": [[0.2, 0.8], [0.8, 0.8]], "color": "#fdd835", "text": "3,20 m"},
          {"type": "text", "pts": [[0.55, 0.3]], "text": "Fuite ici", "color": "#ffffff"},
          {"type": "ellipse", "pts": [[0.4, 0.4], [0.6, 0.6]], "color": "#43a047"},
          {"type": "number", "pts": [[0.9, 0.1]], "text": "1", "color": "#1e88e5"},
          {"type": "free", "pts": [[0.1, 0.9], [0.2, 0.85], [0.3, 0.9]], "color": "#8e24aa"}]
ap = annotations.save(lib, pid, shapes)
print("annotation :", ap, ap.exists())
assert ap.exists() and annotations.has(lib, pid)
assert pid in SearchEngine(lib).run(FilterState(annotated=True)).ids
# chantier + plan + réserves
cid = db.x("""INSERT INTO chantiers(name, client, city, lat, lon, radius_m, start_date, end_date, ouvrage, materiaux,
              maitre_ouvrage, description, created_at) VALUES('Bassin Bédoin','Mairie de Bédoin','Bédoin',44.1243,5.1804,500,
              '2025-06-01','2025-06-30','Bassin','Géomembrane EPDM, gabions','Commune de Bédoin',
              'Création d''un bassin de rétention paysager.',0)""").lastrowid
n = auto_assign(lib)
ids = [r[0] for r in db.q("SELECT id FROM photos WHERE chantier_id=? ORDER BY taken_ts", (cid,))]
print("chantier :", n, "photos")
plan_png = TMP / "plan.png"
scene(900, 1600, 1000).save(plan_png)
pl1 = plans.import_plan(lib, cid, str(plan_png), "Plan masse image")
pl2 = plans.import_plan(lib, cid, str(S / "plan_bassin.pdf"), "Plan masse PDF")
print("plans :", pl1, pl2, plans.pdf_page_count(str(S / "plan_bassin.pdf")))
for k, i in enumerate(ids[:4]):
    plans.set_pin(lib, pl2, i, 0.2 + 0.15 * k, 0.5)
r1 = reserves.create(lib, cid, "Bâche plissée angle nord", "Reprendre la pose", "Angle nord", "Entreprise X",
                     "2025-07-15", [ids[0]])
r2 = reserves.create(lib, cid, "Gabion déformé", "", "Talus est", "Sous-traitant Y", None, [ids[1]])
reserves.lift(lib, r1, [ids[2]])
reserves.update(lib, r2, plan_id=pl2, x=0.7, y=0.3)
print("réserves :", reserves.summary(lib, cid))
company = {"company_name": "Ressource en eau — Aménagements", "company_address": "84410 Bédoin",
           "company_contact": "04 00 00 00 00", "company_logo": str(ROOT / "photomaster/assets/icon.png"),
           "report_color": "#1f4e3d", "report_author": "D. Beltran"}
for tpl, pp in (("visite", 2), ("reception", 2), ("doe", 4)):
    f = reports.build_report(lib, cid, TMP / f"rapport_{tpl}.pdf", template=tpl, per_page=pp, company=company,
                             include_map=False)
    print("rapport", tpl, f.stat().st_size, "octets")
bk = reports.build_book(lib, [cid], TMP / "book.pdf", company=company, subtitle="Aménagements et ressource en eau")
print("book :", bk.stat().st_size, "octets")
g = gallery.export_gallery(lib, ids, TMP / "galerie", "Bassin Bédoin", "Juin 2025", group_by="date", stamp=True,
                           company=company)
print("galerie :", g, len(list((g / "photos").iterdir())), "photos")
gz = gallery.export_gallery(lib, ids[:3], TMP / "galerie2", "Test", make_zip=True)
assert gz.suffix == ".zip" and gz.exists()
# export annoté + tampon
done, errs = export.export_photos(lib, [pid], TMP / "export", use_annotated=True, stamp=True)
print("export annoté :", done, errs, [p.name for p in (TMP / "export").iterdir()])
# XMP
db.add_manual_tag([pid], "Test XMP")
db.update_photo(pid, rating=4, note="Remarque XMP")
sid = xmp.write_many(lib, [pid], "sidecar")
sc = xmp.sidecar_path(q("chantier_0.jpg")["path"])
back = xmp.read_existing(q("chantier_0.jpg")["path"])
print("XMP sidecar :", sid, sc.name, back)
assert "Test XMP" in back["tags"] and back["rating"] == 4
pid2 = q("chantier_1.jpg")["id"]
before = open(q("chantier_1.jpg")["path"], "rb").read()
emb = xmp.write_many(lib, [pid2], "embed")
after = open(q("chantier_1.jpg")["path"], "rb").read()
from PIL import Image  # noqa: E402
im = Image.open(q("chantier_1.jpg")["path"])
im.load()
print("XMP intégré :", emb, len(before), "→", len(after), "octets, image lisible", im.size)
assert emb["embed"] == 1 and after.endswith(before[-5000:])
s2 = pipeline.scan_folders(lib)
print("rescan après XMP intégré :", s2)
assert s2["changed"] == 0
dji_res = xmp.write_many(lib, [dj["id"]], "embed")
print("XMP drone (étranger) →", dji_res)
assert dji_res["sidecar"] == 1
# règles + recherches enregistrées
rid = rules.add_rule(lib, "Gabions → album", FilterState(chantier_id=cid), "album", "Références bassin")
nr = rules.run_all(lib)
print("règles :", nr, "photos ajoutées ;", rules.describe(db.q1("SELECT * FROM rules WHERE id=?", (rid,))))
assert nr == len(ids)
rules.save_search(lib, "Bassins 2025", FilterState(text="bassin 2025"))
fs = FilterState.from_json(db.scalar("SELECT filter_json FROM saved_searches"))
assert fs.text == "bassin 2025"
# souvenirs
from datetime import datetime  # noqa: E402
otd = memories.on_this_day(lib, datetime(2026, 7, 14))
ev = memories.events(lib, min_photos=5)
print("ce jour-là :", [(y, len(i)) for y, i in otd], "| événements :", [(e["title"], e["count"]) for e in ev][:4])
assert otd and otd[0][0] == 2
# boîte de réception : nouvelle photo arrivée après le premier import
save_with_exif(scene(800), S / "Chantiers" / "Bedoin_bassin" / "nouvelle_iphone.jpg", datetime(2025, 6, 20, 10, 0),
               (44.1244, 5.1805), model="iPhone 15")
pipeline.run_all(lib)
gr = inbox.groups(lib)
print("à trier :", inbox.count(lib), [(g["label"], len(g["ids"]), g["chantier_id"], g["reason"]) for g in gr])
assert inbox.count(lib) == 1 and gr[0]["chantier_id"] == cid
inbox.validate(lib, gr[0]["ids"], gr[0]["chantier_id"])
assert inbox.count(lib) == 0
# recherche « vidéos », « drone »
for tx in ("vidéos", "photos de drone", "photos annotées", "bon de livraison"):
    r = SearchEngine(lib).run(FilterState(text=tx))
    print(f"« {tx} » →", len(r.ids), r.understood)
print("\nTOUS LES TESTS V2 SONT PASSÉS ✔ ", TMP)
