"""Métadonnées XMP : étiquettes, note, personnes, lieu écrits dans les fichiers.

Deux modes :
  - « sidecar » (recommandé) : fichier annexe .xmp à côté de la photo, l'original n'est pas touché.
    RAW → IMG_0001.xmp (Lightroom, Bridge)  ·  autres → IMG_0001.jpg.xmp (digiKam, darktable)
  - « embed » : XMP intégré dans les JPEG (lu par l'Explorateur Windows, le Finder, Lightroom…).
    Le contenu de l'image n'est pas recompressé ; seul le bloc de métadonnées est remplacé.
    Si le fichier contient déjà un XMP d'un autre logiciel (drone, Lightroom…), on écrit un
    fichier annexe à la place pour ne rien perdre.

Lecture : à l'import, les mots-clés, la note (★) et la description déjà présents (Lightroom,
digiKam, Windows…) sont repris dans PhotoMaster.
"""
from __future__ import annotations

import html
import os
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from .config import RAW_EXTENSIONS
from .media import read_xmp_packet

TOOLKIT = "PhotoMaster"
XMP_HEADER = b"http://ns.adobe.com/xap/1.0/\x00"


# ----------------------------------------------------------------------------- construction
def _gps(v: float, pos: str, neg: str) -> str:
    ref = pos if v >= 0 else neg
    v = abs(v)
    d = int(v)
    m = (v - d) * 60
    return f"{d},{m:.6f}{ref}"


def build_packet(info: dict) -> str:
    """info : tags, hierarchy, persons (nom, x, y, w, h), rating, description, title, city, state,
    country, lat, lon, width, height."""
    attrs = [f'xmp:CreatorTool="{TOOLKIT}"']
    if info.get("rating"):
        attrs.append(f'xmp:Rating="{int(info["rating"])}"')
    for k, tag in (("city", "photoshop:City"), ("state", "photoshop:State"), ("country", "photoshop:Country"),
                   ("title", "photoshop:Headline")):
        if info.get(k):
            attrs.append(f"{tag}={quoteattr(str(info[k]))}")
    if info.get("lat") is not None and info.get("write_gps"):
        attrs.append(f'exif:GPSLatitude="{_gps(info["lat"], "N", "S")}"')
        attrs.append(f'exif:GPSLongitude="{_gps(info["lon"], "E", "W")}"')
    body = []
    subjects = list(dict.fromkeys((info.get("tags") or []) + [p[0] for p in info.get("persons") or []]))
    if subjects:
        body.append("<dc:subject><rdf:Bag>" + "".join(f"<rdf:li>{escape(s)}</rdf:li>" for s in subjects)
                    + "</rdf:Bag></dc:subject>")
    hier = list(dict.fromkeys((info.get("hierarchy") or []) + [f"Personnes|{p[0]}" for p in info.get("persons") or []]))
    if hier:
        body.append("<lr:hierarchicalSubject><rdf:Bag>" + "".join(f"<rdf:li>{escape(h)}</rdf:li>" for h in hier)
                    + "</rdf:Bag></lr:hierarchicalSubject>")
    if info.get("description"):
        body.append('<dc:description><rdf:Alt><rdf:li xml:lang="x-default">' + escape(info["description"])
                    + "</rdf:li></rdf:Alt></dc:description>")
    persons = [p for p in info.get("persons") or [] if p[0]]
    if persons and info.get("width") and info.get("height"):
        items = []
        for name, x, y, w, h in persons:
            items.append(
                '<rdf:li><rdf:Description mwg-rs:Type="Face" mwg-rs:Name=' + quoteattr(name) + '>'
                f'<mwg-rs:Area stArea:x="{x + w / 2:.4f}" stArea:y="{y + h / 2:.4f}" stArea:w="{w:.4f}" '
                f'stArea:h="{h:.4f}" stArea:unit="normalized"/></rdf:Description></rdf:li>')
        body.append('<mwg-rs:Regions rdf:parseType="Resource">'
                    f'<mwg-rs:AppliedToDimensions stDim:w="{info["width"]}" stDim:h="{info["height"]}" stDim:unit="pixel"/>'
                    '<mwg-rs:RegionList><rdf:Bag>' + "".join(items) + '</rdf:Bag></mwg-rs:RegionList></mwg-rs:Regions>')
    return (
        '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        f'<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="{TOOLKIT}">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '  <rdf:Description rdf:about=""\n'
        '    xmlns:dc="http://purl.org/dc/elements/1.1/"\n'
        '    xmlns:xmp="http://ns.adobe.com/xap/1.0/"\n'
        '    xmlns:lr="http://ns.adobe.com/lightroom/1.0/"\n'
        '    xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/"\n'
        '    xmlns:exif="http://ns.adobe.com/exif/1.0/"\n'
        '    xmlns:mwg-rs="http://www.metadataworkinggroup.com/schemas/regions/"\n'
        '    xmlns:stArea="http://ns.adobe.com/xmp/sType/Area#"\n'
        '    xmlns:stDim="http://ns.adobe.com/xap/1.0/sType/Dimensions#"\n'
        '    ' + "\n    ".join(attrs) + '>\n   '
        + "\n   ".join(body) +
        '\n  </rdf:Description>\n </rdf:RDF>\n</x:xmpmeta>\n'
        + " " * 400 + '\n<?xpacket end="w"?>'
    )


