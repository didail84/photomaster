"""Échantillons V3 : copies WhatsApp / Telegram / capture d'écran, photo retouchée, panorama 360°, mémo vocal."""
from __future__ import annotations

import math
import struct
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

from make_samples import save_with_exif, scene


def add_v3(out: Path):
    ch = out / "Chantiers" / "Bedoin_bassin"
    # copie WhatsApp de chantier_2.jpg : réduite, recompressée, sans EXIF
    src = Image.open(ch / "chantier_2.jpg").convert("RGB")
    wa = out / "WhatsApp Images"
    wa.mkdir(parents=True, exist_ok=True)
    s = src.copy()
    s.thumbnail((1600, 1600))
    s.save(wa / "IMG-20250604-WA0007.jpg", quality=70)
    # copie Telegram d'une photo de famille
    fam = Image.open(out / "Famille" / "2024" / "IMG_0005.jpg").convert("RGB")
    tg = out / "Telegram Desktop"
    tg.mkdir(parents=True, exist_ok=True)
    f2 = fam.copy()
    f2.thumbnail((1280, 1280))
    f2.save(tg / "photo_2024-09-10_08-12-33.jpg", quality=75)
    # capture d'écran
    scene(900, 1170, 2532).save(out / "Famille" / "Screenshot_20250102-101500.png")
    # photo retouchée (logiciel EXIF)
    im = scene(901)
    ex = Image.Exif()
    ex[271] = "Canon"
    ex[272] = "EOS 90D"
    ex[305] = "Adobe Lightroom Classic 13.1"
    ex.get_ifd(0x8769)[36867] = "2025:06:08 10:00:00"
    im.save(out / "Famille" / "export_lightroom.jpg", quality=92, exif=ex.tobytes())
    # panorama 360° (équirectangulaire 2:1 + XMP GPano)
    w, h = 4000, 2000
    x = np.linspace(0, 1, w)[None, :, None]
    y = np.linspace(0, 1, h)[:, None, None]
    arr = np.concatenate([np.broadcast_to(120 + 100 * np.sin(x * 12), (h, w, 1)),
                          np.broadcast_to(140 + 80 * y, (h, w, 1)),
                          np.broadcast_to(200 - 60 * x, (h, w, 1))], axis=2).astype(np.uint8)
    pano = ch / "pano_bassin.jpg"
    save_with_exif(Image.fromarray(arr), pano, datetime(2025, 6, 9, 12, 0), (44.1243, 5.1804), model="iPhone 15")
    xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
           b'<rdf:Description xmlns:GPano="http://ns.google.com/photos/1.0/panorama/" '
           b'GPano:ProjectionType="equirectangular"/></rdf:RDF></x:xmpmeta>')
    data = pano.read_bytes()
    seg = b"\xff\xe1" + (len(xmp) + 29 + 2).to_bytes(2, "big") + b"http://ns.adobe.com/xap/1.0/\x00" + xmp
    pano.write_bytes(data[:2] + seg + data[2:])
    # mémo vocal (2 s de bip) enregistré 1 min après chantier_3 (05/06/2025 09:30)
    mem = ch / "Enregistrement 2025-06-05 09.31.00.wav"
    with wave.open(str(mem), "w") as wv:
        wv.setnchannels(1)
        wv.setsampwidth(2)
        wv.setframerate(16000)
        wv.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 16000)))
                                for i in range(32000)))
    return out
