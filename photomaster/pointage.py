"""Import du pointage des heures (formulaire Google, appli Pointage chantier, Excel ou CSV).

Colonnes reconnues (en-têtes en français, dans n'importe quel ordre) :
    date / jour / horodateur          → jour travaillé
    chantier / affaire / nom du chantier / lieu
    salarié / nom / ouvrier / compagnon / prénom (et nom) / personne
    heures / nb heures / durée / temps   (7,5 · 7.5 · 7h30 · 07:30)
    activité / tâche / travaux / commentaire  (facultatif)

Chaque ligne est rattachée au chantier dont le nom (ou la référence) correspond. Une même ligne
importée deux fois n'est comptée qu'une fois. Le journal de chantier reçoit l'effectif du jour
(« 3 pers. : Paul, Marc, Léo · 22,5 h ») quand la case « Effectif » est vide ou déjà remplie par le pointage.
"""
from __future__ import annotations

import csv
import hashlib
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

DATE_KEYS = ("date", "jour", "date du jour", "date de travail", "date travaillee", "horodateur", "horodatage")
CH_KEYS = ("chantier", "nom du chantier", "affaire", "nom de l affaire", "lieu", "site", "projet", "reference")
WHO_KEYS = ("salarie", "nom", "nom et prenom", "prenom et nom", "ouvrier", "compagnon", "personne", "employe",
            "intervenant", "prenom")
H_KEYS = ("heures", "nb heures", "nombre d heures", "nombre heures", "duree", "temps", "heures travaillees", "total")
ACT_KEYS = ("activite", "tache", "travaux", "travaux realises", "commentaire", "observations", "description")
AUTO_MARK = "pers. :"


def _n(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def _col(headers: list[str], keys) -> int | None:
    hn = [_n(h) for h in headers]
    for k in keys:                 # correspondance exacte d'abord
        if k in hn:
            return hn.index(k)
    for k in keys:                 # puis « contient » (ex. « Nom du salarié »)
        for i, h in enumerate(hn):
            if k in h:
                return i
    return None


def parse_hours(v) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v) * 24 if 0 < float(v) < 1 else float(v)     # Excel : 0,3125 = 7 h 30
    if isinstance(v, timedelta):
        return v.total_seconds() / 3600
    if hasattr(v, "hour") and hasattr(v, "minute") and not isinstance(v, datetime):
        return v.hour + v.minute / 60
    s = str(v).strip().lower().replace(" ", "")
    m = re.match(r"^(\d{1,2})[h:](\d{1,2})?(?:min)?$", s)
    if m:
        return int(m.group(1)) + int(m.group(2) or 0) / 60
    try:
        return float(s.replace(",", ".").rstrip("h"))
    except ValueError:
        return None


def parse_day(v) -> str | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (int, float)) and 20000 < v < 80000:       # date Excel
        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
    s = str(v).strip()
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
                "%Y-%m-%dT%H:%M:%S", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:len(datetime.now().strftime(fmt))] if "%H" not in fmt else s, fmt
                                     ).date().isoformat()
        except ValueError:
            continue
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    return None


def read_rows(path) -> list[list]:
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        best = []
        for ws in wb.worksheets:              # la feuille qui ressemble le plus à un pointage
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            rows = [r for r in rows if any(c not in (None, "") for c in r)]
            if rows and _col([str(c or "") for c in rows[0]], H_KEYS) is not None and len(rows) > len(best):
                best = rows
        return best
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
    return [r for r in csv.reader(text.splitlines(), dialect=dialect) if any(c.strip() for c in r)]


def match_chantier(chantiers: list[dict], name: str) -> int | None:
    n = _n(name)
    if not n:
        return None
    for c in chantiers:
        if n in (_n(c["name"]), _n(c.get("reference"))):
            return c["id"]
    cands = [c for c in chantiers if n in _n(c["name"]) or _n(c["name"]) in n
             or (c.get("reference") and _n(c["reference"]) in n)]
    if len(cands) == 1:
        return cands[0]["id"]
    words = set(n.split()) - {"chantier", "de", "du", "la", "le", "les", "des"}
    best, score = None, 0
    for c in chantiers:
        cw = set(_n(c["name"]).split()) | set(_n(c.get("city")).split())
        s = len(words & cw)
        if s > score:
            best, score = c["id"], s
    return best if score >= 1 else None


