"""Rédaction par Gemini (option, désactivée par défaut).

Seul le TEXTE du brouillon est envoyé à Google : jamais de photo, jamais de fichier.
La clé se colle dans Réglages ▸ IA en ligne ; elle s'obtient gratuitement sur
https://aistudio.google.com/apikey (compte Google nécessaire).
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request

KEY_URL = "https://aistudio.google.com/apikey"
DEFAULT_MODEL = "gemini-2.5-flash"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiError(RuntimeError):
    pass


def _post(url: str, body: dict, key: str, timeout: float = 90) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        return json.loads(r.read().decode("utf-8"))


def complete(prompt: str, app_settings) -> str:
    key = (app_settings.get("gemini_key") or "").strip()
    if not key:
        raise GeminiError("Aucune clé Gemini : collez-la dans Réglages ▸ IA en ligne "
                          f"(clé gratuite sur {KEY_URL}).")
    model = (app_settings.get("gemini_model") or DEFAULT_MODEL).strip()
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2048}}
    try:
        data = _post(API.format(model=model), body, key)
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            pass
        if e.code in (400, 401, 403):
            raise GeminiError(f"Gemini refuse la clé ou la demande ({e.code}). Vérifiez la clé dans Réglages. "
                              f"{detail}".strip())
        if e.code == 404:
            raise GeminiError(f"Modèle « {model} » inconnu chez Gemini : corrigez le nom dans Réglages "
                              f"(ex. {DEFAULT_MODEL}).")
        if e.code == 429:
            raise GeminiError("Quota Gemini gratuit atteint : réessayez plus tard ou utilisez l'IA locale.")
        raise GeminiError(f"Erreur Gemini {e.code}. {detail}".strip())
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise GeminiError(f"Gemini injoignable (pas d'Internet ?) : {e}")
    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
    except (KeyError, IndexError, TypeError):
        raise GeminiError("Réponse de Gemini vide ou bloquée : réessayez, ou utilisez le brouillon.")
    if not text:
        raise GeminiError("Réponse de Gemini vide : réessayez, ou utilisez le brouillon.")
    return text
