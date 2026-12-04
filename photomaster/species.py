"""Espèces végétales sur les photos (lien avec L'Herbier de France).

Une liste de base des plantes courantes en phyto-épuration, bassins et berges est intégrée.
On peut la compléter en important l'export de L'Herbier de France (JSON ou CSV), ou à la main.
Les espèces invasives sont signalées en rouge, comme dans l'Herbier.
"""
from __future__ import annotations

import csv
import json
import unicodedata
from pathlib import Path

# (latin, nom français, famille, catégorie, invasive)
BASE = [
    ("Phragmites australis", "Roseau commun", "Poacées", "hélophyte", 0),
    ("Typha latifolia", "Massette à larges feuilles", "Typhacées", "hélophyte", 0),
    ("Typha angustifolia", "Massette à feuilles étroites", "Typhacées", "hélophyte", 0),
    ("Iris pseudacorus", "Iris des marais", "Iridacées", "hélophyte", 0),
    ("Carex riparia", "Laîche des rives", "Cypéracées", "hélophyte", 0),
    ("Carex acutiformis", "Laîche des marais", "Cypéracées", "hélophyte", 0),
    ("Carex pendula", "Laîche pendante", "Cypéracées", "hélophyte", 0),
    ("Juncus effusus", "Jonc épars", "Joncacées", "hélophyte", 0),
    ("Juncus inflexus", "Jonc glauque", "Joncacées", "hélophyte", 0),
    ("Schoenoplectus lacustris", "Scirpe des lacs", "Cypéracées", "hélophyte", 0),
    ("Eleocharis palustris", "Scirpe des marais", "Cypéracées", "hélophyte", 0),
    ("Sparganium erectum", "Rubanier dressé", "Typhacées", "hélophyte", 0),
    ("Butomus umbellatus", "Butome en ombelle", "Butomacées", "hélophyte", 0),
    ("Alisma plantago-aquatica", "Plantain d'eau", "Alismatacées", "hélophyte", 0),
    ("Sagittaria sagittifolia", "Sagittaire", "Alismatacées", "hélophyte", 0),
    ("Lythrum salicaria", "Salicaire commune", "Lythracées", "hélophyte", 0),
    ("Mentha aquatica", "Menthe aquatique", "Lamiacées", "hélophyte", 0),
    ("Lycopus europaeus", "Lycope d'Europe", "Lamiacées", "hélophyte", 0),
    ("Caltha palustris", "Populage des marais", "Renonculacées", "hélophyte", 0),
    ("Glyceria maxima", "Glycérie aquatique", "Poacées", "hélophyte", 0),
    ("Phalaris arundinacea", "Baldingère", "Poacées", "hélophyte", 0),
    ("Acorus calamus", "Acore odorant", "Acoracées", "hélophyte", 0),
    ("Pontederia cordata", "Pontédérie", "Pontédériacées", "hélophyte", 0),
    ("Veronica beccabunga", "Véronique des ruisseaux", "Plantaginacées", "hélophyte", 0),
    ("Myosotis scorpioides", "Myosotis des marais", "Boraginacées", "hélophyte", 0),
    ("Filipendula ulmaria", "Reine-des-prés", "Rosacées", "herbacée", 0),
    ("Eupatorium cannabinum", "Eupatoire chanvrine", "Astéracées", "herbacée", 0),
    ("Nymphaea alba", "Nénuphar blanc", "Nymphéacées", "aquatique", 0),
    ("Nuphar lutea", "Nénuphar jaune", "Nymphéacées", "aquatique", 0),
    ("Potamogeton natans", "Potamot nageant", "Potamogétonacées", "aquatique", 0),
    ("Ceratophyllum demersum", "Cornifle nageant", "Cératophyllacées", "aquatique", 0),
    ("Myriophyllum spicatum", "Myriophylle en épi", "Haloragacées", "aquatique", 0),
    ("Callitriche stagnalis", "Callitriche des eaux stagnantes", "Plantaginacées", "aquatique", 0),
    ("Salix alba", "Saule blanc", "Salicacées", "arbre", 0),
    ("Salix purpurea", "Saule pourpre", "Salicacées", "arbuste", 0),
    ("Salix viminalis", "Saule des vanniers", "Salicacées", "arbuste", 0),
    ("Salix cinerea", "Saule cendré", "Salicacées", "arbuste", 0),
    ("Alnus glutinosa", "Aulne glutineux", "Bétulacées", "arbre", 0),
    ("Fraxinus angustifolia", "Frêne à feuilles étroites", "Oléacées", "arbre", 0),
    ("Populus nigra", "Peuplier noir", "Salicacées", "arbre", 0),
    ("Cornus sanguinea", "Cornouiller sanguin", "Cornacées", "arbuste", 0),
    ("Sambucus nigra", "Sureau noir", "Adoxacées", "arbuste", 0),
    ("Viburnum opulus", "Viorne obier", "Adoxacées", "arbuste", 0),
    # invasives fréquentes en milieu humide et sur les chantiers
    ("Ludwigia grandiflora", "Jussie à grandes fleurs", "Onagracées", "aquatique", 1),
    ("Ludwigia peploides", "Jussie rampante", "Onagracées", "aquatique", 1),
    ("Myriophyllum aquaticum", "Myriophylle du Brésil", "Haloragacées", "aquatique", 1),
    ("Elodea nuttallii", "Élodée de Nuttall", "Hydrocharitacées", "aquatique", 1),
    ("Lagarosiphon major", "Lagarosiphon", "Hydrocharitacées", "aquatique", 1),
    ("Azolla filiculoides", "Azolla fausse-fougère", "Salviniacées", "aquatique", 1),
    ("Reynoutria japonica", "Renouée du Japon", "Polygonacées", "herbacée", 1),
    ("Impatiens glandulifera", "Balsamine de l'Himalaya", "Balsaminacées", "herbacée", 1),
    ("Cortaderia selloana", "Herbe de la pampa", "Poacées", "herbacée", 1),
    ("Ambrosia artemisiifolia", "Ambroisie à feuilles d'armoise", "Astéracées", "herbacée", 1),
    ("Buddleja davidii", "Arbre aux papillons", "Scrophulariacées", "arbuste", 1),
    ("Ailanthus altissima", "Ailante glanduleux", "Simaroubacées", "arbre", 1),
    ("Robinia pseudoacacia", "Robinier faux-acacia", "Fabacées", "arbre", 1),
    ("Arundo donax", "Canne de Provence", "Poacées", "hélophyte", 1),
]

