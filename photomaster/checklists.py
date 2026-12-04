"""Photos obligatoires par type d'ouvrage (comme les « checklists » des applis de chantier).

Chaque chantier reçoit une liste d'étapes à photographier. Une étape est cochée quand une photo
du chantier lui est associée — à la main, ou automatiquement si la photo porte l'étiquette indiquée
ou si sa note contient les mots-clés de l'étape. Le taux de complétude est affiché et repris dans
les rapports ; une alerte prévient avant la réception s'il manque des photos.
"""
from __future__ import annotations

import json
from pathlib import Path

from .textutil import norm

# (titre, phase, étiquette auto ou None, conseil)
DEFAULT_TEMPLATES = {
    "Phyto-épuration": [
        ("Terrain avant travaux (vue d'ensemble)", "Avant", None, "Vue large depuis l'accès, repère fixe si possible"),
        ("Implantation / piquetage", "Avant", None, ""),
        ("Fouille du filtre — fond de forme", "Pendant", "Terrassement", "Fond dressé, avec mètre ou mire visible"),
        ("Profondeur de fouille (mesure)", "Pendant", None, "Mètre ou mire dans le cadre"),
        ("Géotextile de protection posé", "Pendant", None, ""),
        ("Géomembrane posée et soudures", "Pendant", None, "Vue d'ensemble + détail des soudures"),
        ("Réseau de drainage en fond de filtre", "Pendant", "Canalisations", "Drains, pentes, cheminées d'aération"),
        ("Granulats — couches de filtration", "Pendant", None, "Une photo par couche (graviers, sables)"),
        ("Réseau d'alimentation / répartition", "Pendant", "Canalisations", ""),
        ("Regards, chasse, poste", "Pendant", None, "Ouverts, avec niveaux"),
        ("Plantation des roseaux", "Après", "Phyto-épuration", ""),
        ("Ouvrage terminé — vue d'ensemble", "Après", "Phyto-épuration", "Même point de vue que la photo « avant »"),
        ("Rejet / exutoire", "Après", "Gestion des eaux", ""),
    ],
    "Bassin / mare": [
        ("Terrain avant travaux", "Avant", None, ""),
        ("Terrassement du bassin", "Pendant", "Terrassement", ""),
        ("Fond de forme et talus", "Pendant", None, "Avec mètre"),
        ("Géotextile + géomembrane", "Pendant", "Bassin", "Ancrages en tête visibles"),
        ("Ouvrages d'entrée / sortie / surverse", "Pendant", "Aménagement hydraulique", ""),
        ("Mise en eau", "Après", "Bassin", ""),
        ("Végétalisation des berges", "Après", "Plantation", ""),
        ("Ouvrage terminé — vue d'ensemble", "Après", "Bassin", ""),
    ],
    "Aménagement bois (terrasse, ponton, passerelle)": [
        ("Terrain avant travaux", "Avant", None, ""),
        ("Implantation", "Avant", None, ""),
        ("Fondations / plots / pieux", "Pendant", None, "Avec niveau ou mètre"),
        ("Ossature (lambourdes, poutres)", "Pendant", None, "Entraxes visibles"),
        ("Fixations et quincaillerie", "Pendant", None, "Détail des vis / boulons"),
        ("Platelage posé", "Pendant", "Terrasse bois", ""),
        ("Garde-corps / finitions", "Après", None, ""),
        ("Ouvrage terminé", "Après", None, ""),
    ],
    "Gabions": [
        ("Terrain avant travaux", "Avant", None, ""),
        ("Fond de forme / semelle", "Pendant", "Terrassement", ""),
        ("Cages posées et ligaturées", "Pendant", "Mur de soutènement", ""),
        ("Remplissage et tirants", "Pendant", None, ""),
        ("Drainage arrière", "Pendant", "Gestion des eaux", ""),
        ("Ouvrage terminé", "Après", None, ""),
    ],
    "Générique": [
        ("Avant travaux", "Avant", None, ""),
        ("Pendant les travaux", "Pendant", None, ""),
        ("Ouvrage terminé", "Après", None, ""),
    ],
}


def templates_path(lib) -> Path:
    return Path(lib.dir) / "checklists.json"


