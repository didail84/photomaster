"""Tests des fonctions V3.1 (sans interface).

    python tests/test_v31.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="pm_v31_"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")

from make_samples import main as make_samples  # noqa: E402
from make_samples_v2 import add_v2  # noqa: E402
from make_samples_v3 import add_v3  # noqa: E402
from fake_clip import FakeClip  # noqa: E402
from fakes_v3 import FakeWhisper, FakeLLM, fake_weather  # noqa: E402
from PIL import Image  # noqa: E402
from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from photomaster.config import AppSettings  # noqa: E402
from photomaster.library import Library  # noqa: E402
from photomaster import (APP_VERSION, pipeline, voice, weather, ai_report, perf, gemini, updates,  # noqa: E402
                         diagnostic, reception, claude_pack, species, pointage, recup, excel_export, profiles,
                         journal, checklists)
from photomaster.search import FilterState, SearchEngine  # noqa: E402

ClipEngine.get().backend = FakeClip()
voice.Transcriber.get().backend = FakeWhisper()
ai_report.LocalLLM.get().backend = FakeLLM()
weather._fetcher = fake_weather
assert APP_VERSION == "3.2.0"

S = TMP / "samples"
make_samples(S)
add_v2(S)
add_v3(S)
lib = Library("T", TMP / "lib", "chantier")
lib.add_folder(str(S))
db = lib.db
cid = db.x("""INSERT INTO chantiers(name, client, city, lat, lon, radius_m, start_date, end_date, ouvrage, reference,
              created_at) VALUES('Phyto Bédoin','Commune de Bédoin','Bédoin',44.1243,5.1804,500,'2025-06-01',
              '2025-06-30','Phyto-épuration','2025-017',0)""").lastrowid
cid2 = db.x("""INSERT INTO chantiers(name, city, lat, lon, created_at) VALUES('Mare pédagogique Sault','Sault',
               44.09,5.41,0)""").lastrowid
res = pipeline.run_all(lib)
print("analyse :", {k: v for k, v in res.items() if k not in ("scan",)})
q = lambda fn: db.q1("SELECT * FROM photos WHERE filename=?", (fn,))  # noqa: E731
f = lambda fn: next(S.rglob(fn))  # noqa: E731
st = AppSettings()

# ------------------------------------------------------------------ A1 : mode IA léger
info = {"systeme": "macOS", "version": "12.7.6", "processeur": "x86_64", "coeurs": 4, "ram_go": 16}
print("MacBook 2011 :", perf.auto_light(info))
assert perf.auto_light(info)[0]
assert perf.auto_light({"systeme": "Windows", "version": "10", "processeur": "AMD64", "coeurs": 8, "ram_go": 16})[0] is False
assert perf.auto_light({"systeme": "Windows", "version": "10", "processeur": "AMD64", "coeurs": 4, "ram_go": 4})[0]
st.data["performance"] = "leger"
assert perf.whisper_model(st) == "base" and "1.5B" in perf.llm_choice(st)[0] and perf.analysis_workers(st) <= 2
st.data["performance"] = "normal"
assert perf.whisper_model(st) == "small" and "3B" in perf.llm_choice(st)[0]
print("machine :", perf.machine())

# ------------------------------------------------------------------ F13 : Gemini (simulé)
calls = []


def fake_post(url, body, key, timeout=90):
    calls.append((url, body, key))
    assert "N'invente AUCUN fait" in body["contents"][0]["parts"][0]["text"]
    return {"candidates": [{"content": {"parts": [{"text": "Compte rendu Gemini (simulé)."}]}}]}


gemini._post = fake_post
st.data.update({"redaction_engine": "gemini", "gemini_key": "", "gemini_model": "gemini-2.5-flash"})
try:
    ai_report.LocalLLM.get().rewrite("## Chantier\nessai", st)
    raise AssertionError("aurait dû refuser sans clé")
except gemini.GeminiError as e:
    print("sans clé :", e)
st.data["gemini_key"] = "CLE-TEST"
out = ai_report.LocalLLM.get().rewrite("## Chantier\nessai", st)
assert out == "Compte rendu Gemini (simulé)." and calls[-1][2] == "CLE-TEST" and "gemini-2.5-flash" in calls[-1][0]
assert "img" not in json.dumps(calls[-1][1]) and "inline_data" not in json.dumps(calls[-1][1])   # jamais de photo


def fake_post_429(url, body, key, timeout=90):
    raise urllib.error.HTTPError(url, 429, "quota", {}, None)


gemini._post = fake_post_429
try:
    gemini.complete("x", st)
except gemini.GeminiError as e:
    print("quota :", e)
    assert "Quota" in str(e)
st.data["redaction_engine"] = "local"

# ------------------------------------------------------------------ A3 : mises à jour
FAKE = {}
updates._opener = lambda src: FAKE[src]
FAKE["https://api.github.com/repos/didail84/photomaster/releases/latest"] = json.dumps(
    {"tag_name": "v3.3.0", "html_url": "https://github.com/didail84/photomaster/releases/tag/v3.3.0",
     "body": "Nouveautés", "assets": [{"name": "PhotoMaster-installation.zip", "browser_download_url": "u"}]}).encode()
st.data["update_last"] = 0
i = updates.check(st)
print("mise à jour GitHub :", i["version"], i["available"])
assert i["available"] and i["version"] == "3.3.0"
assert updates.check(st)["skipped"]                     # pas deux fois dans la journée
st.data["update_last"] = 0
st.data["update_skip"] = "3.3.0"
assert not updates.check(st)["available"]               # version ignorée
assert updates.newer("3.10.0", "3.9.9") and not updates.newer("3.1.0", "3.1.0") and updates.newer("v3.1.1", "3.1.0")
nas = TMP / "nas" / "relais.json"
nas.parent.mkdir()
nas.write_text(json.dumps({"nom": "PhotoMaster", "id": "photomaster", "depot": "didail84/photomaster",
                           "version": "3.1.0"}))
updates._opener = None
st.data["update_source"] = str(nas)
assert not updates.check(st, force=True)["available"]
nas.write_text(json.dumps({"logiciels": [{"id": "relais", "version": "9"}, {"id": "photomaster", "version": "3.3.0",
                                                                             "notes": "via NAS"}]}))
i = updates.check(st, force=True)
print("mise à jour NAS (catalogue Relais) :", i["version"], i["available"], i["notes"])
assert i["available"] and i["version"] == "3.3.0"
st.data["update_source"] = "didail84/photomaster"
relais = json.loads((ROOT / "relais.json").read_text(encoding="utf-8"))
assert relais["version"] == APP_VERSION and relais["id"] == "photomaster" and relais["depot"] == "didail84/photomaster"

# ------------------------------------------------------------------ A2 : diagnostic (sans Internet)


def offline(url, timeout):
    raise urllib.error.URLError("pas de réseau (test)")


diagnostic._opener = offline
updates._opener = lambda src: (_ for _ in ()).throw(urllib.error.URLError("hors ligne"))
r = diagnostic.run(st)
print(diagnostic.as_text(r))
names = {x["nom"]: x["etat"] for x in r}
assert names["Internet"] == "erreur" and names["Dossier des données"] == "ok"
assert names["Vidéo timelapse"] in ("ok", "info")
assert any("non testé" in x["detail"] for x in r)
updates._opener = None

# ------------------------------------------------------------------ B5 : réception Wi-Fi (vrai serveur local)
got = []
srv = reception.Server(reception.dest_for(lib), "T", port=0, on_file=got.append)
# port 0 : le système choisit un port libre
srv.port = 0
srv.start()
port = srv.httpd.server_address[1]
srv.port = port
base = f"http://127.0.0.1:{port}"
page = urllib.request.urlopen(f"{base}/?k={srv.key}").read().decode()
assert "Choisir des photos" in page and "T" in page
try:
    urllib.request.urlopen(f"{base}/?k=mauvais")
    raise AssertionError("code refusé attendu")
except urllib.error.HTTPError as e:
    assert e.code == 403
src_photo = f("chantier_0.jpg")
data = src_photo.read_bytes()


def send(name, body, key=None):
    req = urllib.request.Request(f"{base}/envoi?k={key or srv.key}", data=body, method="POST",
                                 headers={"X-Nom": urllib.parse.quote(name), "X-Date": "1717580000000",
                                          "Content-Type": "application/octet-stream"})
    return urllib.request.urlopen(req).read().decode()


import urllib.parse  # noqa: E402
print("envoi 1 :", send("IMG_4021.JPG", data))
print("envoi 2 (même fichier) :", send("IMG_4021.JPG", data))
try:
    send("virus.exe", b"MZ....")
except urllib.error.HTTPError as e:
    print("fichier refusé :", e.code)
    assert e.code == 415
try:
    send("../../echappe.jpg", data[:-10] + b"0123456789", key="x")
except urllib.error.HTTPError as e:
    assert e.code == 403
print("envoi 3 (nom dangereux) :", send("../../echappe.jpg", data[:-10] + b"0123456789"))
srv.stop()
recv = list(reception.dest_for(lib).rglob("*.*"))
print("reçus :", [p.relative_to(reception.dest_for(lib)).as_posix() for p in recv])
assert len(recv) == 2 and len(got) == 2 and all(p.is_relative_to(reception.dest_for(lib)) for p in recv)
assert not (TMP / "echappe.jpg").exists() and not (TMP / "lib" / "echappe.jpg").exists()
assert abs(os.path.getmtime([p for p in recv if p.name == "IMG_4021.JPG"][0]) - 1717580000) < 2
assert reception.qr_image(srv.url) is not None
assert reception.local_ip() is None or reception.local_ip().count(".") == 3

# ------------------------------------------------------------------ D7 : espèces
species.ensure_base(lib)
n0 = db.scalar("SELECT COUNT(*) FROM species")
csvf = TMP / "herbier.csv"
csvf.write_text("Nom latin;Nom français;Famille;Onglet;Invasive\n"
                "Iris pseudacorus;Iris jaune des marais;Iridacées;Plantes de berge;non\n"
                "Pistia stratiotes;Laitue d'eau;Aracées;Aquatiques;oui\n"
                ";ligne vide;;;\n", encoding="utf-8")
r = species.import_herbier(lib, csvf)
print("import Herbier CSV :", r)
assert r == {"ajoutees": 1, "mises_a_jour": 1, "ignorees": 1}
jf = TMP / "herbier.json"
jf.write_text(json.dumps({"plantes": [{"nom_latin": "Mentha aquatica", "nom_commun": "Menthe aquatique"},
                                      {"nom_latin": "Hydrocotyle ranunculoides", "nom_commun": "Hydrocotyle fausse-renoncule",
                                       "envahissante": True}]}), encoding="utf-8")
print("import Herbier JSON :", species.import_herbier(lib, jf))
assert db.scalar("SELECT COUNT(*) FROM species") == n0 + 2
iris = db.scalar("SELECT id FROM species WHERE latin='Iris pseudacorus'")
jussie = db.scalar("SELECT id FROM species WHERE latin='Ludwigia grandiflora'")
species.add(lib, [q("chantier_1.jpg")["id"], q("chantier_3.jpg")["id"]], iris)
species.add(lib, [q("chantier_3.jpg")["id"]], jussie)
assert [s["latin"] for s in species.of_photo(lib, q("chantier_3.jpg")["id"])] == ["Iris pseudacorus",
                                                                                  "Ludwigia grandiflora"]
se = SearchEngine(lib)
rr = se.run(FilterState(text="iris"))
print("recherche « iris » :", [db.photo(i)["filename"] for i in rr.ids], rr.understood)
assert {q("chantier_1.jpg")["id"], q("chantier_3.jpg")["id"]} <= set(rr.ids)
assert set(se.run(FilterState(species_id=jussie)).ids) == {q("chantier_3.jpg")["id"]}
assert {r["latin"] for r in species.used(lib)} == {"Iris pseudacorus", "Ludwigia grandiflora"}
assert species.chantiers_with(lib, iris)[0]["id"] == cid

# ------------------------------------------------------------------ D8 : pointage
gf = TMP / "pointage_google.csv"
gf.write_text("Horodateur,Date,Nom et prénom,Chantier,Nombre d'heures,Travaux réalisés\n"
              "05/06/2025 18:02:11,05/06/2025,Paul Martin,Phyto Bédoin,\"7,5\",Terrassement\n"
              "05/06/2025 18:05:40,05/06/2025,Marc Roux,phyto bedoin,7h30,Terrassement\n"
              "05/06/2025 18:07:00,05/06/2025,Léo Blanc,2025-017,4,Pose bâche\n"
              "06/06/2025 17:00:00,06/06/2025,Paul Martin,Mare pédagogique,08:00,Plantations\n"
              "06/06/2025 17:00:00,06/06/2025,Paul Martin,Chantier inconnu à Gordes,8,?\n"
              "06/06/2025 17:00:00,,Personne,Phyto Bédoin,8,date manquante\n", encoding="utf-8")
journal.save_entry(lib, cid2, "2025-06-06", effectif="Équipe complète (saisi à la main)")
r = pointage.import_file(lib, gf)
print("pointage :", r)
assert r["lignes"] == 4 and r["illisibles"] == 1 and r["chantiers_inconnus"] == {"Chantier inconnu à Gordes": 1}
assert pointage.import_file(lib, gf)["doublons"] == 4                  # ré-import sans doublon
e = journal.entry(lib, cid, "2025-06-05")
print("journal 05/06 :", e["effectif"])
assert e["effectif"] == "3 pers. : Paul, Marc, Léo · 19 h"
assert journal.entry(lib, cid2, "2025-06-06")["effectif"] == "Équipe complète (saisi à la main)"   # pas écrasé
assert pointage.totals(lib, cid) == {"heures": 19.0, "jours": 1, "personnes": 3}
from openpyxl import Workbook  # noqa: E402
wb = Workbook()
ws = wb.active
ws.append(["Jour", "Nom", "Prénom", "Affaire", "Heures"])
import datetime as _d  # noqa: E402
ws.append([_d.datetime(2025, 6, 9), "Martin", "Paul", "Bédoin phyto", 0.3125])     # 7 h 30 au format Excel
ws.append([_d.datetime(2025, 6, 9), "Roux", "Marc", "Bédoin phyto", 6])
wb.save(TMP / "pointage.xlsx")
r = pointage.import_file(lib, TMP / "pointage.xlsx")
print("pointage Excel :", r, journal.entry(lib, cid, "2025-06-09")["effectif"])
assert r["lignes"] == 2 and journal.entry(lib, cid, "2025-06-09")["effectif"] == "2 pers. : Paul, Marc · 13,5 h"
assert "2025-06-09" in journal.days(lib, cid)

# ------------------------------------------------------------------ D9 : photos récupérées (RecupMaster)
rec = TMP / "recup" / "recup_dir.1"
rec.mkdir(parents=True)
shutil.copy(f("chantier_0.jpg"), rec / "f0001234.jpg")                     # déjà dans la bibliothèque
Image.open(f("chantier_2.jpg")).save(rec / "f0001240.jpg", quality=60)      # même image recompressée
Image.new("RGB", (64, 64), "red").save(rec / "f0001300.png")                 # icône
from make_samples import save_with_exif, scene  # noqa: E402
from datetime import datetime  # noqa: E402
save_with_exif(scene(999), rec / "f0002000.jpg", datetime(2019, 8, 14, 10, 30, 5), None, model="iPhone 8")
save_with_exif(scene(998), rec / "f0002001.jpg", datetime(2019, 8, 14, 10, 31, 0), None, model="iPhone 8")
im = scene(997)
im.save(rec / "f0003000.jpg")                                                # sans date
shutil.copy(rec / "f0002000.jpg", rec / "f0002999.jpg")                      # doublon dans la récupération
dest = TMP / "Récupérées"
r = recup.import_folder(lib, TMP / "recup", dest)
print("récupération :", r)
assert r == {"trouves": 7, "copies": 3, "petites": 1, "deja": 3, "illisibles": 0, "sans_date": 1}
names = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*.jpg"))
print("   ", names)
assert "2019/2019-08/2019-08-14_103005_iPhone 8.jpg" in names and any(n.startswith("Sans date/") for n in names)
assert str(dest) in lib.folders()
assert recup.import_folder(lib, TMP / "recup", dest)["copies"] == 0       # 2e passage : rien de neuf
pipeline.run_all(lib)
p = q("2019-08-14_103005_iPhone 8.jpg")
print("récupérée :", p["recovered_from"], p["source"], p["taken_at"])
assert p["recovered_from"] == "f0002000.jpg" and p["source"] == "telephone" and p["taken_at"].startswith("2019-08-14")
assert len(se.run(FilterState(view="recovered")).ids) == 3

# ------------------------------------------------------------------ C6 : export page Claude
checklists.apply_template(lib, cid, "Phyto-épuration")
it = checklists.items(lib, cid)
checklists.assign(lib, it[0]["id"], [q("chantier_0.jpg")["id"]])
journal.save_entry(lib, cid, "2025-06-05", notes="Arrêt l'après-midi : forte pluie.", intemperie=1, heures_perdues=3)
db.x("UPDATE photos SET private=1 WHERE id=?", (q("chantier_5.jpg")["id"],))
pack = claude_pack.export(lib, [cid], TMP / "consultation.json", thumb_px=320, anonymize=True)
data = json.loads(pack.read_text(encoding="utf-8"))
c = data["chantiers"][0]
print("export Claude :", f"{pack.stat().st_size // 1024} Ko,", len(c["photos"]), "photos,", len(c["journal"]), "jours,",
      sum(i["fait"] for i in c["photos_obligatoires"]), "/", len(c["photos_obligatoires"]), "étapes")
assert data["format"] == "photomaster-consultation/1" and c["fiche"]["name"] == "Phyto Bédoin"
assert all(p["img"] and p["img"].startswith("data:image/jpeg;base64,") for p in c["photos"])
assert "chantier_5.jpg" not in {p["fichier"] for p in c["photos"]}          # photo privée exclue
assert not any(p["fichier"].startswith("IMG-") and "WA" in p["fichier"] for p in c["photos"])   # copies exclues
j5 = next(j for j in c["journal"] if j["jour"] == "2025-06-05")
assert j5["intemperie"] and "pluie" in j5["meteo"].lower() and len(j5["pointage"]) == 3
assert any(e["latin"] == "Ludwigia grandiflora" and e["invasive"] for p in c["photos"] for e in p["especes"])
assert c["notes_vocales"] and "bâche" in c["notes_vocales"][0]["texte"]
small = claude_pack.build(lib, [cid], max_photos=3)
assert len(small["chantiers"][0]["photos"]) == 3

# ------------------------------------------------------------------ F12 : Excel / CSV
from openpyxl import load_workbook  # noqa: E402
x1 = excel_export.export_chantier(lib, cid, TMP / "photos.xlsx")
wb = load_workbook(x1)
ws = wb["Photos"]
head = [c.value for c in ws[1]]
rows = list(ws.iter_rows(min_row=2, values_only=True))
print("Excel chantier :", wb.sheetnames, len(rows), "lignes ;", head[:6])
assert head[0] == "Fichier" and len(rows) == db.scalar(
    "SELECT COUNT(*) FROM photos WHERE chantier_id=? AND missing=0 AND is_rejected=0", (cid,))
r3 = next(r for r in rows if r[0] == "chantier_3.jpg")
assert "Jussie à grandes fleurs (invasive)" in r3[head.index("Espèces")]
x2 = excel_export.export_recap(lib, TMP / "recap.xlsx")
wb = load_workbook(x2)
rows = list(wb["Chantiers"].iter_rows(min_row=1, values_only=True))
print("Excel récap :", wb.sheetnames, rows[1][:8], rows[1][13:17])
b = next(r for r in rows if r[0] == "Phyto Bédoin")
h = rows[0]
assert b[h.index("Heures pointées")] == 32.5 and b[h.index("Personnes")] == 3 and b[h.index("Jours d'intempérie")] == 1
c1 = excel_export.export_recap(lib, TMP / "recap.csv")
txt = c1.read_text(encoding="utf-8-sig")
assert txt.splitlines()[0].startswith("Chantier;Client") and "32,5" in txt

# ------------------------------------------------------------------ E10 : profils
pa = profiles.make("Didier", "adulte", pin="1984")
pe = profiles.make("Petit", "enfant", simple=True)
profiles.save_all(st, [pa, pe])
assert profiles.check_pin(pa, "1984") and not profiles.check_pin(pa, "0000") and pa["pin"] != "1984"
assert profiles.adult_unlock(st, "1984") and not profiles.adult_unlock(st, "1234")
st.data["libraries"] = [{"name": "Famille", "kind": "famille", "path": "x"}, {"name": "Chantiers", "kind": "chantier",
                                                                               "path": "y"}]
assert profiles.allowed_libraries(st, pe) == ["Famille"] and len(profiles.allowed_libraries(st, pa)) == 2
assert not profiles.can_modify(pe) and pe["simple"]
qq, ans = profiles.challenge()
assert "×" in qq and ans > 30
n_all = len(se.run(FilterState()).ids)
n_kid = len(se.run(FilterState(hide_private=True)).ids)
print("profil enfant :", n_kid, "photos visibles sur", n_all)
assert n_kid == n_all - 1
assert se.run(FilterState(view="private")).ids == [q("chantier_5.jpg")["id"]]

lib.close()
print("TOUS LES TESTS V3.1 SONT PASSÉS ✔ ", TMP)