def photo_info(lib, pid: int) -> dict:
    db = lib.db
    p = db.photo(pid)
    tags = db.photo_tags(pid)
    persons = [(r["name"], r["x"], r["y"], r["w"], r["h"]) for r in db.q(
        """SELECT pe.name, f.x, f.y, f.w, f.h FROM faces f JOIN persons pe ON pe.id=f.person_id
           WHERE f.photo_id=? AND f.ignored=0 AND pe.name IS NOT NULL AND pe.hidden=0""", (pid,))]
    chantier = db.scalar("SELECT name FROM chantiers WHERE id=?", (p["chantier_id"],)) if p["chantier_id"] else None
    desc = " — ".join(x for x in (p["phase"], p["note"]) if x) or None
    hier = [f"{t['category']}|{t['name']}" if t["category"] else t["name"] for t in tags]
    if chantier:
        hier.append(f"Chantiers|{chantier}")
    return {
        "tags": [t["name"] for t in tags] + ([chantier] if chantier else []),
        "hierarchy": hier, "persons": persons, "rating": p["rating"], "description": desc,
        "title": chantier, "city": p["place_poi"] or p["place_city"], "state": p["place_dept"],
        "country": p["place_country"], "lat": p["lat"], "lon": p["lon"],
        "write_gps": p["geo_source"] in ("gpx", "voisine", "manuel"),
        "width": p["width"], "height": p["height"],
    }


# ----------------------------------------------------------------------------- écriture
def sidecar_path(path: str | Path) -> Path:
    path = Path(path)
    if path.suffix.lower() in RAW_EXTENSIONS:
        return path.with_suffix(".xmp")
    return path.with_name(path.name + ".xmp")


def write_sidecar(path: str | Path, packet: str) -> Path:
    sc = sidecar_path(path)
    if sc.exists():
        old = sc.read_text(encoding="utf-8", errors="replace")
        if TOOLKIT not in old:
            raise PermissionError(f"{sc.name} appartient à un autre logiciel : non modifié")
    tmp = sc.with_name(sc.name + ".tmp")
    tmp.write_text(packet, encoding="utf-8")
    os.replace(tmp, sc)
    return sc