LATIN_KEYS = ("latin", "nom_latin", "nom latin", "nom scientifique", "nom_scientifique", "scientifique", "espece",
              "espèce", "taxon")
NOM_KEYS = ("nom", "nom_francais", "nom français", "nom commun", "nom_commun", "nom_vernaculaire", "francais",
            "français")
FAM_KEYS = ("famille", "family")
CAT_KEYS = ("categorie", "catégorie", "type", "onglet", "groupe", "port")
INV_KEYS = ("invasive", "invasif", "envahissante", "eee", "exotique_envahissante")


def _n(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().strip()
    return " ".join(s.replace("_", " ").split())


def _pick(row: dict, keys) -> str:
    low = {_n(k): v for k, v in row.items()}
    for k in keys:
        v = low.get(_n(k))
        if v not in (None, ""):
            return str(v).strip()
    return ""


def _truthy(v) -> int:
    return 1 if _n(v) in ("1", "oui", "o", "vrai", "true", "yes", "x", "invasive", "envahissante") else 0


def ensure_base(lib) -> int:
    db = lib.db
    n = 0
    for latin, nom, fam, cat, inv in BASE:
        if not db.scalar("SELECT id FROM species WHERE latin=?", (latin,)):
            db.x("INSERT INTO species(latin, nom, famille, categorie, invasive, source) VALUES(?,?,?,?,?,'base')",
                 (latin, nom, fam, cat, inv))
            n += 1
    return n


def upsert(lib, latin: str, nom: str = "", famille: str = "", categorie: str = "", invasive: int = 0,
           source: str = "manuel") -> int:
    db = lib.db
    latin = " ".join(latin.split())
    sid = db.scalar("SELECT id FROM species WHERE latin=? COLLATE NOCASE", (latin,))
    if sid:
        db.x("""UPDATE species SET nom=COALESCE(NULLIF(?,''), nom), famille=COALESCE(NULLIF(?,''), famille),
                categorie=COALESCE(NULLIF(?,''), categorie), invasive=MAX(invasive, ?) WHERE id=?""",
             (nom, famille, categorie, int(invasive), sid))
        return sid
    db.x("INSERT INTO species(latin, nom, famille, categorie, invasive, source) VALUES(?,?,?,?,?,?)",
         (latin, nom, famille, categorie, int(invasive), source))
    return db.scalar("SELECT id FROM species WHERE latin=?", (latin,))


def import_herbier(lib, path) -> dict:
    """Importe la liste exportée de L'Herbier de France (JSON ou CSV ; colonnes en français acceptées)."""
    path = Path(path)
    rows: list[dict] = []
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for k in ("plantes", "especes", "espèces", "vegetaux", "végétaux", "items", "data"):
                if isinstance(data.get(k), list):
                    data = data[k]
                    break
            else:
                data = next((v for v in data.values() if isinstance(v, list)), [])
        rows = [r for r in data if isinstance(r, dict)]
    else:
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig", errors="replace")
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=";,\t") if text.strip() else csv.excel
        rows = list(csv.DictReader(text.splitlines(), dialect=dialect))
    added = updated = skipped = 0
    for r in rows:
        latin = _pick(r, LATIN_KEYS)
        if not latin:
            skipped += 1
            continue
        existed = lib.db.scalar("SELECT id FROM species WHERE latin=? COLLATE NOCASE", (latin,))
        upsert(lib, latin, _pick(r, NOM_KEYS), _pick(r, FAM_KEYS), _pick(r, CAT_KEYS),
               _truthy(_pick(r, INV_KEYS)), source="herbier")
        if existed:
            updated += 1
        else:
            added += 1
    return {"ajoutees": added, "mises_a_jour": updated, "ignorees": skipped}