def import_file(lib, path, default_chantier: int | None = None) -> dict:
    rows = read_rows(path)
    if not rows:
        raise ValueError("Fichier vide ou illisible.")
    head = [str(c or "") for c in rows[0]]
    ci = {k: _col(head, keys) for k, keys in (("date", DATE_KEYS), ("ch", CH_KEYS), ("who", WHO_KEYS),
                                              ("h", H_KEYS), ("act", ACT_KEYS))}
    # « Nom » et « Prénom » séparés : on les réunit
    hn = [_n(h) for h in head]
    i_nom = hn.index("nom") if "nom" in hn else None
    i_pre = hn.index("prenom") if "prenom" in hn else None
    if ci["h"] is None or ci["date"] is None:
        raise ValueError("Colonnes « Date » et « Heures » introuvables. En-têtes lus : " + ", ".join(head))
    if ci["ch"] is None and default_chantier is None:
        raise ValueError("Colonne « Chantier » introuvable : choisissez le chantier avant d'importer.")
    db = lib.db
    chantiers = [dict(r) for r in db.q("SELECT id, name, reference, city FROM chantiers")]
    added = dup = bad = 0
    unknown: dict[str, int] = {}
    touched: set[tuple[int, str]] = set()
    for r in rows[1:]:
        g = lambda i: (r[i] if i is not None and i < len(r) else None)  # noqa: E731
        day = parse_day(g(ci["date"]))
        hours = parse_hours(g(ci["h"]))
        if not day or hours is None:
            bad += 1
            continue
        if i_nom is not None and i_pre is not None:
            who = f"{g(i_pre) or ''} {g(i_nom) or ''}".strip()
        else:
            who = str(g(ci["who"]) or "").strip()
        ch_name = str(g(ci["ch"]) or "").strip() if ci["ch"] is not None else ""
        cid = match_chantier(chantiers, ch_name) if ch_name else default_chantier
        if cid is None:
            unknown[ch_name] = unknown.get(ch_name, 0) + 1
            continue
        act = str(g(ci["act"]) or "").strip()
        key = hashlib.sha1(f"{cid}|{day}|{_n(who)}|{hours:.2f}|{_n(act)}".encode()).hexdigest()
        if db.scalar("SELECT id FROM pointage WHERE import_key=?", (key,)):
            dup += 1
            continue
        db.x("""INSERT INTO pointage(chantier_id, day, salarie, heures, activite, import_key, imported_at)
                VALUES(?,?,?,?,?,?,?)""", (cid, day, who, round(hours, 2), act, key, time.time()))
        added += 1
        touched.add((cid, day))
    journal_n = sync_journal(lib, touched)
    return {"lignes": added, "doublons": dup, "illisibles": bad, "chantiers_inconnus": unknown,
            "jours": len(touched), "journal": journal_n}


def fmt_h(h: float) -> str:
    return (f"{h:.1f}".rstrip("0").rstrip(".")).replace(".", ",")


def summary(lib, cid: int, day: str) -> str:
    rows = lib.db.q("SELECT salarie, SUM(heures) AS h FROM pointage WHERE chantier_id=? AND day=? GROUP BY salarie "
                    "ORDER BY MIN(id)",
                    (cid, day))
    if not rows:
        return ""
    names = [r["salarie"] for r in rows if r["salarie"]]
    total = sum(r["h"] or 0 for r in rows)
    first = [n.split()[0] for n in names]
    return f"{len(rows)} {AUTO_MARK} {', '.join(first)} · {fmt_h(total)} h"


def sync_journal(lib, touched) -> int:
    from . import journal
    n = 0
    for cid, day in touched:
        e = journal.entry(lib, cid, day)
        cur = (e.get("effectif") or "").strip()
        if not cur or AUTO_MARK in cur:
            journal.save_entry(lib, cid, day, effectif=summary(lib, cid, day))
            n += 1
    return n


def totals(lib, cid: int) -> dict:
    db = lib.db
    return {"heures": db.scalar("SELECT COALESCE(SUM(heures),0) FROM pointage WHERE chantier_id=?", (cid,)) or 0,
            "jours": db.scalar("SELECT COUNT(DISTINCT day) FROM pointage WHERE chantier_id=?", (cid,)) or 0,
            "personnes": db.scalar("SELECT COUNT(DISTINCT salarie) FROM pointage WHERE chantier_id=?", (cid,)) or 0}