def _jpeg_segments(data: bytes):
    """[(marqueur, début, fin)] des segments avant les données d'image (SOS)."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("pas un JPEG")
    pos, segs = 2, []
    while pos < len(data):
        if data[pos] != 0xFF:
            raise ValueError("JPEG inattendu")
        marker = data[pos + 1]
        if marker == 0xDA:          # début des données image
            segs.append((marker, pos, None))
            break
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        length = int.from_bytes(data[pos + 2:pos + 4], "big")
        segs.append((marker, pos, pos + 2 + length))
        pos += 2 + length
    return segs


def embed_jpeg(path: str | Path, packet: str) -> bool:
    """Remplace / ajoute le bloc XMP d'un JPEG sans toucher à l'image. False si XMP étranger."""
    path = Path(path)
    data = path.read_bytes()
    segs = _jpeg_segments(data)
    payload = XMP_HEADER + packet.encode("utf-8")
    if len(payload) > 65533:
        raise ValueError("métadonnées trop volumineuses pour le JPEG")
    new_seg = b"\xff\xe1" + (len(payload) + 2).to_bytes(2, "big") + payload
    kept = []            # segments conservés (hors ancien XMP PhotoMaster)
    tail = b""
    for marker, a, b in segs:
        if b is None:
            tail = data[a:]
            break
        seg = data[a:b]
        if marker == 0xE1 and seg[4:4 + len(XMP_HEADER)] == XMP_HEADER:
            if TOOLKIT.encode() not in seg:
                return False    # XMP d'un autre logiciel (drone, Lightroom…) : on n'y touche pas
            continue
        kept.append((marker, seg))
    # insertion après APP0 (JFIF) et APP1 (EXIF) de tête
    idx = 0
    while idx < len(kept) and kept[idx][0] in (0xE0, 0xE1):
        idx += 1
    parts = [seg for _, seg in kept[:idx]] + [new_seg] + [seg for _, seg in kept[idx:]]
    out = b"\xff\xd8" + b"".join(parts) + tail
    st = path.stat()
    tmp = path.with_name(path.name + ".pmtmp")
    tmp.write_bytes(out)
    os.replace(tmp, path)
    os.utime(path, (st.st_atime, st.st_mtime))    # on garde la date du fichier
    return True


def write_for_photo(lib, pid: int, mode: str) -> str:
    """Écrit les métadonnées d'une photo. Renvoie 'sidecar', 'embed' ou lève une erreur."""
    import time
    from .imaging import file_md5
    p = lib.db.photo(pid)
    packet = build_packet(photo_info(lib, pid))
    done = None
    if mode == "embed" and p["ext"] in (".jpg", ".jpeg", ".jpe"):
        if embed_jpeg(p["path"], packet):
            st = Path(p["path"]).stat()
            lib.db.update_photo(pid, size=st.st_size, mtime=st.st_mtime, md5=file_md5(p["path"]),
                                xmp_written=time.time())
            done = "embed"
    if done is None:
        write_sidecar(p["path"], packet)
        lib.db.update_photo(pid, xmp_written=time.time())
        done = "sidecar"
    return done


def write_many(lib, ids, mode: str, progress=lambda *a: None, cancel=lambda: False) -> dict:
    res = {"embed": 0, "sidecar": 0, "errors": []}
    for i, pid in enumerate(ids):
        if cancel():
            break
        try:
            res[write_for_photo(lib, pid, mode)] += 1
        except Exception as e:
            p = lib.db.photo(pid)
            res["errors"].append(f"{p['filename'] if p else pid} : {e}")
        progress("Écriture des métadonnées", i + 1, len(ids))
    return res


# ----------------------------------------------------------------------------- lecture
def _bag(xmp: str, tag: str) -> list[str]:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", xmp, re.S)
    if not m:
        return []
    return [html.unescape(x.strip()) for x in re.findall(r"<rdf:li[^>]*>(.*?)</rdf:li>", m.group(1), re.S) if x.strip()]


def read_existing(path: str | Path) -> dict | None:
    """Mots-clés, note et description déjà écrits par un autre logiciel (ou par PhotoMaster)."""
    packets = []
    for sc in (sidecar_path(path), Path(str(path) + ".xmp"), Path(path).with_suffix(".xmp")):
        if sc.exists():
            try:
                packets.append(sc.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    emb = read_xmp_packet(path)
    if emb:
        packets.append(emb)
    if not packets:
        return None
    tags, rating, desc = [], 0, None
    for x in packets:
        tags += _bag(x, "dc:subject")
        tags += [h.split("|")[-1] for h in _bag(x, "lr:hierarchicalSubject")]
        m = re.search(r'xmp:Rating\s*=\s*"(-?\d)"', x) or re.search(r"<xmp:Rating>(-?\d)</xmp:Rating>", x)
        if m:
            rating = max(rating, int(m.group(1)))
        d = _bag(x, "dc:description")
        if d and not desc:
            desc = d[0]
    tags = [t for t in dict.fromkeys(tags) if t and len(t) < 80]
    return {"tags": tags, "rating": max(0, min(5, rating)), "description": desc}
