"""Compte rendu de visite rédigé automatiquement à partir des notes, notes vocales, étiquettes, réserves,
photos obligatoires et météo d'une période.

1. Brouillon structuré (toujours disponible, instantané, sans IA) : il n'utilise que les faits enregistrés.
2. Option « rédaction par IA locale » : un petit modèle de langage (≈ 2 Go, téléchargé une fois)
   reformule le brouillon en texte suivi. Il tourne sur l'ordinateur, sans Internet ; c'est plus lent
   et le texte doit toujours être relu.
"""
from __future__ import annotations

import threading
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from . import checklists, journal, reserves, weather
from .config import models_dir

LLM_REPO = "Qwen/Qwen2.5-3B-Instruct-GGUF"
LLM_FILE = "qwen2.5-3b-instruct-q4_k_m.gguf"
PROMPT = ("Tu es chef de chantier en travaux publics (assainissement, phyto-épuration, bassins, "
          "aménagements extérieurs). À partir des éléments ci-dessous, rédige un compte rendu de visite de "
          "chantier en français, clair et professionnel, en paragraphes courts avec les mêmes titres. "
          "N'invente AUCUN fait, chiffre, nom ou date : utilise uniquement ce qui est fourni. "
          "Garde la liste des réserves telle quelle.\n\n")


def facts(lib, cid: int, d0: str | None = None, d1: str | None = None) -> dict:
    db = lib.db
    c = db.q1("SELECT * FROM chantiers WHERE id=?", (cid,))
    cond, params = "chantier_id=? AND missing=0 AND is_rejected=0", [cid]
    if d0:
        cond += " AND substr(taken_at,1,10)>=?"
        params.append(d0)
    if d1:
        cond += " AND substr(taken_at,1,10)<=?"
        params.append(d1)
    photos = db.q(f"SELECT * FROM photos WHERE {cond} ORDER BY taken_ts", params)
    ids = [p["id"] for p in photos]
    phases = Counter(p["phase"] or "sans phase" for p in photos)
    tags = Counter()
    for pid in ids:
        for t in db.photo_tags(pid):
            tags[t["name"]] += 1
    notes = [(p["taken_at"][:10] if p["taken_at"] else "", p["note"]) for p in photos if p["note"]]
    vnotes = [(datetime.fromtimestamp(v["recorded_at"]).strftime("%Y-%m-%d") if v["recorded_at"] else "", v["transcript"])
              for v in db.q("SELECT * FROM voice_notes WHERE chantier_id=? AND transcript<>'' ORDER BY recorded_at", (cid,))
              if (not d0 or datetime.fromtimestamp(v["recorded_at"] or 0).strftime("%Y-%m-%d") >= d0)
              and (not d1 or datetime.fromtimestamp(v["recorded_at"] or 0).strftime("%Y-%m-%d") <= d1)]
    rs = reserves.for_chantier(lib, cid)
    in_period = lambda s: s and (not d0 or s >= d0) and (not d1 or s <= d1)  # noqa: E731
    new_r = [r for r in rs if in_period(r["created_date"])]
    lifted = [r for r in rs if r["status"] == "levée" and in_period(r["lifted_date"])]
    open_r = [r for r in rs if r["status"] != "levée"]
    done, total = checklists.completion(lib, cid)
    days = sorted({p["taken_at"][:10] for p in photos if p["taken_at"]})
    jr = [journal.entry(lib, cid, d) for d in days]
    meteo = []
    pos = journal.chantier_position(lib, cid)
    if pos and days:
        try:
            w = weather.fetch_range(lib, pos[0], pos[1], days[0], days[-1])
            meteo = [(d, weather.describe(w.get(d), icons=False)) for d in days if w.get(d)]
        except Exception:
            meteo = []
    return {"chantier": dict(c), "periode": (d0 or (days[0] if days else None), d1 or (days[-1] if days else None)),
            "n_photos": len(photos), "phases": dict(phases), "tags": tags.most_common(8), "notes": notes,
            "voice": vnotes, "new_reserves": [dict(r) for r in new_r], "lifted": [dict(r) for r in lifted],
            "open_reserves": [dict(r) for r in open_r], "checklist": (done, total),
            "missing": checklists.missing(lib, cid), "journal": jr, "meteo": meteo, "days": days}


def _d(s):
    return datetime.fromisoformat(s).strftime("%d/%m/%Y") if s else "?"


