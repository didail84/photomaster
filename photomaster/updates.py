"""Vérification des nouvelles versions (GitHub, ou Relais / NAS).

Source (Réglages ▸ Mises à jour ▸ « Mises à jour depuis ») :
    • « didail84/photomaster »               → dernière release GitHub du dépôt ;
    • « https://…/relais.json »              → manifeste publié par Relais (GitHub ou NAS) ;
    • « \\\\NAS\\relais\\photomaster\\relais.json » ou « /Volumes/… »  → fichier sur un partage du NAS.

Un manifeste Relais (ou catalogue) est accepté s'il contient « version » ; un catalogue Relais
contenant plusieurs logiciels est aussi accepté (entrée dont l'id vaut « photomaster »).
PhotoMaster ne s'installe jamais tout seul : il propose la page de téléchargement, ou laisse Relais faire.
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path

from . import APP_ID, APP_VERSION

GITHUB_API = "https://api.github.com/repos/{repo}/releases/latest"
_opener = None   # remplaçable pour les tests : fn(url) -> bytes


def version_key(v: str) -> tuple:
    nums = re.findall(r"\d+", (v or "").lstrip("vV"))
    return tuple(int(n) for n in nums[:4]) + (0,) * (4 - len(nums[:4]))


def newer(a: str, b: str) -> bool:
    """a est-elle plus récente que b ?"""
    return version_key(a) > version_key(b)


def _read(src: str) -> bytes:
    if _opener is not None:
        return _opener(src)
    if re.match(r"^https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": f"PhotoMaster/{APP_VERSION}",
                                                   "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read()
    return Path(src).read_bytes()


def _from_manifest(data: dict, src: str) -> dict:
    if "apps" in data or "logiciels" in data:            # catalogue Relais
        items = data.get("apps") or data.get("logiciels") or []
        if isinstance(items, dict):
            items = [dict(v, id=k) for k, v in items.items()]
        data = next((a for a in items if (a.get("id") or "").lower() == APP_ID), {})
    v = str(data.get("version") or "")
    if not v:
        raise ValueError("pas de numéro de version dans le manifeste")
    url = data.get("page") or data.get("url") or (f"https://github.com/{data['depot']}/releases/latest"
                                                  if data.get("depot") else src)
    return {"version": v.lstrip("vV"), "url": url, "notes": data.get("notes") or "", "source": src}


def fetch_latest(source: str) -> dict:
    source = (source or "").strip()
    if not source:
        raise ValueError("aucune source de mises à jour")
    if re.match(r"^[\w.-]+/[\w.-]+$", source):          # dépôt GitHub
        data = json.loads(_read(GITHUB_API.format(repo=source)).decode("utf-8"))
        tag = data.get("tag_name") or ""
        assets = [{"nom": a.get("name"), "url": a.get("browser_download_url")} for a in data.get("assets") or []]
        return {"version": tag.lstrip("vV"), "url": data.get("html_url") or f"https://github.com/{source}/releases",
                "notes": data.get("body") or "", "assets": assets, "source": source}
    return _from_manifest(json.loads(_read(source).decode("utf-8")), source)


def check(app_settings, force: bool = False, current: str = APP_VERSION) -> dict:
    """{"available": bool, "version", "url", "notes"} ; {"available": False, "skipped": True} si pas l'heure."""
    if not force:
        if not app_settings.get("update_check", True):
            return {"available": False, "skipped": True}
        if time.time() - float(app_settings.get("update_last") or 0) < 20 * 3600:
            return {"available": False, "skipped": True}
    info = fetch_latest(app_settings.get("update_source") or "didail84/photomaster")
    try:
        app_settings.data["update_last"] = time.time()
        app_settings.save()
    except Exception:
        pass
    info["available"] = bool(info["version"]) and newer(info["version"], current)
    if not force and info["available"] and info["version"] == (app_settings.get("update_skip") or ""):
        info["available"] = False
    return info
