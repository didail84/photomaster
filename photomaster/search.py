"""Recherche : filtres combinables + compréhension d'une phrase en français.

Exemples compris :
  « terrasses en bois réalisées en 2025 »
  « chantier avec des gabions »
  « photos prises au Mont Ventoux »
  « Noémie et les enfants été 2024 »
  « passerelle en bois au-dessus de l'eau »  (recherche par le sens, IA)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime

import numpy as np

from .library import Library
from .textutil import STOPWORDS, norm, singular

MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
          "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}
SEASONS = {"ete": [6, 7, 8], "hiver": [12, 1, 2], "printemps": [3, 4, 5], "automne": [9, 10, 11]}
MOIS_AFF = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
            "octobre", "novembre", "décembre"]
COMMAND_WORDS = {"trouve", "trouver", "montre", "montrer", "affiche", "afficher", "cherche", "chercher",
                 "moi", "photo", "photos", "image", "images", "toutes", "tous", "les", "des", "donne",
                 "prises", "prise", "realisees", "realisee", "realises", "faites", "ou", "il", "y", "a"}


@dataclass
class FilterState:
    text: str = ""
    similar_to: int | None = None
    similar_vec: object = None           # vecteur d'une image extérieure
    similar_label: str = ""
    person_ids: list = field(default_factory=list)
    tag_ids: list = field(default_factory=list)
    categories: list = field(default_factory=list)
    date_from: float | None = None
    date_to: float | None = None
    year: int | None = None
    month: int | None = None
    months: list = field(default_factory=list)
    day: str | None = None               # AAAA-MM-JJ
    place: tuple | None = None           # (champ, valeur)
    chantier_id: int | None = None
    album_id: int | None = None
    camera: str | None = None
    favorite: bool = False
    rating_min: int = 0
    color: str | None = None
    quality: str | None = None           # blur | dark | bright
    view: str = "all"                    # all | rejected | missing | recent | nodate | nogps | nochantier
    bbox: tuple | None = None            # (lat_min, lon_min, lat_max, lon_max)
    work_only: bool = False
    phase: str | None = None
    media: str | None = None             # photo | video | drone
    repere: str | None = None            # point de vue repère
    annotated: bool = False
    has_reserve: bool = False
    source: str | None = None            # provenance (whatsapp, appareil, capture…)
    copies: bool = False                 # photos reçues dont l'original existe
    species_id: int | None = None        # espèce végétale (L'Herbier de France)
    hide_private: bool = False           # profil enfant : photos privées masquées

    def copy(self) -> "FilterState":
        return replace(self, person_ids=list(self.person_ids), tag_ids=list(self.tag_ids),
                       categories=list(self.categories), months=list(self.months))

    def is_empty(self) -> bool:
        return self == FilterState()

    # --- enregistrement (recherches enregistrées, règles) ------------------------
    def to_json(self) -> str:
        import json
        d = {k: v for k, v in self.__dict__.items()
             if k not in ("similar_vec", "free_words") and v not in (None, [], False, "", 0) and not
             (k == "view" and v == "all")}
        return json.dumps(d, ensure_ascii=False)

    @classmethod
    def from_json(cls, txt: str) -> "FilterState":
        import json
        f = cls()
        for k, v in (json.loads(txt or "{}") or {}).items():
            if hasattr(f, k) and k != "similar_vec":
                if k in ("place", "bbox") and isinstance(v, list):
                    v = tuple(v)
                setattr(f, k, v)
        return f


@dataclass
class SearchResult:
    ids: list
    scores: dict
    understood: list
    mode: str = "date"      # date | score


# ============================================================================ analyse de phrase
class QueryParser:
    def __init__(self, lib: Library):
        self.lib = lib
        self.db = lib.db

    def _phrase_index(self):
        """Toutes les expressions reconnaissables : [(clé normalisée, type, valeur, libellé)]."""
        db = self.db
        items = []
        for r in db.q("SELECT id, name FROM persons WHERE name IS NOT NULL AND name<>''"):
            items.append((self._key(r["name"]), "person", r["id"], r["name"], 0))
            first = self._key(r["name"].split()[0])
            if first and first != self._key(r["name"]):
                items.append((first, "person", r["id"], r["name"], 0))
        for r in db.q("SELECT id, name FROM chantiers"):
            items.append((self._key(r["name"]), "chantier", r["id"], r["name"], 1))
        for r in db.q("SELECT name FROM lieux"):
            items.append((self._key(r["name"]), "place", ("place_poi", r["name"]), r["name"], 2))
        for r in db.q("SELECT DISTINCT place_poi FROM photos WHERE place_poi IS NOT NULL"):
            items.append((self._key(r[0]), "place", ("place_poi", r[0]), r[0], 2))
        tax = self.lib.taxonomy
        for cat in tax.categories():
            items.append((self._key(cat["category"]), "category", cat["category"], cat["category"], 4))
            for k in cat.get("keywords", []):
                items.append((self._key(k), "category", cat["category"], cat["category"], 4))
            for lab in cat["labels"]:
                items.append((self._key(lab["name"]), "tag", lab["name"], lab["name"], 4))
                for k in lab.get("keywords", []):
                    items.append((self._key(k), "tag", lab["name"], lab["name"], 4))
        for r in db.q("SELECT name FROM tags WHERE category IS NULL"):
            items.append((self._key(r[0]), "tag", r[0], r[0], 4))
        for fld in ("place_city", "place_dept", "place_region", "place_country"):
            for r in db.q(f"SELECT DISTINCT {fld} FROM photos WHERE {fld} IS NOT NULL"):
                k = self._key(r[0])
                if len(k) >= 3:
                    items.append((k, "place", (fld, r[0]), r[0], 5))
        for r in db.q("SELECT DISTINCT camera_model FROM photos WHERE camera_model IS NOT NULL"):
            k = self._key(r[0])
            if len(k) >= 3:
                items.append((k, "camera", r[0], r[0], 6))
        items = [i for i in items if i[0]]
        # priorité, puis expressions les plus longues d'abord
        items.sort(key=lambda i: (i[4], -len(i[0])))
        return items

    @staticmethod
    def _key(s: str) -> str:
        return " ".join(singular(t) for t in norm(s).split())

    def parse(self, text: str) -> tuple[FilterState, str, list[str]]:
        f = FilterState()
        understood: list[str] = []
        raw = norm(text)
        toks = raw.split()
        sing = [singular(t) for t in toks]
        consumed = [False] * len(toks)          # retiré de la recherche visuelle
        taken = [False] * len(toks)             # déjà interprété

        def find(key: str):
            kt = key.split()
            n = len(kt)
            for i in range(len(sing) - n + 1):
                if sing[i:i + n] == kt and not any(taken[i:i + n]):
                    return i, n
            return None

        tag_names = set()
        tax = self.lib.taxonomy
        for key, kind, value, label, _ in self._phrase_index():
            hit = find(key)
            if not hit:
                continue
            i, n = hit
            for j in range(i, i + n):
                taken[j] = True
            if kind == "person":
                if value not in f.person_ids:
                    f.person_ids.append(value)
                    understood.append(f"personne : {label}")
                for j in range(i, i + n):
                    consumed[j] = True
            elif kind == "chantier":
                f.chantier_id = value
                understood.append(f"chantier : {label}")
                for j in range(i, i + n):
                    consumed[j] = True
            elif kind == "place":
                if f.place is None:
                    f.place = value
                    understood.append(f"lieu : {label}")
                for j in range(i, i + n):
                    consumed[j] = True
            elif kind == "camera":
                f.camera = value
                understood.append(f"appareil : {label}")
                for j in range(i, i + n):
                    consumed[j] = True
            elif kind == "tag":
                if value not in tag_names:
                    tag_names.add(value)
                    understood.append(f"étiquette : {label}")
            elif kind == "category":
                # « bois » seul ne sert à rien si « Terrasse bois » est déjà reconnu
                if value not in f.categories and not any(tax.category_of(t) == value for t in tag_names):
                    f.categories.append(value)
                    understood.append(f"catégorie : {label}")

        # --- dates
        years = [(i, int(t)) for i, t in enumerate(toks) if re.fullmatch(r"(19|20)\d{2}", t) and not taken[i]]
        if "entre" in toks and len(years) >= 2:
            y0, y1 = sorted([years[0][1], years[1][1]])
            f.date_from = datetime(y0, 1, 1).timestamp()
            f.date_to = datetime(y1, 12, 31, 23, 59, 59).timestamp()
            understood.append(f"de {y0} à {y1}")
            for i, _ in years[:2]:
                consumed[i] = taken[i] = True
        elif years:
            f.year = years[0][1]
            consumed[years[0][0]] = taken[years[0][0]] = True
            understood.append(f"année {f.year}")
        for i, t in enumerate(toks):
            if taken[i]:
                continue
            if t in MONTHS:
                f.month = MONTHS[t] if f.year else None
                if not f.year:
                    f.months = [MONTHS[t]]
                understood.append(f"mois : {MOIS_AFF[MONTHS[t]]}")
                consumed[i] = taken[i] = True
            elif t in SEASONS:
                f.months = SEASONS[t]
                understood.append(f"saison : {t.replace('ete', 'été')}")
                consumed[i] = taken[i] = True
        joined = " ".join(toks)
        now = datetime.now()
        for expr, fn, lab in (
            ("cette annee", lambda: (datetime(now.year, 1, 1), now), "cette année"),
            ("annee derniere", lambda: (datetime(now.year - 1, 1, 1), datetime(now.year - 1, 12, 31, 23, 59)), "l'année dernière"),
            ("ce moi", lambda: (datetime(now.year, now.month, 1), now), "ce mois-ci"),
        ):
            if expr in " ".join(sing):
                a, b = fn()
                f.date_from, f.date_to = a.timestamp(), b.timestamp()
                understood.append(lab)
                for j, t in enumerate(sing):
                    if t in expr.split():
                        consumed[j] = taken[j] = True

        # --- mots spéciaux
        for i, t in enumerate(sing):
            if taken[i]:
                continue
            if t in ("favori", "favorite", "prefere", "preferee"):
                f.favorite = True
                understood.append("favoris")
                consumed[i] = taken[i] = True
            elif t in ("floue", "flou"):
                f.quality = "blur"
                understood.append("photos floues")
                consumed[i] = taken[i] = True
            elif t in ("video", "film"):
                f.media = "video"
                understood.append("vidéos")
                consumed[i] = taken[i] = True
            elif t in ("whatsapp", "whatsap"):
                f.source = "whatsapp"
                understood.append("provenance : WhatsApp")
                consumed[i] = taken[i] = True
            elif t == "capture" and i + 1 < len(sing) and sing[i + 1] in ("ecran", "d"):
                f.source = "capture"
                understood.append("captures d'écran")
                consumed[i] = taken[i] = True
                for j in range(i + 1, min(len(sing), i + 3)):
                    if sing[j] in ("ecran", "d"):
                        consumed[j] = taken[j] = True
            elif t in ("screenshot",):
                f.source = "capture"
                understood.append("captures d'écran")
                consumed[i] = taken[i] = True
            elif t in ("telephone", "smartphone", "iphone", "portable"):
                f.source = "telephone"
                understood.append("provenance : téléphone")
                consumed[i] = taken[i] = True
            elif t == "appareil" and i + 1 < len(sing) and sing[i + 1] == "photo":
                f.source = "appareil"
                understood.append("provenance : appareil photo")
                consumed[i] = consumed[i + 1] = taken[i] = taken[i + 1] = True
            elif t in ("drone",):
                f.media = "drone"
                understood.append("photos de drone")
                consumed[i] = taken[i] = True
            elif t in ("annotee", "annote", "annotation"):
                f.annotated = True
                understood.append("photos annotées")
                consumed[i] = taken[i] = True
            elif t in ("sombre",):
                f.quality = "dark"
                understood.append("photos sombres")
                consumed[i] = taken[i] = True
            elif t in ("chantier",):
                if f.chantier_id is None:
                    f.work_only = True
                    understood.append("photos de chantier")
                consumed[i] = taken[i] = True
            elif t in ("avant", "pendant", "apres", "reserve") and i > 0 and sing[i - 1] in ("phase",):
                f.phase = {"avant": "Avant", "pendant": "Pendant", "apres": "Après", "reserve": "Réserve"}[t]
                consumed[i] = taken[i] = True

        # --- couleurs, seulement si explicitement demandé
        from .imaging import COLOR_NAMES
        for i, t in enumerate(sing):
            if t in ("couleur", "dominante", "dominant") and i + 1 < len(sing) and sing[i + 1] in COLOR_NAMES:
                f.color = sing[i + 1]
                understood.append(f"couleur : {f.color}")
                consumed[i] = consumed[i + 1] = taken[i] = taken[i + 1] = True

        # étiquettes → identifiants
        for name in tag_names:
            tid = self.db.scalar("SELECT id FROM tags WHERE name=?", (name,))
            if tid:
                f.tag_ids.append(tid)
            else:
                f.tag_ids.append(-1)

        # --- ce qui reste = recherche par le sens
        visual = [toks[i] for i in range(len(toks)) if not consumed[i] and toks[i] not in COMMAND_WORDS]
        while visual and visual[-1] in STOPWORDS:
            visual.pop()
        while visual and visual[0] in STOPWORDS:
            visual.pop(0)
        meaningful = [t for t in visual if t not in STOPWORDS]
        content = " ".join(visual) if meaningful else ""
        # mots libres (ni filtre, ni étiquette reconnue) pour la recherche par mots-clés sans IA
        f.free_words = [sing[i] for i in range(len(toks))
                        if not taken[i] and toks[i] not in COMMAND_WORDS and toks[i] not in STOPWORDS]
        return f, content, understood


# ============================================================================ exécution
class SearchEngine:
    def __init__(self, lib: Library):
        self.lib = lib
        self.db = lib.db

    # --- SQL -------------------------------------------------------------------
    def _where(self, f: FilterState, use_tags_hard: bool):
        w, p = ["p.stage>=1"], []
        if f.view == "missing":
            w.append("p.missing=1")
        else:
            w.append("p.missing=0")
        if f.view == "rejected":
            w.append("p.is_rejected=1")
        else:
            w.append("p.is_rejected=0")
        if f.view == "nodate":
            w.append("(p.date_source='fichier' OR p.taken_ts IS NULL)")
        if f.view == "nogps":
            w.append("p.lat IS NULL")
        if f.view == "nochantier":
            w.append("p.chantier_id IS NULL")
        if f.view == "inbox":
            w.append("p.reviewed=0")
        if f.view == "damaged":
            w.append("(p.integrity LIKE 'corrompue%' OR p.integrity LIKE 'illisible%')")
        if f.view == "edited":
            w.append("p.id IN (SELECT photo_id FROM edits)")
        if f.view == "pano":
            w.append("p.is_pano=1")
        if f.view == "voice":
            w.append("p.id IN (SELECT photo_id FROM voice_notes WHERE photo_id IS NOT NULL)")
        if f.view == "private":
            w.append("COALESCE(p.private,0)=1")
        if f.view == "recovered":
            w.append("p.recovered_from IS NOT NULL")
        if f.view == "species":
            w.append("p.id IN (SELECT photo_id FROM photo_species)")
        if f.hide_private:
            w.append("COALESCE(p.private,0)=0")
        if f.species_id:
            w.append("p.id IN (SELECT photo_id FROM photo_species WHERE species_id=?)")
            p.append(f.species_id)
        if f.media == "video":
            w.append("p.media_type='video'")
        elif f.media == "photo":
            w.append("p.media_type='photo'")
        elif f.media == "drone":
            w.append("p.is_drone=1")
        if f.repere:
            w.append("p.repere=?")
            p.append(f.repere)
        if f.annotated:
            w.append("p.id IN (SELECT photo_id FROM annotations)")
        if f.has_reserve:
            w.append("p.id IN (SELECT photo_id FROM reserve_photos)")
        if f.source:
            w.append("p.source=?")
            p.append(f.source)
        if f.copies:
            w.append("p.copy_of IS NOT NULL")
        if f.view == "recent":
            w.append("p.added_at >= ?")
            p.append(datetime.now().timestamp() - 30 * 86400)
        for pid in f.person_ids:
            w.append("p.id IN (SELECT photo_id FROM faces WHERE person_id=? AND ignored=0)")
            p.append(pid)
        if use_tags_hard:
            for tid in f.tag_ids:
                w.append("EXISTS (SELECT 1 FROM photo_tags pt WHERE pt.photo_id=p.id AND pt.tag_id=? AND pt.source<>'removed')")
                p.append(tid)
            for cat in f.categories:
                w.append("""EXISTS (SELECT 1 FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id
                            WHERE pt.photo_id=p.id AND t.category=? AND pt.source<>'removed')""")
                p.append(cat)
        if f.date_from is not None:
            w.append("p.taken_ts >= ?")
            p.append(f.date_from)
        if f.date_to is not None:
            w.append("p.taken_ts <= ?")
            p.append(f.date_to)
        if f.year:
            w.append("substr(p.taken_at,1,4)=?")
            p.append(f"{f.year:04d}")
        if f.month and f.year:
            w.append("substr(p.taken_at,6,2)=?")
            p.append(f"{f.month:02d}")
        if f.months:
            w.append(f"CAST(substr(p.taken_at,6,2) AS INTEGER) IN ({','.join('?' * len(f.months))})")
            p.extend(f.months)
        if f.day:
            w.append("substr(p.taken_at,1,10)=?")
            p.append(f.day)
        if f.place:
            fld, val = f.place
            assert fld in ("place_city", "place_dept", "place_region", "place_country", "place_poi")
            w.append(f"p.{fld}=?")
            p.append(val)
        if f.chantier_id:
            w.append("p.chantier_id=?")
            p.append(f.chantier_id)
        if f.work_only:
            cats = self.lib.taxonomy.work_categories()
            marks = ",".join("?" * len(cats)) or "''"
            w.append(f"""(p.chantier_id IS NOT NULL OR EXISTS (SELECT 1 FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id
                         WHERE pt.photo_id=p.id AND pt.source<>'removed' AND t.category IN ({marks})))""")
            p.extend(cats)
        if f.album_id:
            w.append("p.id IN (SELECT photo_id FROM album_photos WHERE album_id=?)")
            p.append(f.album_id)
        if f.camera:
            w.append("p.camera_model=?")
            p.append(f.camera)
        if f.favorite:
            w.append("p.favorite=1")
        if f.rating_min:
            w.append("p.rating>=?")
            p.append(f.rating_min)
        if f.color:
            w.append("(',' || p.colors || ',') LIKE ?")
            p.append(f"%,{f.color},%")
        if f.phase:
            w.append("p.phase=?")
            p.append(f.phase)
        s = self.lib.settings
        if f.quality == "blur":
            w.append("p.blur < ? AND p.quality_ok=0")
            p.append(s.get("blur_threshold", 60))
        elif f.quality == "dark":
            w.append("p.brightness < ? AND p.quality_ok=0")
            p.append(s.get("dark_threshold", 45))
        elif f.quality == "bright":
            w.append("(p.brightness > ? OR p.overexposed > 0.25) AND p.quality_ok=0")
            p.append(s.get("bright_threshold", 215))
        if f.bbox:
            a, b, c, d = f.bbox
            w.append("p.lat BETWEEN ? AND ? AND p.lon BETWEEN ? AND ?")
            p.extend([min(a, c), max(a, c), min(b, d), max(b, d)])
        return " AND ".join(w), p

    def _candidates(self, f: FilterState, use_tags_hard=True, order="p.taken_ts DESC"):
        where, params = self._where(f, use_tags_hard)
        return [r[0] for r in self.db.q(f"SELECT p.id FROM photos p WHERE {where} ORDER BY {order}, p.id DESC", params)]

    # --- recherche principale -------------------------------------------------------
    def run(self, f: FilterState, order: str = "date_desc") -> SearchResult:
        from .ai.clip_engine import ClipEngine
        sql_order = {"date_desc": "p.taken_ts DESC", "date_asc": "p.taken_ts ASC",
                     "name": "p.filename COLLATE NOCASE ASC", "added": "p.added_at DESC",
                     "quality": "COALESCE(p.quality_score, 0) DESC"}.get(order, "p.taken_ts DESC")
        understood: list[str] = []
        f = f.copy()
        content = ""
        free_words: list[str] = []
        text_tags: list = []
        text_cats: list = []
        if f.text.strip():
            pf, content, understood = QueryParser(self.lib).parse(f.text)
            free_words = getattr(pf, "free_words", [])
            text_tags = [t for t in pf.tag_ids if t not in f.tag_ids]
            text_cats = [c for c in pf.categories if c not in f.categories]
            # fusion des filtres issus de la phrase (les étiquettes restent à part)
            for k in ("person_ids", "months"):
                getattr(f, k).extend(x for x in getattr(pf, k) if x not in getattr(f, k))
            for k in ("date_from", "date_to", "year", "month", "place", "chantier_id", "camera", "color", "quality", "phase",
                      "media", "source"):
                if getattr(pf, k) is not None and getattr(f, k) is None:
                    setattr(f, k, getattr(pf, k))
            f.favorite = f.favorite or pf.favorite
            f.work_only = f.work_only or pf.work_only
            f.annotated = f.annotated or pf.annotated

        engine = ClipEngine.get()
        clip_ok = self.lib.settings.get("ai_content", True) and engine.available() and \
            self.db.scalar("SELECT COUNT(*) FROM embeddings WHERE clip IS NOT NULL", default=0) > 0

        # --- recherche par image
        if f.similar_to is not None or f.similar_vec is not None:
            return self._similar(f, sql_order, understood)

        # --- recherche par le sens (IA) ; les étiquettes de la phrase donnent un bonus
        if f.text.strip() and clip_ok and (content or text_tags or text_cats):
            cands = self._candidates(f, use_tags_hard=True, order=sql_order)
            if not cands:
                return SearchResult([], {}, understood, "score")
            visual_query = content or f.text
            try:
                qv = engine.encode_texts([visual_query])[0]
            except Exception:
                qv = None
            if qv is not None:
                ids, mat = self.db.load_matrix("clip", cands)
                if len(ids):
                    sims = mat @ qv
                    tagcount = self._tag_matches(ids, text_tags, text_cats)
                    score = sims + 0.05 * tagcount
                    thr = float(self.lib.settings.get("search_threshold", 0.20))
                    best = float(sims.max()) if len(sims) else 0
                    cutoff = max(thr, best - 0.10)
                    keep = [(ids[i], float(score[i])) for i in range(len(ids))
                            if tagcount[i] > 0 or sims[i] >= cutoff]
                    # texte lu sur les photos (OCR), notes, noms de fichiers : correspondance exacte
                    if free_words:
                        kept = {k for k, _ in keep}
                        blobs = self._text_blobs(cands)
                        for c in cands:
                            if c not in kept and all(w in blobs.get(c, "") for w in free_words):
                                keep.append((c, 0.5))
                    keep.sort(key=lambda x: -x[1])
                    if content:
                        understood.append(f"recherche visuelle : « {content} »")
                    return SearchResult([k for k, _ in keep], {k: s for k, s in keep}, understood, "score")

        # --- sans IA : filtres stricts (étiquettes comprises) + mots-clés
        f.tag_ids = f.tag_ids + [t for t in text_tags if t not in f.tag_ids]
        f.categories = f.categories + [c for c in text_cats if c not in f.categories]
        cands = self._candidates(f, use_tags_hard=True, order=sql_order)
        if f.text.strip():
            words = free_words
            if words:
                blobs = self._text_blobs(cands)
                cands = [c for c in cands if all(w in blobs.get(c, "") for w in words)]
                understood.append(f"mots-clés : « {' '.join(words)} »")
        return SearchResult(cands, {}, understood, "date")

    def _tag_matches(self, ids, tag_ids, cats) -> np.ndarray:
        out = np.zeros(len(ids), dtype=np.float32)
        if not tag_ids and not cats:
            return out
        pos = {pid: i for i, pid in enumerate(ids)}
        if tag_ids:
            marks = ",".join("?" * len(tag_ids))
            for r in self.db.q(f"""SELECT photo_id, COUNT(*) FROM photo_tags WHERE tag_id IN ({marks})
                                   AND source<>'removed' GROUP BY photo_id""", tag_ids):
                if r[0] in pos:
                    out[pos[r[0]]] += r[1]
        if cats:
            marks = ",".join("?" * len(cats))
            for r in self.db.q(f"""SELECT pt.photo_id, COUNT(DISTINCT t.category) FROM photo_tags pt
                                   JOIN tags t ON t.id=pt.tag_id WHERE t.category IN ({marks})
                                   AND pt.source<>'removed' GROUP BY pt.photo_id""", cats):
                if r[0] in pos:
                    out[pos[r[0]]] += r[1]
        return out

    def _text_blobs(self, ids) -> dict:
        if not ids:
            return {}
        rows = self.db.q("""SELECT p.id, p.filename, p.note, p.description, p.place_city, p.place_dept,
                                   p.place_poi, p.camera_model, c.name AS chantier, p.ocr_text, p.repere,
                                   (SELECT GROUP_CONCAT(t.name, ' ') FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id
                                    WHERE pt.photo_id=p.id AND pt.source<>'removed') AS tags,
                                   (SELECT GROUP_CONCAT(pe.name, ' ') FROM faces f JOIN persons pe ON pe.id=f.person_id
                                    WHERE f.photo_id=p.id) AS persons,
                                   (SELECT GROUP_CONCAT(v.transcript, ' ') FROM voice_notes v
                                    WHERE v.photo_id=p.id) AS voix,
                                   (SELECT GROUP_CONCAT(s.nom || ' ' || s.latin, ' ') FROM photo_species ps
                                    JOIN species s ON s.id=ps.species_id WHERE ps.photo_id=p.id) AS especes
                            FROM photos p LEFT JOIN chantiers c ON c.id=p.chantier_id""")
        keep = set(ids)
        out = {}
        for r in rows:
            if r["id"] in keep:
                txt = " ".join(str(x) for x in tuple(r)[1:] if x)
                out[r["id"]] = " " + " ".join(singular(t) for t in norm(txt).split()) + " "
        # correspondance par début de mot
        return {k: v for k, v in out.items()}

    def _similar(self, f: FilterState, sql_order, understood) -> SearchResult:
        cands = self._candidates(f, use_tags_hard=True, order=sql_order)
        from .ai.clip_engine import ClipEngine
        use_clip = self.db.scalar("SELECT COUNT(*) FROM embeddings WHERE clip IS NOT NULL", default=0) > 0
        col = "clip" if use_clip else "basic"
        qv = None
        if f.similar_to is not None:
            r = self.db.q1(f"SELECT {col} FROM embeddings WHERE photo_id=?", (f.similar_to,))
            if r is None or r[0] is None:
                col = "basic"
                r = self.db.q1("SELECT basic FROM embeddings WHERE photo_id=?", (f.similar_to,))
            if r is not None and r[0] is not None:
                qv = np.frombuffer(r[0], dtype=np.float32)
        elif f.similar_vec is not None:
            vec = f.similar_vec
            if isinstance(vec, dict):
                qv = vec.get(col)
                if qv is None:
                    col = "basic"
                    qv = vec.get("basic")
            else:
                qv = vec
        if qv is None:
            return SearchResult([], {}, understood + ["photo de référence non analysée"], "score")
        ids, mat = self.db.load_matrix(col, cands)
        if not len(ids):
            return SearchResult([], {}, understood, "score")
        sims = mat @ qv
        thr = float(self.lib.settings.get("similar_threshold", 0.70))
        if col == "basic":
            thr = max(thr, 0.80)
        keep = [(ids[i], float(sims[i])) for i in np.argsort(-sims) if sims[i] >= thr and ids[i] != f.similar_to]
        understood.append(f"photos similaires à {f.similar_label or 'la photo choisie'}"
                          + ("" if col == "clip" else " (comparaison simple, sans IA)"))
        return SearchResult([k for k, _ in keep[:2000]], {k: s for k, s in keep[:2000]}, understood, "score")


def vector_for_external_image(path: str) -> dict:
    """Vecteurs d'une photo glissée depuis l'extérieur de la bibliothèque."""
    from . import imaging
    from .ai.clip_engine import ClipEngine
    img = imaging.open_image(path, max_side=800)
    out = {"basic": imaging.basic_vector(img)}
    eng = ClipEngine.get()
    if eng.available():
        try:
            t = img.copy()
            t.thumbnail((400, 400))
            out["clip"] = eng.encode_images([t])[0]
        except Exception:
            pass
    return out
