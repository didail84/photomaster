"""Échantillons supplémentaires pour la V2 : vidéo, drone, document, rafale, GPX, plan PDF."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from make_samples import save_with_exif, scene
from photomaster.annotations import font

BEDOIN = (44.1243, 5.1804)


def add_v2(out: Path):
    d = out / "Chantiers" / "Bedoin_bassin"
    d.mkdir(parents=True, exist_ok=True)
    # vidéo MP4 (OpenCV)
    import cv2
    vw = cv2.VideoWriter(str(d / "video_chantier.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for k in range(30):
        fr = np.zeros((240, 320, 3), np.uint8)
        fr[:] = (40 + k * 5, 120, 200 - k * 3)
        cv2.circle(fr, (40 + k * 8, 120), 30, (255, 255, 255), -1)
        vw.write(fr)
    vw.release()
    # photo de drone : XMP DJI
    img = scene(400, 1200, 800)
    p = d / "DJI_0001.JPG"
    save_with_exif(img, p, datetime(2025, 6, 10, 11, 0), BEDOIN, model="FC3582")
    xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
           '<rdf:Description xmlns:drone-dji="http://www.dji.com/drone-dji/1.0/" drone-dji:RelativeAltitude="+52.30" '
           'drone-dji:GimbalPitchDegree="-89.90"/></rdf:RDF></x:xmpmeta>').encode()
    data = p.read_bytes()
    seg = b"\xff\xe1" + (len(xmp) + 29 + 2).to_bytes(2, "big") + b"http://ns.adobe.com/xap/1.0/\x00" + xmp
    p.write_bytes(data[:2] + seg + data[2:])
    # EXIF Make = DJI
    im = Image.open(p)
    ex = im.getexif()
    ex[271] = "DJI"
    raw = p.read_bytes()
    im.save(p, "JPEG", quality=92, exif=ex.tobytes())
    data = p.read_bytes()
    p.write_bytes(data[:2] + seg + data[2:])
    # bon de livraison (texte)
    doc = Image.new("RGB", (1400, 1000), "white")
    dr = ImageDraw.Draw(doc)
    f = font(56)
    dr.text((80, 120), "BON DE LIVRAISON N 4521", fill="black", font=f)
    dr.text((80, 260), "Tube PVC PUM 110 mm x 12", fill="black", font=f)
    dr.text((80, 400), "Geomembrane EPDM 1,14 mm", fill="black", font=f)
    save_with_exif(doc, d / "bon_livraison.jpg", datetime(2025, 6, 3, 8, 15), None, model="iPhone 15")
    # rafale : 3 photos à 1 s d'intervalle, dont une floue
    base = scene(500, 1200, 800)
    t0 = datetime(2025, 6, 5, 14, 0, 0)
    for k in range(3):
        im = base if k != 1 else base.filter(ImageFilter.GaussianBlur(6))
        save_with_exif(im, d / f"rafale_{k}.jpg", t0 + timedelta(seconds=k), BEDOIN, model="iPhone 15")
    # photo sans GPS, 4 min après une photo géolocalisée (appareil photo)
    save_with_exif(scene(600), d / "reflex_sans_gps.jpg", datetime(2025, 6, 5, 14, 4, 0), None, model="EOS 90D")
    # trace GPX (heure UTC : 14:10 locale été = 12:10Z)
    gpx = ['<?xml version="1.0"?><gpx version="1.1" creator="test"><trk><trkseg>']
    for k in range(12):
        tt = datetime(2025, 6, 6, 12, 0) + timedelta(minutes=k * 2)
        gpx.append(f'<trkpt lat="{44.2 + k * 0.001:.5f}" lon="{5.3:.5f}"><ele>{300 + k}</ele>'
                   f'<time>{tt:%Y-%m-%dT%H:%M:%S}Z</time></trkpt>')
    gpx.append("</trkseg></trk></gpx>")
    (out / "trace.gpx").write_text("".join(gpx))
    save_with_exif(scene(700), d / "reflex_gpx.jpg", datetime(2025, 6, 6, 14, 10, 0), None, model="EOS 90D")
    # plan PDF
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(out / "plan_bassin.pdf"), pagesize=landscape(A4))
    c.setLineWidth(3)
    c.rect(100, 100, 600, 380)
    c.ellipse(250, 180, 550, 400)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(110, 500, "PLAN MASSE - BASSIN")
    c.save()
    return out
