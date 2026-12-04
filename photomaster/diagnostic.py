"""Vérification de l'installation (Outils ▸ Vérifier mon installation).

Chaque test renvoie un dict : {"nom", "etat": "ok"|"erreur"|"info"|"absent", "detail", "conseil"}.
Les tests qui ont besoin de l'interface (micro, affichage 3D) sont faits par la fenêtre de diagnostic.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import socket
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

from . import APP_VERSION, perf
from .config import app_data_dir, models_dir

UA = {"User-Agent": f"PhotoMaster/{APP_VERSION} (diagnostic)"}
_opener = None   # remplaçable pour les tests : fn(url, timeout) -> bytes


def _get(url: str, timeout: float = 8) -> bytes:
    if _opener is not None:
        return _opener(url, timeout)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def R(nom, etat, detail="", conseil=""):
    return {"nom": nom, "etat": etat, "detail": detail, "conseil": conseil}


def _has(mod: str) -> bool:
    try:
        return importlib.util.find_spec(mod) is not None
    except Exception:
        return False


# ---------------------------------------------------------------------------------------------- tests
def t_systeme(app_settings):
    m = perf.machine()
    light, why = perf.auto_light(m)
    mode = app_settings.get("performance", "auto") if app_settings else "auto"
    ram = f"{m['ram_go']:.0f} Go" if m["ram_go"] else "mémoire inconnue"
    actif = perf.is_light(app_settings)
    det = (f"{m['systeme']} {m['version']} · {m['processeur']} · {m['coeurs']} cœurs · {ram} · Python {m['python']}"
           f" — IA {'légère' if actif else 'normale'}" + (f" (auto : {why})" if mode == "auto" and light else ""))
    return R("Ordinateur", "info", det,
             "Réglages ▸ Analyse ▸ Puissance de l'ordinateur pour forcer le mode léger ou normal.")


def t_disque(_):
    try:
        free = shutil.disk_usage(app_data_dir()).free / 1024 ** 3
    except OSError:
        return R("Espace disque", "erreur", "illisible")
    if free < 2:
        return R("Espace disque", "erreur", f"{free:.1f} Go libres",
                 "Libérez de la place : miniatures et modèles d'IA ont besoin de 2 à 4 Go.")
    return R("Espace disque", "ok", f"{free:.0f} Go libres")


def t_ecriture(_):
    try:
        p = app_data_dir() / ".test_ecriture"
        p.write_text("ok")
        p.unlink()
        return R("Dossier des données", "ok", str(app_data_dir()))
    except OSError as e:
        return R("Dossier des données", "erreur", str(e), "Vérifiez les droits du dossier, ou l'espace disque.")


def t_internet(_):
    try:
        _get("https://api.open-meteo.com/v1/forecast?latitude=44&longitude=5&current=temperature_2m", 6)
        return R("Internet", "ok", "connecté")
    except Exception as e:
        return R("Internet", "erreur", f"{type(e).__name__}",
                 "Sans Internet, tout fonctionne sauf la météo, les fonds de carte, les mises à jour "
                 "et le premier téléchargement des modèles.")


def t_meteo(_):
    d = date.today().isoformat()
    try:
        data = json.loads(_get("https://api.open-meteo.com/v1/forecast?latitude=44.12&longitude=5.18"
                               f"&daily=temperature_2m_max,precipitation_sum&timezone=Europe%2FParis"
                               f"&start_date={d}&end_date={d}", 10))
        t = data["daily"]["temperature_2m_max"][0]
        return R("Météo (Open-Meteo)", "ok", f"réponse reçue : {t} °C max aujourd'hui à Bédoin")
    except Exception as e:
        return R("Météo (Open-Meteo)", "erreur", f"{type(e).__name__}: {e}"[:160],
                 "Vérifiez Internet. Si un pare-feu d'entreprise bloque open-meteo.com, le journal reste "
                 "utilisable sans météo.")


def t_cartes(_):
    from .chantiers import TILE_SOURCES, CADASTRE, _tile_xy
    x, y = _tile_xy(44.1243, 5.1804, 15)
    out, bad = [], []
    for key, label in (("ign_ortho", "photo aérienne IGN"), ("osm", "OpenStreetMap")):
        url = TILE_SOURCES[key][0].format(z=15, x=x, y=y)
        try:
            b = _get(url, 8)
            (out if len(b) > 500 else bad).append(label)
        except Exception:
            bad.append(label)
    try:
        b = _get(CADASTRE.format(z=17, x=_tile_xy(44.1243, 5.1804, 17)[0], y=_tile_xy(44.1243, 5.1804, 17)[1]), 8)
        (out if len(b) > 100 else bad).append("cadastre")
    except Exception:
        bad.append("cadastre")
    if not bad:
        return R("Fonds de carte", "ok", ", ".join(out))
    return R("Fonds de carte", "erreur" if not out else "info",
             ("fonctionnent : " + ", ".join(out) + " · " if out else "") + "ne répondent pas : " + ", ".join(bad),
             "Vérifiez Internet. Les rapports utilisent automatiquement OpenStreetMap si l'IGN ne répond pas.")


def t_ia_contenu(_):
    if not _has("sentence_transformers"):
        return R("IA du contenu (étiquettes, recherche)", "absent", "non installée",
                 "Relancez l'installation et répondez « O » à la question sur l'IA.")
    try:
        import torch  # type: ignore
        v = torch.__version__
    except Exception as e:
        return R("IA du contenu (étiquettes, recherche)", "erreur", f"PyTorch ne se charge pas : {e}"[:160],
                 "Relancez l'installation. Sur un Mac Intel, elle utilise PyTorch 2.2.2 (dernière version prévue "
                 "pour ces Mac).")
    hf = models_dir() / "hf"
    have = any(models_dir().glob("**/*clip*")) or (hf.exists() and any(hf.glob("**/*clip*")))
    return R("IA du contenu (étiquettes, recherche)", "ok",
             f"installée (PyTorch {v}) · modèles {'présents' if have else 'téléchargés à la première analyse'}")


def t_visages(_):
    from .ai.faces import _model_path, DET_FILE, REC_FILE
    miss = [n for n in (DET_FILE, REC_FILE) if not _model_path(n)]
    if miss:
        return R("Reconnaissance des visages", "erreur", "modèle manquant : " + ", ".join(miss),
                 "Outils ▸ Télécharger les modèles, ou relancez l'installation (Internet nécessaire).")
    return R("Reconnaissance des visages", "ok", "modèles présents")


def t_ocr(_):
    if not _has("rapidocr_onnxruntime"):
        return R("Lecture du texte (OCR)", "absent", "non installée", "Relancez l'installation.")
    return R("Lecture du texte (OCR)", "ok", "installée (modèles inclus)")


def t_voix(app_settings):
    if not _has("faster_whisper"):
        return R("Notes vocales (transcription)", "absent", "non installée",
                 "Relancez l'installation avec l'option IA. L'enregistrement et l'écoute fonctionnent sans.")
    name = perf.whisper_model(app_settings)
    have = any((models_dir() / "whisper").glob(f"*{name}*")) if (models_dir() / "whisper").exists() else False
    return R("Notes vocales (transcription)", "ok",
             f"installée · modèle « {name} » {'présent' if have else 'téléchargé à la première transcription'}")


def t_redaction(app_settings):
    eng = (app_settings.get("redaction_engine") if app_settings else "local") or "local"
    if eng == "gemini":
        key = (app_settings.get("gemini_key") or "").strip()
        if not key:
            return R("Rédaction du compte rendu", "erreur", "Gemini choisi mais aucune clé",
                     "Réglages ▸ IA en ligne : collez la clé (gratuite sur aistudio.google.com/apikey).")
        return R("Rédaction du compte rendu", "ok", f"Gemini ({app_settings.get('gemini_model')}) · clé enregistrée")
    if not _has("llama_cpp"):
        return R("Rédaction du compte rendu", "absent", "IA locale non installée (le brouillon reste disponible)",
                 "Relancez l'installation et répondez « o » à la rédaction, ou choisissez Gemini dans Réglages.")
    from .ai_report import LocalLLM
    mf = LocalLLM.model_file(app_settings)
    return R("Rédaction du compte rendu", "ok",
             f"IA locale installée · modèle {'présent' if mf else 'téléchargé au premier usage'}")


def t_video(_):
    try:
        import cv2
        import numpy as np
    except Exception:
        return R("Vidéo timelapse", "erreur", "OpenCV absent", "Relancez l'installation.")
    tmp = Path(tempfile.mkdtemp(prefix="pm_diag_")) / "t.mp4"
    used = None
    for codec in ("avc1", "mp4v"):
        try:
            w = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*codec), 10, (64, 48))
            if w.isOpened():
                for _ in range(5):
                    w.write(np.zeros((48, 64, 3), np.uint8))
                w.release()
                if tmp.exists() and tmp.stat().st_size > 0:
                    used = codec
                    break
        except Exception:
            pass
    shutil.rmtree(tmp.parent, ignore_errors=True)
    if used == "avc1":
        return R("Vidéo timelapse", "ok", "format H.264 (lisible partout)")
    if used:
        return R("Vidéo timelapse", "info", "format MPEG-4 de secours (lisible avec VLC)",
                 "La vidéo est créée ; si elle ne se lit pas sur un téléphone, ouvrez-la avec VLC.")
    return R("Vidéo timelapse", "erreur", "aucun encodeur vidéo", "Relancez l'installation.")


def t_reseau_local(app_settings):
    from . import reception
    ip = reception.local_ip()
    port = int(app_settings.get("reception_port", 8765)) if app_settings else 8765
    if not ip:
        return R("Réception Wi-Fi", "erreur", "pas de réseau local détecté",
                 "Connectez l'ordinateur au Wi-Fi ou au câble de la box.")
    s = socket.socket()
    try:
        s.bind(("", port))
        free = True
    except OSError:
        free = False
    finally:
        s.close()
    if not free and not reception.Server.running():
        return R("Réception Wi-Fi", "erreur", f"port {port} déjà utilisé",
                 "Changez le port dans Réglages ▸ Réception Wi-Fi.")
    return R("Réception Wi-Fi", "ok", f"adresse prévue : http://{ip}:{port}",
             "La 1re fois, autorisez PhotoMaster quand le pare-feu (Windows ou Mac) le demande.")


def t_mises_a_jour(app_settings):
    from . import updates
    try:
        info = updates.check(app_settings, force=True)
    except Exception as e:
        return R("Mises à jour", "info", f"source injoignable : {e}"[:160],
                 "Normal tant que le dépôt GitHub didail84/photomaster n'a pas de version publiée.")
    if info.get("available"):
        return R("Mises à jour", "info", f"version {info['version']} disponible", "Aide ▸ Vérifier les mises à jour.")
    return R("Mises à jour", "ok", f"à jour ({APP_VERSION})")


TESTS = [t_systeme, t_disque, t_ecriture, t_internet, t_meteo, t_cartes, t_ia_contenu, t_visages, t_ocr, t_voix,
         t_redaction, t_video, t_reseau_local, t_mises_a_jour]
NEED_NET = {t_meteo, t_cartes, t_mises_a_jour}
NET_NAMES = {t_meteo: "Météo (Open-Meteo)", t_cartes: "Fonds de carte", t_mises_a_jour: "Mises à jour"}


def run(app_settings=None, progress=None, cancel=None) -> list[dict]:
    out = []
    online = True
    for i, t in enumerate(TESTS):
        if cancel and cancel():
            break
        if t in NEED_NET and not online:
            out.append(R(NET_NAMES.get(t, t.__name__), "info", "non testé (pas d'Internet)"))
            continue
        try:
            r = t(app_settings)
        except Exception as e:
            r = R(t.__name__, "erreur", f"{type(e).__name__}: {e}"[:160])
        if t is t_internet and r["etat"] != "ok":
            online = False
        out.append(r)
        if progress:
            progress(i + 1, len(TESTS))
    return out


ICONS = {"ok": "✔", "erreur": "✘", "absent": "–", "info": "ℹ"}


def as_text(results: list[dict]) -> str:
    lines = [f"PhotoMaster {APP_VERSION} — vérification du {time.strftime('%d/%m/%Y %H:%M')}", ""]
    for r in results:
        lines.append(f"{ICONS.get(r['etat'], '?')} {r['nom']} : {r['detail']}")
        if r.get("conseil") and r["etat"] != "ok":
            lines.append(f"    → {r['conseil']}")
    return "\n".join(lines)
