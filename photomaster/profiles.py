"""Profils de la famille et mode simple.

Profils « adulte » : tout est permis ; un code à 4 chiffres est facultatif.
Profils « enfant » : bibliothèques choisies seulement (Famille par défaut), photos privées masquées,
rien ne peut être supprimé, déplacé ou modifié. « Mode simple » : écran à grosses images (pour le plus jeune).

Pour quitter le mode simple ou passer d'un profil enfant à un profil adulte, il faut le code d'un adulte ;
si aucun adulte n'a de code, une petite opération de calcul est demandée (suffit pour un enfant de 5 ans).
"""
from __future__ import annotations

import hashlib
import random
import secrets

KINDS = {"adulte": "Adulte", "enfant": "Enfant"}


def _hash(pin: str, salt: str) -> str:
    return hashlib.sha256((salt + ":" + pin).encode()).hexdigest()


def all_profiles(app_settings) -> list[dict]:
    return list(app_settings.get("profiles") or [])


def get(app_settings, name: str) -> dict | None:
    return next((p for p in all_profiles(app_settings) if p["name"] == name), None)


def save_all(app_settings, profiles: list[dict]):
    app_settings.data["profiles"] = profiles
    app_settings.save()


def make(name: str, kind: str = "adulte", pin: str = "", libraries: list[str] | None = None,
         simple: bool = False) -> dict:
    p = {"name": name.strip(), "kind": kind if kind in KINDS else "adulte", "libraries": list(libraries or []),
         "simple": bool(simple and kind == "enfant"), "salt": secrets.token_hex(4), "pin": ""}
    if pin:
        p["pin"] = _hash(pin, p["salt"])
    return p


def set_pin(p: dict, pin: str):
    p["salt"] = p.get("salt") or secrets.token_hex(4)
    p["pin"] = _hash(pin, p["salt"]) if pin else ""


def check_pin(p: dict, pin: str) -> bool:
    if not p.get("pin"):
        return True
    return secrets.compare_digest(p["pin"], _hash(pin or "", p.get("salt", "")))


def adults(app_settings) -> list[dict]:
    return [p for p in all_profiles(app_settings) if p.get("kind") != "enfant"]


def adult_unlock(app_settings, pin: str) -> bool:
    """Vrai si le code correspond à un adulte qui a un code."""
    return any(p.get("pin") and check_pin(p, pin) for p in adults(app_settings))


def adults_have_pin(app_settings) -> bool:
    return any(p.get("pin") for p in adults(app_settings))


def challenge() -> tuple[str, int]:
    a, b = random.randint(6, 19), random.randint(6, 19)
    return f"Combien font {a} × {b} ?", a * b


def is_child(p: dict | None) -> bool:
    return bool(p) and p.get("kind") == "enfant"


def can_modify(p: dict | None) -> bool:
    return not is_child(p)


def allowed_libraries(app_settings, p: dict | None) -> list[str]:
    names = [lib["name"] for lib in app_settings["libraries"]]
    if not is_child(p):
        return names
    allowed = [n for n in (p.get("libraries") or []) if n in names]
    if allowed:
        return allowed
    fam = [lib["name"] for lib in app_settings["libraries"] if lib.get("kind") == "famille"]
    return fam or names[:1]