def all_species(lib, query: str = "") -> list[dict]:
    rows = [dict(r) for r in lib.db.q("""SELECT s.*, (SELECT COUNT(*) FROM photo_species ps WHERE ps.species_id=s.id)
                                         AS n FROM species s ORDER BY s.nom COLLATE NOCASE""")]
    if query:
        q = _n(query)
        rows = [r for r in rows if q in _n(r["nom"]) or q in _n(r["latin"]) or q in _n(r["famille"])]
    return rows


def used(lib) -> list[dict]:
    return [r for r in all_species(lib) if r["n"]]


def label(r) -> str:
    return f"{r['nom'] or r['latin']} ({r['latin']})" if r.get("nom") else r["latin"]


def add(lib, photo_ids, species_id: int) -> int:
    n = 0
    for pid in photo_ids:
        lib.db.x("INSERT OR IGNORE INTO photo_species(photo_id, species_id) VALUES(?,?)", (pid, species_id))
        n += 1
    return n


def remove(lib, photo_ids, species_id: int):
    for pid in photo_ids:
        lib.db.x("DELETE FROM photo_species WHERE photo_id=? AND species_id=?", (pid, species_id))


def of_photo(lib, pid: int) -> list[dict]:
    return [dict(r) for r in lib.db.q("""SELECT s.* FROM photo_species ps JOIN species s ON s.id=ps.species_id
                                         WHERE ps.photo_id=? ORDER BY s.nom""", (pid,))]


def chantiers_with(lib, species_id: int) -> list[dict]:
    return [dict(r) for r in lib.db.q("""SELECT c.id, c.name, COUNT(*) AS n FROM photo_species ps
                                         JOIN photos p ON p.id=ps.photo_id JOIN chantiers c ON c.id=p.chantier_id
                                         WHERE ps.species_id=? GROUP BY c.id ORDER BY c.name""", (species_id,))]