def draft(f: dict) -> str:
    c = f["chantier"]
    L = [f"COMPTE RENDU — {c['name']}"]
    p0, p1 = f["periode"]
    if p0:
        L.append(f"Période : {'le ' + _d(p0) if p0 == p1 else 'du ' + _d(p0) + ' au ' + _d(p1)}")
    if c.get("client"):
        L.append(f"Client : {c['client']}")
    L.append("")
    L.append("1. Avancement")
    ph = f["phases"]
    if f["n_photos"]:
        parts = ", ".join(f"{n} « {k} »" for k, n in ph.items())
        L.append(f"- {f['n_photos']} photo(s) prise(s) ({parts}).")
    if f["tags"]:
        L.append("- Éléments visibles sur les photos : " + ", ".join(f"{t} ({n})" for t, n in f["tags"]) + ".")
    for e in f["journal"]:
        bits = []
        if e.get("effectif"):
            bits.append(f"effectif : {e['effectif']}")
        if e.get("engins"):
            bits.append(f"engins : {e['engins']}")
        if e.get("livraisons"):
            bits.append(f"livraisons : {e['livraisons']}")
        if e.get("notes"):
            bits.append(e["notes"])
        if bits:
            L.append(f"- {_d(e['day'])} : " + " ; ".join(bits))
    for d, n in f["notes"]:
        L.append(f"- Note du {_d(d)} : {n}")
    for d, t in f["voice"]:
        L.append(f"- Note vocale du {_d(d)} : « {t} »")
    if f["meteo"]:
        L.append("")
        L.append("2. Météo")
        for d, m in f["meteo"]:
            bad = next((e for e in f["journal"] if e["day"] == d and e.get("intemperie")), None)
            L.append(f"- {_d(d)} : {m}" + (" — journée d'intempérie déclarée" if bad else ""))
    L.append("")
    L.append("3. Réserves")
    if not (f["new_reserves"] or f["lifted"] or f["open_reserves"]):
        L.append("- Aucune réserve.")
    for r in f["new_reserves"]:
        L.append(f"- Nouvelle réserve R{r['num']} : {r['title']}" + (f" ({r['location']})" if r["location"] else "")
                 + (f", à reprendre par {r['responsable']}" if r["responsable"] else "")
                 + (f" avant le {_d(r['due_date'])}" if r["due_date"] else "") + ".")
    for r in f["lifted"]:
        L.append(f"- Réserve R{r['num']} levée le {_d(r['lifted_date'])} : {r['title']}.")
    still = [r for r in f["open_reserves"] if r not in f["new_reserves"]]
    if still:
        L.append(f"- Restent ouvertes : " + ", ".join(f"R{r['num']} {r['title']}" for r in still) + ".")
    done, total = f["checklist"]
    if total:
        L.append("")
        L.append("4. Photos obligatoires")
        L.append(f"- {done} étape(s) photographiée(s) sur {total}.")
        if f["missing"]:
            L.append("- À photographier : " + ", ".join(f["missing"]) + ".")
    L.append("")
    L.append("Prochaines étapes : …")
    return "\n".join(L)


class LocalLLM:
    _inst = None
    _lock = threading.Lock()

    def __init__(self):
        self.llm = None
        self.error = None
        self.backend = None    # tests : objet avec .complete(prompt) -> str

    @classmethod
    def get(cls) -> "LocalLLM":
        with cls._lock:
            if cls._inst is None:
                cls._inst = LocalLLM()
            return cls._inst

    @staticmethod
    def installed() -> bool:
        import importlib.util
        return importlib.util.find_spec("llama_cpp") is not None

    @staticmethod
    def model_file(app_settings=None) -> Path | None:
        custom = (app_settings or {}).get("llm_model") if app_settings else None
        if custom and Path(custom).exists():
            return Path(custom)
        from . import perf
        _repo, fname, _ctx = perf.llm_choice(app_settings)
        p = models_dir() / "llm" / fname
        return p if p.exists() else None

    def download(self, app_settings=None) -> Path:
        from huggingface_hub import hf_hub_download  # type: ignore
        from . import perf
        repo, fname, _ctx = perf.llm_choice(app_settings)
        d = models_dir() / "llm"
        d.mkdir(parents=True, exist_ok=True)
        return Path(hf_hub_download(repo, fname, local_dir=str(d)))

    def load(self, app_settings=None) -> bool:
        if self.backend is not None or self.llm is not None:
            return True
        try:
            from llama_cpp import Llama  # type: ignore
            from . import perf
            mf = self.model_file(app_settings) or self.download(app_settings)
            self.llm = Llama(model_path=str(mf), n_ctx=perf.llm_choice(app_settings)[2], n_threads=None,
                             verbose=False)
            return True
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            return False

    def rewrite(self, brouillon: str, app_settings=None) -> str:
        prompt = PROMPT + brouillon
        if app_settings is not None and app_settings.get("redaction_engine") == "gemini":
            from . import gemini
            return gemini.complete(prompt, app_settings)
        if self.backend is not None:
            return self.backend.complete(prompt)
        if not self.load(app_settings):
            raise RuntimeError(self.error or "Modèle indisponible")
        out = self.llm.create_chat_completion(messages=[{"role": "user", "content": prompt}], temperature=0.2,
                                              max_tokens=1500)
        return out["choices"][0]["message"]["content"].strip()
