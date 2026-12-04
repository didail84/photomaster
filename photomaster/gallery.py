"""Galerie web autonome : un dossier (ou un .zip) à envoyer, qui s'ouvre dans n'importe quel
navigateur, sans Internet et sans compte. Idéal pour un client ou un maître d'ouvrage."""
from __future__ import annotations

import html
import json
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

from . import annotations, imaging
from .reports import stamp_image, stamp_text

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]

PAGE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
:root{{--bg:#f6f7f8;--fg:#1d1f23;--mut:#6b7078;--card:#fff;--acc:{color}}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16181b;--fg:#e8e8e8;--mut:#9aa0a8;--card:#22252a}}}}
*{{box-sizing:border-box}}body{{margin:0;font-family:-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--fg)}}
header{{padding:28px 20px 12px;max-width:1200px;margin:auto}}h1{{margin:0 0 4px;color:var(--acc);font-size:26px}}
.sub{{color:var(--mut)}}section{{max-width:1200px;margin:auto;padding:0 20px 10px}}h2{{font-size:17px;margin:22px 0 10px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px}}
figure{{margin:0;background:var(--card);border-radius:8px;overflow:hidden;cursor:zoom-in;box-shadow:0 1px 3px rgba(0,0,0,.12)}}
figure img{{width:100%;height:160px;object-fit:cover;display:block}}figcaption{{padding:6px 8px;font-size:12px;color:var(--mut)}}
#lb{{position:fixed;inset:0;background:rgba(0,0,0,.93);display:none;align-items:center;justify-content:center;flex-direction:column;z-index:9}}
#lb img{{max-width:96vw;max-height:84vh;object-fit:contain}}#lb .cap{{color:#ddd;padding:10px 16px;max-width:900px;text-align:center;font-size:14px}}
#lb button{{position:absolute;top:50%;background:rgba(255,255,255,.12);color:#fff;border:0;font-size:34px;width:54px;height:70px;cursor:pointer;border-radius:6px}}
#prev{{left:10px}}#next{{right:10px}}#close{{top:12px!important;right:12px;height:48px!important;font-size:26px!important}}
footer{{color:var(--mut);font-size:12px;text-align:center;padding:30px}}
</style></head><body>
<header><h1>{title}</h1><div class="sub">{subtitle}</div></header>
{sections}
<footer>{footer}</footer>
<div id="lb"><button id="close" aria-label="Fermer">✕</button><button id="prev" aria-label="Précédente">‹</button>
<img id="lbimg" alt=""><div class="cap" id="lbcap"></div><button id="next" aria-label="Suivante">›</button></div>
<script>
const P={data};let i=0;const lb=document.getElementById('lb'),im=document.getElementById('lbimg'),cp=document.getElementById('lbcap');
function show(k){{i=(k+P.length)%P.length;im.src=P[i].src;cp.innerHTML=P[i].cap;lb.style.display='flex';}}
document.querySelectorAll('figure').forEach(f=>f.onclick=()=>show(+f.dataset.i));
document.getElementById('close').onclick=()=>lb.style.display='none';
document.getElementById('prev').onclick=e=>{{e.stopPropagation();show(i-1)}};
document.getElementById('next').onclick=e=>{{e.stopPropagation();show(i+1)}};
lb.onclick=e=>{{if(e.target===lb)lb.style.display='none'}};
document.onkeydown=e=>{{if(lb.style.display!=='flex')return;if(e.key==='ArrowLeft')show(i-1);if(e.key==='ArrowRight')show(i+1);if(e.key==='Escape')lb.style.display='none'}};
</script></body></html>"""


def export_gallery(lib, ids, dest_dir, title: str, subtitle: str = "", group_by: str = "date",
                   stamp: bool = False, make_zip: bool = False, company: dict | None = None, anonymize: bool = False,
                   progress=lambda *a: None, cancel=lambda: False) -> Path:
    """group_by : date | phase | none."""
    dest = Path(dest_dir)
    if dest.exists() and any(dest.iterdir()):
        dest = dest / f"galerie_{datetime.now():%Y%m%d_%H%M%S}"
    (dest / "photos").mkdir(parents=True, exist_ok=True)
    (dest / "miniatures").mkdir(parents=True, exist_ok=True)
    db = lib.db
    rows = [db.photo(i) for i in ids]
    rows = [r for r in rows if r is not None]
    rows.sort(key=lambda r: r["taken_ts"] or 0)
    items, groups = [], {}
    for n, p in enumerate(rows):
        if cancel():
            break
        try:
            img = imaging.open_image(annotations.best_path(lib, p["id"]), max_side=1920)
        except Exception:
            continue
        chantier = db.scalar("SELECT name FROM chantiers WHERE id=?", (p["chantier_id"],)) if p["chantier_id"] else None
        if anonymize:
            from .privacy import anonymize as _anon
            img, _ = _anon(img)
        if stamp:
            img = stamp_image(img, stamp_text(p, chantier))
        name = f"{n + 1:04d}.jpg"
        img.save(dest / "photos" / name, "JPEG", quality=85)
        t = img.copy()
        t.thumbnail((480, 480))
        t.save(dest / "miniatures" / name, "JPEG", quality=80)
        cap_parts = []
        if p["taken_at"]:
            d = datetime.fromisoformat(p["taken_at"])
            cap_parts.append(f"{d.day} {MOIS[d.month - 1]} {d.year} à {d:%H:%M}")
        if p["phase"]:
            cap_parts.append(f"<b>{html.escape(p['phase'])}</b>")
        if p["note"]:
            cap_parts.append(html.escape(p["note"]))
        cap = " — ".join(cap_parts)
        if group_by == "phase":
            key = p["phase"] or "Autres photos"
        elif group_by == "date" and p["taken_at"]:
            d = datetime.fromisoformat(p["taken_at"])
            key = f"{d.day} {MOIS[d.month - 1]} {d.year}"
        else:
            key = ""
        groups.setdefault(key, []).append(len(items))
        items.append({"src": f"photos/{name}", "thumb": f"miniatures/{name}", "cap": cap,
                      "short": html.escape(p["phase"] or (datetime.fromisoformat(p["taken_at"]).strftime("%d/%m/%Y")
                                                          if p["taken_at"] else ""))})
        progress("Création de la galerie", n + 1, len(rows))
    sections = []
    for key, idxs in groups.items():
        figs = "".join(f'<figure data-i="{i}"><img loading="lazy" src="{items[i]["thumb"]}" alt="">'
                       f'<figcaption>{items[i]["short"]}</figcaption></figure>' for i in idxs)
        sections.append(f"<section>{f'<h2>{html.escape(key)}</h2>' if key else ''}<div class='grid'>{figs}</div></section>")
    comp = (company or {}).get("company_name") or ""
    footer = f"{len(items)} photo(s) · {html.escape(comp) + ' · ' if comp else ''}réalisé avec PhotoMaster le {datetime.now():%d/%m/%Y}"
    page = PAGE.format(title=html.escape(title), subtitle=html.escape(subtitle), sections="".join(sections),
                       footer=footer, color=(company or {}).get("report_color") or "#2e7d5b",
                       data=json.dumps([{"src": x["src"], "cap": x["cap"]} for x in items], ensure_ascii=False))
    (dest / "index.html").write_text(page, encoding="utf-8")
    (dest / "OUVRIR_index.html.txt").write_text(
        "Double-cliquez sur index.html pour ouvrir la galerie dans votre navigateur.\n", encoding="utf-8")
    if make_zip:
        zp = dest.with_suffix(".zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in dest.rglob("*"):
                if f.is_file():
                    z.write(f, Path(dest.name) / f.relative_to(dest))
        shutil.rmtree(dest, ignore_errors=True)
        return zp
    return dest
