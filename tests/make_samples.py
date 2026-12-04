"""Génère un jeu de photos de test (EXIF, GPS, doublons, floues, sombres, visages)."""
from __future__ import annotations

import random
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def _rat(x):
    from fractions import Fraction
    return Fraction(int(round(x * 10000)), 10000)


def _dms(v):
    v = abs(v)
    d = int(v)
    m = int((v - d) * 60)
    s = (v - d - m / 60) * 3600
    return (_rat(d), _rat(m), _rat(s))


def save_with_exif(img, path, when=None, gps=None, model="TestCam X1"):
    ex = Image.Exif()
    ex[271] = "PhotoMasterTest"
    ex[272] = model
    if when:
        ex[306] = when.strftime("%Y:%m:%d %H:%M:%S")
        ex.get_ifd(0x8769)[36867] = when.strftime("%Y:%m:%d %H:%M:%S")
    if gps:
        lat, lon = gps
        g = ex.get_ifd(0x8825)
        g[1] = "N" if lat >= 0 else "S"
        g[2] = _dms(lat)
        g[3] = "E" if lon >= 0 else "W"
        g[4] = _dms(lon)
    img.save(path, "JPEG", quality=92, exif=ex.tobytes())


def scene(seed, w=1200, h=800, kind="mix"):
    rnd = random.Random(seed)
    base = [(120, 170, 90), (70, 110, 180), (180, 140, 90), (200, 200, 210), (60, 120, 60)][seed % 5]
    img = Image.new("RGB", (w, h), base)
    d = ImageDraw.Draw(img)
    for _ in range(40):
        x0, y0 = rnd.randint(0, w), rnd.randint(0, h)
        x1, y1 = x0 + rnd.randint(20, 300), y0 + rnd.randint(20, 300)
        col = tuple(rnd.randint(0, 255) for _ in range(3))
        (d.rectangle if rnd.random() < .5 else d.ellipse)((x0, y0, x1, y1), fill=col, outline=(0, 0, 0))
    for _ in range(20):
        d.line([(rnd.randint(0, w), rnd.randint(0, h)) for _ in range(2)], fill=(20, 20, 20), width=3)
    return img


def main(out: Path):
    if out.exists():
        shutil.rmtree(out)
    (out / "Famille" / "2024").mkdir(parents=True)
    (out / "Chantiers" / "Bedoin_bassin").mkdir(parents=True)
    t0 = datetime(2024, 7, 14, 10, 0)
    ventoux = (44.1742, 5.2786)
    bedoin = (44.1243, 5.1804)
    paths = []
    for i in range(24):
        img = scene(i)
        gps = None
        folder = out / "Famille" / "2024"
        if i % 3 == 0:
            gps = ventoux
        elif i % 3 == 1:
            gps = (48.8566 + i * 0.001, 2.3522)
        when = t0 + timedelta(days=i * 11, hours=i)
        p = folder / f"IMG_{i:04d}.jpg"
        save_with_exif(img, p, when, gps)
        paths.append(p)
    # chantier : GPS proche de Bédoin, juin 2025
    for i in range(8):
        img = scene(100 + i)
        p = out / "Chantiers" / "Bedoin_bassin" / f"chantier_{i}.jpg"
        save_with_exif(img, p, datetime(2025, 6, 2 + i, 9, 30), (bedoin[0] + 0.0004 * i, bedoin[1]), model="iPhone 15")
    # doublon exact
    shutil.copy(paths[0], out / "Famille" / "copie_IMG_0000.jpg")
    # quasi-doublon : redimensionné + recompressé
    im = Image.open(paths[1])
    im.resize((800, 533)).save(out / "Famille" / "IMG_0001_petit.jpg", quality=70)
    # floue
    im = Image.open(paths[2]).filter(ImageFilter.GaussianBlur(12))
    save_with_exif(im, out / "Famille" / "floue.jpg", t0)
    # sombre
    arr = (np.asarray(Image.open(paths[3])).astype(np.float32) * 0.12).astype(np.uint8)
    save_with_exif(Image.fromarray(arr), out / "Famille" / "sombre.jpg", t0)
    # visages (astronaute scikit-image) : plusieurs variantes
    try:
        from skimage import data
        a = Image.fromarray(data.astronaut())
        for k, (sz, flip) in enumerate([(512, False), (700, True), (900, False)]):
            b = a.resize((sz, sz))
            if flip:
                b = b.transpose(Image.FLIP_LEFT_RIGHT)
            canvas = scene(200 + k, 1400, 1000)
            canvas.paste(b, (100 + k * 50, 50))
            save_with_exif(canvas, out / "Famille" / f"portrait_{k}.jpg", datetime(2023, 12, 24 + k, 18))
    except Exception as e:
        print("pas de visages de test :", e)
    # PNG + nom de fichier daté sans EXIF
    scene(300).save(out / "Famille" / "WhatsApp Image 2022-05-14 at 12.30.45.png")
    print("échantillons créés dans", out)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "samples"))