def templates(lib) -> dict:
    p = templates_path(lib)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            pass
    data = {k: [list(x) for x in v] for k, v in DEFAULT_TEMPLATES.items()}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def save_templates(lib, data: dict):
    templates_path(lib).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def guess_template(lib, cid) -> str:
    c = lib.db.q1("SELECT ouvrage, name, description FROM chantiers WHERE id=?", (cid,))
    txt = norm(" ".join(x or "" for x in (c["ouvrage"], c["name"], c["description"]))) if c else ""
    for key, words in (("Phyto-épuration", ("phyto", "filtre plante", "assainissement", "roseau")),
                       ("Bassin / mare", ("bassin", "mare", "etang", "retention")),
                       ("Gabions", ("gabion",)),
                       ("Aménagement bois (terrasse, ponton, passerelle)",
                        ("terrasse", "ponton", "passerelle", "platelage", "pergola", "bois"))):
        if any(w in txt for w in words) and key in templates(lib):
            return key
    return "Générique"


def apply_template(lib, cid, name: str, replace: bool = False) -> int:
    db = lib.db
    items = templates(lib).get(name) or []
    if replace:
        db.x("DELETE FROM checklist_items WHERE chantier_id=?", (cid,))
    start = db.scalar("SELECT MAX(position) FROM checklist_items WHERE chantier_id=?", (cid,), 0) or 0
    for k, it in enumerate(items, start=1):
        title, phase, tag, hint = (list(it) + [None, None, None, ""])[:4]
        db.x("INSERT INTO checklist_items(chantier_id, position, title, phase, tag, hint) VALUES(?,?,?,?,?,?)",
             (cid, start + k, title, phase, tag, hint), commit=False)
    db.x("UPDATE chantiers SET checklist_template=? WHERE id=?", (name, cid), commit=False)
    db.commit()
    auto_match(lib, cid)
    return len(items)


def items(lib, cid):
    return lib.db.q("SELECT * FROM checklist_items WHERE chantier_id=? ORDER BY position, id", (cid,))


def item_photos(lib, item_id) -> list[int]:
    return [r[0] for r in lib.db.q("""SELECT cp.photo_id FROM checklist_photos cp JOIN photos p ON p.id=cp.photo_id
                                      WHERE cp.item_id=? AND p.missing=0 AND p.is_rejected=0 ORDER BY p.taken_ts""",
                                   (item_id,))]


def assign(lib, item_id, photo_ids):
    lib.db.xm("INSERT OR IGNORE INTO checklist_photos(item_id, photo_id) VALUES(?,?)", [(item_id, p) for p in photo_ids])


def unassign(lib, item_id, photo_ids):
    lib.db.xm("DELETE FROM checklist_photos WHERE item_id=? AND photo_id=?", [(item_id, p) for p in photo_ids])


def auto_match(lib, cid) -> int:
    """Associe automatiquement les photos portant l'étiquette (et la phase) de l'étape, ou dont la note
    reprend le titre de l'étape. Ne retire jamais une association faite à la main."""
    db = lib.db
    n = 0
    for it in items(lib, cid):
        if item_photos(lib, it["id"]):
            continue
        cand = []
        if it["tag"]:
            cand = [r[0] for r in db.q("""SELECT p.id FROM photos p JOIN photo_tags pt ON pt.photo_id=p.id
                                          JOIN tags t ON t.id=pt.tag_id WHERE p.chantier_id=? AND t.name=?
                                          AND pt.source<>'removed' AND p.missing=0 AND p.is_rejected=0
                                          AND (? IS NULL OR p.phase IS NULL OR p.phase=?)
                                          ORDER BY COALESCE(p.quality_score,0) DESC LIMIT 1""",
                                       (cid, it["tag"], it["phase"], it["phase"]))]
        if not cand:
            words = [w for w in norm(it["title"]).split() if len(w) > 4][:3]
            if words:
                for r in db.q("""SELECT id, note, ocr_text FROM photos WHERE chantier_id=? AND missing=0
                                 AND is_rejected=0 AND (note IS NOT NULL)""", (cid,)):
                    if all(w in norm(r["note"] or "") for w in words):
                        cand = [r["id"]]
                        break
        if cand:
            assign(lib, it["id"], cand)
            n += 1
    return n


def completion(lib, cid) -> tuple[int, int]:
    """(étapes photographiées, étapes obligatoires)."""
    its = [i for i in items(lib, cid) if i["required"]]
    done = sum(1 for i in its if item_photos(lib, i["id"]))
    return done, len(its)


def missing(lib, cid) -> list[str]:
    return [i["title"] for i in items(lib, cid) if i["required"] and not item_photos(lib, i["id"])]
