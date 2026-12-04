"""Arborescence des catégories et étiquettes automatiques.

Chaque étiquette possède :
  - name     : nom affiché (unique)
  - prompts  : descriptions en français utilisées par l'IA (CLIP multilingue)
  - keywords : mots qui la déclenchent dans une recherche en phrase

La taxonomie est copiée dans chaque bibliothèque (taxonomy.json) et reste
modifiable depuis les réglages.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path


def L(name, prompts, keywords=None):
    return {"name": name, "prompts": prompts, "keywords": keywords or []}


DEFAULT_TAXONOMY = [
    {
        "category": "Aménagements bois",
        "icon": "🪵",
        "work": True,
        "keywords": ["bois", "amenagement bois"],
        "labels": [
            L("Terrasse bois", ["une terrasse en bois", "un deck en lames de bois"], ["terrasse", "deck"]),
            L("Cheminement bois", ["un cheminement en bois", "un platelage de chemin en bois"], ["cheminement", "platelage"]),
            L("Passerelle bois", ["une passerelle en bois", "une passerelle en bois au-dessus de l'eau"], ["passerelle"]),
            L("Ponton", ["un ponton en bois sur l'eau", "un ponton sur un lac"], ["ponton"]),
            L("Pergola", ["une pergola en bois", "une tonnelle en bois"], ["pergola", "tonnelle"]),
            L("Escalier bois", ["un escalier en bois extérieur", "des marches en bois"], ["escalier", "marche"]),
            L("Mobilier bois", ["un banc en bois", "une table de pique-nique en bois", "du mobilier extérieur en bois"], ["mobilier", "banc", "table"]),
        ],
    },
    {
        "category": "Ressource en eau",
        "icon": "💧",
        "work": True,
        "keywords": ["ressource en eau"],
        "labels": [
            L("Mare", ["une mare naturelle", "un petit étang"], ["mare", "etang"]),
            L("Bassin", ["un bassin d'eau", "un bassin avec une bâche"], ["bassin"]),
            L("Zone humide", ["une zone humide avec des roseaux", "un marais"], ["zone humide", "marais", "roseau"]),
            L("Phyto-épuration", ["une station de phyto-épuration avec des roseaux", "un filtre planté de roseaux"], ["phyto", "phytoepuration", "phyto epuration", "filtre plante"]),
            L("Gestion des eaux", ["un fossé de drainage", "une noue d'infiltration", "un regard d'eaux pluviales"], ["drainage", "noue", "fosse", "pluviale"]),
            L("Aménagement hydraulique", ["un ouvrage hydraulique en béton", "un seuil sur une rivière"], ["hydraulique", "seuil"]),
            L("Canalisations", ["des tuyaux en PVC", "des canalisations posées dans une tranchée"], ["tuyau", "canalisation", "pvc", "tube"]),
        ],
    },
    {
        "category": "Gabions",
        "icon": "🧱",
        "work": True,
        "keywords": ["gabion", "gabions"],
        "labels": [
            L("Mur de soutènement", ["un mur de soutènement en gabions", "un mur en cages de pierres"], ["soutenement"]),
            L("Maintien de talus", ["un talus maintenu par des gabions", "un talus renforcé"], ["talus"]),
            L("Clôture gabion", ["une clôture en gabions", "une palissade en gabions"], ["cloture"]),
            L("Mur antibruit", ["un mur antibruit en gabions le long d'une route"], ["antibruit"]),
            L("Gradins", ["des gradins en gabions", "des gradins extérieurs"], ["gradin"]),
            L("Assises bois", ["des gabions avec une assise en bois", "un banc sur gabions"], ["assise"]),
        ],
    },
    {
        "category": "Autres travaux",
        "icon": "🏗️",
        "work": True,
        "keywords": ["travaux"],
        "labels": [
            L("Plantation", ["une plantation d'arbustes", "des jeunes plants plantés"], ["plantation", "plant"]),
            L("Génie écologique", ["des fascines de génie végétal sur une berge", "une berge renaturée"], ["genie ecologique", "genie vegetal", "fascine", "berge"]),
            L("Sentier", ["un sentier de randonnée", "un chemin en terre"], ["sentier", "chemin"]),
            L("Érosion", ["une érosion de terrain", "un ravinement du sol"], ["erosion", "ravinement"]),
            L("Travaux forestiers", ["des arbres abattus", "des travaux forestiers avec des grumes"], ["forestier", "abattage", "grume"]),
            L("Terrassement", ["une tranchée creusée dans la terre", "un terrassement de chantier"], ["terrassement", "tranchee", "fouille"]),
            L("Engins de chantier", ["une pelleteuse", "une mini-pelle", "un engin de chantier"], ["pelleteuse", "pelle", "engin", "tractopelle"]),
            L("Chantier en cours", ["un chantier de travaux publics", "un chantier en cours"], ["chantier en cours"]),
        ],
    },
    {
        "category": "Nature et paysages",
        "icon": "🌳",
        "work": False,
        "keywords": ["nature", "paysage"],
        "labels": [
            L("Montagne", ["un paysage de montagne", "des sommets montagneux"], ["montagne", "sommet"]),
            L("Forêt", ["une forêt", "des arbres dans les bois"], ["foret"]),
            L("Plage", ["une plage de sable", "la mer et la plage"], ["plage", "mer", "ocean"]),
            L("Lac et rivière", ["un lac", "une rivière"], ["lac", "riviere", "torrent"]),
            L("Neige", ["un paysage enneigé", "de la neige"], ["neige", "ski"]),
            L("Campagne", ["un champ à la campagne", "une prairie"], ["campagne", "champ", "prairie"]),
            L("Coucher de soleil", ["un coucher de soleil", "un lever de soleil"], ["coucher", "soleil", "lever"]),
            L("Fleurs", ["des fleurs", "un jardin fleuri"], ["fleur"]),
        ],
    },
    {
        "category": "Vie et famille",
        "icon": "👨‍👩‍👧",
        "work": False,
        "keywords": ["famille"],
        "labels": [
            L("Enfants", ["des enfants qui jouent", "un enfant"], ["enfant", "gamin", "petit"]),
            L("Groupe", ["un groupe de personnes", "une photo de groupe"], ["groupe"]),
            L("Portrait", ["un portrait d'une personne", "un selfie"], ["portrait", "selfie"]),
            L("Fête", ["une fête d'anniversaire", "un gâteau d'anniversaire avec des bougies", "une fête de famille"], ["fete", "anniversaire", "noel", "mariage"]),
            L("Repas", ["un plat de nourriture", "un repas à table"], ["repas", "nourriture", "plat", "cuisine"]),
            L("Animaux", ["un chien", "un chat", "un animal"], ["animal", "chien", "chat", "cheval"]),
            L("Trail et course", ["une personne qui court sur un sentier de montagne", "une course à pied avec un dossard"], ["trail", "course", "running", "dossard"]),
            L("Vélo", ["une personne à vélo", "un vélo"], ["velo", "vtt", "cyclisme"]),
        ],
    },
    {
        "category": "Lieux et objets",
        "icon": "🏠",
        "work": False,
        "keywords": [],
        "labels": [
            L("Maison", ["une maison", "la façade d'une maison"], ["maison", "facade"]),
            L("Ville", ["une rue en ville", "des bâtiments en ville"], ["ville", "rue"]),
            L("Intérieur", ["l'intérieur d'une pièce", "un salon"], ["interieur", "salon"]),
            L("Véhicule", ["une voiture", "un camion"], ["voiture", "camion", "vehicule"]),
            L("Document", ["un document papier avec du texte", "un plan papier", "une facture"], ["document", "papier", "facture", "plan"]),
            L("Capture d'écran", ["une capture d'écran de téléphone"], ["capture", "ecran"]),
        ],
    },
]

ENVIRONMENT_PROMPTS = {
    "Extérieur": ["une photo prise en extérieur"],
    "Intérieur": ["une photo prise à l'intérieur d'un bâtiment"],
}


class Taxonomy:
    def __init__(self, library_dir: Path):
        self.path = Path(library_dir) / "taxonomy.json"
        self.data = self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list) and data:
                return data
        except (OSError, ValueError):
            pass
        data = copy.deepcopy(DEFAULT_TAXONOMY)
        self.data = data
        self.save()
        return data

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def reset(self):
        self.data = copy.deepcopy(DEFAULT_TAXONOMY)
        self.save()

    # --- accès -------------------------------------------------------------
    def categories(self) -> list[dict]:
        return self.data

    def labels(self) -> list[tuple[str, dict]]:
        """[(catégorie, étiquette)]"""
        out = []
        for cat in self.data:
            for lab in cat["labels"]:
                out.append((cat["category"], lab))
        return out

    def label_names(self) -> list[str]:
        return [lab["name"] for _, lab in self.labels()]

    def category_of(self, label_name: str) -> str | None:
        for cat, lab in self.labels():
            if lab["name"] == label_name:
                return cat
        return None

    def work_categories(self) -> list[str]:
        return [c["category"] for c in self.data if c.get("work")]

    def signature(self) -> str:
        """Empreinte des prompts : change quand l'utilisateur modifie la taxonomie."""
        payload = json.dumps([(c, l["name"], l["prompts"]) for c, l in self.labels()], ensure_ascii=False)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]

    # --- édition -----------------------------------------------------------
    def add_category(self, name: str, work: bool = False, icon: str = "🏷️"):
        if any(c["category"] == name for c in self.data):
            raise ValueError("Cette catégorie existe déjà.")
        self.data.append({"category": name, "icon": icon, "work": work, "keywords": [], "labels": []})
        self.save()

    def remove_category(self, name: str):
        self.data = [c for c in self.data if c["category"] != name]
        self.save()

    def add_label(self, category: str, name: str, prompts: list[str], keywords: list[str]):
        if name in self.label_names():
            raise ValueError("Cette étiquette existe déjà.")
        for c in self.data:
            if c["category"] == category:
                c["labels"].append(L(name, prompts or [name], keywords))
                self.save()
                return
        raise KeyError(category)

    def update_label(self, old_name: str, name: str, prompts: list[str], keywords: list[str]):
        for c in self.data:
            for lab in c["labels"]:
                if lab["name"] == old_name:
                    lab.update({"name": name, "prompts": prompts or [name], "keywords": keywords})
                    self.save()
                    return
        raise KeyError(old_name)

    def remove_label(self, name: str):
        for c in self.data:
            c["labels"] = [l for l in c["labels"] if l["name"] != name]
        self.save()
