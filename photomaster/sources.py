"""Provenance des photos : appareil photo, téléphone, WhatsApp, autres messageries, captures d'écran,
téléchargements, réseaux sociaux, scanner, drone, photo retouchée…

La provenance est déduite du nom du fichier, du dossier, des métadonnées EXIF (marque, modèle,
logiciel) et de l'absence de métadonnées (les messageries les effacent).
"""
from __future__ import annotations

import re
from pathlib import Path

SOURCES = {
    "appareil": ("📷", "Appareil photo"),
    "telephone": ("📱", "Téléphone"),
    "whatsapp": ("🟢", "WhatsApp"),
    "messagerie": ("💬", "Autre messagerie (Signal, Telegram, Messenger…)"),
    "mail": ("✉️", "Pièce jointe e-mail"),
    "reseau": ("🌐", "Réseau social (Facebook, Instagram…)"),
    "capture": ("🖥️", "Capture d'écran"),
    "telechargement": ("⬇️", "Téléchargement / Internet"),
    "scan": ("🖨️", "Scanner"),
    "drone": ("🚁", "Drone"),
    "retouche": ("🎨", "Photo retouchée / exportée"),
    "video": ("🎬", "Vidéo"),
    "inconnue": ("❔", "Provenance inconnue"),
}

PHONE_MAKES = ("apple", "samsung", "huawei", "xiaomi", "oneplus", "google", "oppo", "honor", "motorola", "sony mobile",
               "nokia", "hmd global", "realme", "vivo", "fairphone", "asus", "nothing", "crosscall", "lg electronics",
               "redmi", "poco", "wiko", "zte")
CAMERA_MAKES = ("canon", "nikon", "sony", "fujifilm", "olympus", "om digital", "panasonic", "pentax", "ricoh", "leica",
                "sigma", "gopro", "insta360", "kodak", "hasselblad", "casio", "minolta", "konica")
SCANNER_HINTS = ("scan", "epson", "brother", "hp scanjet", "canoscan", "fujitsu", "xerox")
EDIT_SOFTWARE = ("photoshop", "lightroom", "snapseed", "gimp", "affinity", "darktable", "luminar", "picsart",
                 "facetune", "vsco", "canva", "capture one", "paint.net", "photos 1", "pixelmator", "polarr")

RX = [
    ("whatsapp", re.compile(r"(^IMG-\d{8}-WA\d{3,5})|(^VID-\d{8}-WA\d{3,5})|(^PTT-\d{8}-WA)|whatsapp", re.I)),
    ("messagerie", re.compile(r"(^signal-\d{4}-\d{2}-\d{2})|(^photo_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})|"
                              r"(telegram)|(^received_\d{6,})|(messenger)|(^image\d{0,3}\.(jpe?g|png)$)|(viber)|(^snapchat)", re.I)),
    ("reseau", re.compile(r"(^FB_IMG_\d+)|(^IMG_\d{8}_\d{6}_\d{3}\.(jpe?g)$)|instagram|(^\d{8}_\d{6}_n\.)|"
                          r"(^\d{9,}_\d{9,}_\d{9,}_[no]\.)|pinterest|twitter|(^tumblr_)", re.I)),
    ("capture", re.compile(r"(screenshot)|(capture d.?(é|e)cran)|(^Screen ?Shot)|(^Capture)|(^Schermata)|"
                           r"(^Bildschirmfoto)|(^Screenshot_\d)|(^Scr\d)", re.I)),
]
FOLDER_RX = [
    ("whatsapp", re.compile(r"whatsapp", re.I)),
    ("messagerie", re.compile(r"(telegram)|(signal)|(messenger)|(viber)", re.I)),
    ("mail", re.compile(r"(outlook)|(thunderbird)|(attachments?)|(pi[eè]ces? jointes?)|(mail)", re.I)),
    ("capture", re.compile(r"(screenshots?)|(captures? d.?(é|e)cran)", re.I)),
    ("telechargement", re.compile(r"(downloads?)|(t[ée]l[ée]chargements?)", re.I)),
    ("reseau", re.compile(r"(facebook)|(instagram)", re.I)),
    ("scan", re.compile(r"(scans?)|(numeris)", re.I)),
]


def detect(path: str, make: str | None, model: str | None, software: str | None, has_exif_date: bool,
           is_video: bool = False, is_drone: bool = False, width: int | None = None, height: int | None = None) -> str:
    """Renvoie une clé de SOURCES."""
    p = Path(path)
    name = p.name
    folder = str(p.parent)
    mk = (make or "").strip().lower()
    sw = (software or "").strip().lower()
    if is_drone or mk in ("dji", "parrot", "autel robotics", "skydio"):
        return "drone"
    for key, rx in RX:
        if rx.search(name):
            return key
    for key, rx in FOLDER_RX:
        if rx.search(folder):
            # un dossier « Téléchargements » peut contenir des photos d'appareil intactes
            if key == "telechargement" and mk:
                break
            return key
    if sw and any(s in sw for s in EDIT_SOFTWARE):
        return "retouche"
    if mk:
        if any(mk.startswith(s) for s in PHONE_MAKES) or "iphone" in (model or "").lower():
            return "telephone"
        if any(mk.startswith(s) for s in CAMERA_MAKES):
            return "appareil"
        if any(s in mk for s in SCANNER_HINTS) or any(s in sw for s in SCANNER_HINTS):
            return "scan"
        return "appareil"
    if is_video:
        return "video"
    if p.suffix.lower() == ".png" and not has_exif_date:
        return "capture"
    if not has_exif_date:
        # pas de métadonnées : photo reçue par une messagerie ou téléchargée
        if width and height and max(width, height) in (1600, 1280, 2048, 2560, 1080, 960, 1024):
            return "messagerie"
        return "inconnue"
    return "inconnue"


def label(key: str | None) -> str:
    ic, lab = SOURCES.get(key or "inconnue", SOURCES["inconnue"])
    return f"{ic} {lab}"


def is_original(key: str | None) -> bool:
    """Sources qui donnent en général le fichier d'origine (pleine qualité, métadonnées complètes)."""
    return key in ("appareil", "telephone", "drone")


SOURCE_RANK = {"appareil": 0, "drone": 0, "telephone": 1, "scan": 2, "retouche": 3, "telechargement": 4, "mail": 4,
               "inconnue": 5, "video": 5, "messagerie": 6, "whatsapp": 6, "reseau": 7, "capture": 8}


def backfill(lib) -> int:
    """Calcule la provenance des photos importées avec une version précédente."""
    from PIL import Image
    db = lib.db
    rows = db.q("""SELECT id, path, camera_make, camera_model, date_source, media_type, is_drone, width, height
                   FROM photos WHERE source IS NULL AND stage>=1 AND missing=0""")
    for r in rows:
        sw = None
        if r["media_type"] != "video":
            try:
                with Image.open(r["path"]) as im:
                    sw = (str(im.getexif().get(305) or "").strip().strip("\x00")[:80] or None)
            except Exception:
                pass
        src = detect(r["path"], r["camera_make"], r["camera_model"], sw, r["date_source"] == "exif",
                     r["media_type"] == "video", bool(r["is_drone"]), r["width"], r["height"])
        db.update_photo(r["id"], commit=False, source=src, software=sw)
    db.commit()
    return len(rows)
