"""Outils texte : normalisation sans accents, singulier, mots vides français."""
from __future__ import annotations

import re
import unicodedata

STOPWORDS = {
    "a", "à", "ai", "au", "aux", "avec", "ce", "ces", "cette", "dans", "de", "des", "du",
    "elle", "en", "est", "et", "il", "ils", "je", "j", "l", "la", "le", "les", "leur", "lui",
    "ma", "me", "mes", "moi", "mon", "ne", "nos", "notre", "on", "ou", "où", "par", "pas",
    "pour", "qu", "que", "qui", "sa", "se", "ses", "son", "sont", "sur", "ta", "te", "tes",
    "toi", "ton", "tu", "un", "une", "vos", "votre", "vous", "y", "d", "s", "c", "n", "m", "t",
    "trouve", "trouver", "montre", "montrer", "affiche", "afficher", "cherche", "chercher",
    "donne", "voir", "photo", "photos", "image", "images", "cliche", "cliches", "toutes",
    "tous", "tout", "toute", "prise", "prises", "pris", "realise", "realisee", "realisees",
    "realises", "fait", "faite", "faites", "ete_prises", "ya", "entre", "depuis", "vers",
    "pendant", "lors", "quand", "celles", "ceux", "mais", "aussi", "plus", "tres", "sous",
    "chez", "dont", "ont", "sans", "the", "of",
}


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm(s: str) -> str:
    """minuscules, sans accents, ponctuation → espaces."""
    s = strip_accents((s or "").lower())
    s = re.sub(r"[’'`´]", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def singular(w: str) -> str:
    if len(w) > 4 and w.endswith("aux"):
        return w[:-3] + "al"
    if len(w) > 3 and (w.endswith("s") or w.endswith("x")) and not w.endswith("ss"):
        return w[:-1]
    return w


def tokens(s: str) -> list[str]:
    return [singular(t) for t in norm(s).split() if t]


def content_tokens(s: str) -> list[str]:
    return [t for t in tokens(s) if t not in STOPWORDS and norm(t) not in STOPWORDS]
