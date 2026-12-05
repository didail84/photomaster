"""Banc d'essai du socle commun dans PhotoMaster (base commune, plantages).

    python tests/test_socle.py        (code de sortie 1 si un cas est faux ; PM_FAUX=1 fausse un cas exprès)
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="pm_socle_"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")
os.environ["DIDAIL_DOSSIER"] = str(TMP / "Didail")

from photomaster import APP_VERSION, socle  # noqa: E402
from photomaster.library import Library  # noqa: E402

ok = ko = 0


def cas(nom, cond):
    global ok, ko
    if cond:
        ok += 1
        print("  ✔ " + nom)
    else:
        ko += 1
        print("  ✘ " + nom)


# --- base commune telle que l'écrit Roseau Gestion (socle JavaScript)
(TMP / "Didail").mkdir(parents=True)
(TMP / "Didail" / "base-commune.json").write_text(json.dumps({
    "version": 1,
    "client": [{"id": "c1", "nom": "Mairie d'Apt", "ville": "Apt", "par": "Roseau Gestion"}],
    "chantier": [{"id": "h1", "nom": "Étang de la Raille", "client": "Mairie d'Apt", "adresse": "Route de Rustrel",
                  "ville": "Apt", "lat": 43.876, "lon": 5.398, "par": "Roseau Gestion"},
                 {"id": "h2", "nom": "Phyto Saignon", "client": "M. Durand", "ville": "Saignon", "source": "PhytoQuant"}],
    "personne": [], "lieu": [], "fournisseur": [{"id": "f1", "nom": "Point P"}], "materiel": []}, ensure_ascii=False), encoding="utf-8")

lib = Library("Test", TMP / "lib", "chantier")
lib.db.x("INSERT INTO chantiers(name, client, city, created_at) VALUES(?,?,?,?)", ("Bassin Lourmarin", "SCI Les Pins", "Lourmarin", 0))
lib.db.x("INSERT INTO chantiers(name, city, created_at) VALUES(?,?,?)", ("ETANG DE LA RAILLE", "Apt", 0))   # même chantier, écrit autrement

r = socle.synchroniser(lib)
noms = {x["name"] for x in lib.db.q("SELECT name FROM chantiers")}
cas("1 chantier importé (l'étang existe déjà sous une autre écriture)", r["importes"] == 1 and "Phyto Saignon" in noms)
cas("Pas de doublon de l'étang", sum(1 for n in noms if socle.norm(n) == "etang de la raille") == 1)
cas("1 chantier PhotoMaster partagé", r["partages"] == 1)
b = socle.lire_base()
ch = {x["nom"]: x for x in b["chantier"]}
cas("Le chantier partagé garde client et commune", ch.get("Bassin Lourmarin", {}).get("client") == "SCI Les Pins" and ch["Bassin Lourmarin"].get("ville") == "Lourmarin")
cas("Le client PhotoMaster rejoint la base", any(x["nom"] == "SCI Les Pins" for x in b["client"]))
cas("Rien d'écrasé chez Roseau (adresse, GPS, fournisseurs)", ch["Étang de la Raille"].get("adresse") == "Route de Rustrel" and ch["Étang de la Raille"]["lat"] == 43.876 and b["fournisseur"][0]["nom"] == "Point P")
row = lib.db.q("SELECT * FROM chantiers WHERE name=?", ("Phyto Saignon",))[0]
cas("Le chantier importé garde client et commune", row["client"] == "M. Durand" and row["city"] == "Saignon")
r2 = socle.synchroniser(lib)
cas("Deuxième synchronisation : rien de nouveau", r2 == {"importes": 0, "partages": 0})
cas("Le fichier reste du JSON lisible par le socle JavaScript", json.loads((TMP / "Didail" / "base-commune.json").read_text(encoding="utf-8"))["version"] == 1)

# --- plantages
try:
    1 / 0
except ZeroDivisionError as e:
    p = socle.noter_plantage(TMP / "home", e, APP_VERSION, "test")
try:
    1 / 0
except ZeroDivisionError as e:
    socle.noter_plantage(TMP / "home", e, APP_VERSION, "test")
liste = json.loads((TMP / "home" / "plantages.json").read_text(encoding="utf-8"))
cas("Plantage noté une seule fois avec compteur", len(liste) == 1 and liste[0]["fois"] == 2 and liste[0]["logiciel"] == "PhotoMaster")
lien = socle.lien_github(p)
cas("Lien de signalement vers didail84/photomaster", lien.startswith("https://github.com/didail84/photomaster/issues/new?") and "PhotoMaster" in lien)

# --- socle 3.0 : Carrefour
reg = socle.inscrire(APP_VERSION, suite="famille")
cas("Inscription dans le registre des logiciels", reg["logiciels"]["PhotoMaster"]["version"] == APP_VERSION and reg["logiciels"]["PhotoMaster"]["socle"] == "3.0.0")
socle.noter_activite("Photos triées", "Phyto Saignon")
act = json.loads((TMP / "Didail" / "activite.json").read_text(encoding="utf-8"))["activite"]
cas("Activité notée pour la fiche chantier commune", act[0]["logiciel"] == "PhotoMaster" and act[0]["chantier"] == "Phyto Saignon")
f = socle.deposer("Roseau Gestion", {"titre": "Photos", "texte": "12 photos"})
cas("Envoi déposé dans la boîte de Roseau Gestion", f.parent.name == "Roseau_Gestion" and json.loads(f.read_text(encoding="utf-8"))["de"] == "PhotoMaster")

if os.environ.get("PM_FAUX") == "1":
    cas("Cas faussé volontairement (PM_FAUX=1)", False)
print(f"\nBanc du socle PhotoMaster {APP_VERSION} : {ok} juste(s), {ko} faux")
(ROOT / "controle-socle.json").write_text(json.dumps({"ok": ko == 0, "justes": ok, "faux": ko, "version": APP_VERSION}), encoding="utf-8")
sys.exit(1 if ko else 0)
