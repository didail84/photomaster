# -*- mode: python ; coding: utf-8 -*-
# Construction : pyinstaller --noconfirm photomaster.spec
# (les modules facultatifs non installés — voix, rédaction IA — sont simplement ignorés)
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files

datas = [("photomaster/assets", "photomaster/assets")]
binaries, hiddenimports = [], ["pillow_heif", "rawpy", "send2trash", "imagehash", "reportlab", "openpyxl", "qrcode"]
for pkg in ("sentence_transformers", "transformers", "tokenizers", "huggingface_hub", "safetensors",
            "rapidocr_onnxruntime", "onnxruntime", "pypdfium2", "pypdfium2_raw",
            "faster_whisper", "ctranslate2", "av", "llama_cpp"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hiddenimports += h
    except Exception:
        pass
datas += collect_data_files("reportlab")

a = Analysis(["main.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=["tkinter", "matplotlib", "skimage"], noarchive=False)
pyz = PYZ(a.pure)
icon = "photomaster/assets/icon.icns" if sys.platform == "darwin" else "photomaster/assets/icon.ico"
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PhotoMaster", console=False, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="PhotoMaster")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="PhotoMaster.app", icon=icon, bundle_identifier="fr.photomaster.app",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "3.2.0",
                            "NSMicrophoneUsageDescription": "Enregistrer des notes vocales de chantier",
                            "NSLocalNetworkUsageDescription": "Recevoir les photos du téléphone par le Wi-Fi"})
