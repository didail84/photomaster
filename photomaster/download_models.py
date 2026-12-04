"""Pré-télécharge les modèles d'IA (à lancer une fois avec une connexion Internet).

    python -m photomaster.download_models
"""
from .ai.clip_engine import ClipEngine
from .ai.faces import FaceEngine


def main():
    print("Visages (YuNet + SFace)…", "OK" if FaceEngine.get().available() else "INDISPONIBLE")
    eng = ClipEngine.get()
    if not eng.installed():
        print("Module d'IA non installé : pip install -r requirements-ia.txt")
        return
    print("Téléchargement / chargement de CLIP (≈ 1,1 Go la première fois)…")
    if eng.load():
        v = eng.encode_texts(["une terrasse en bois"])
        print("CLIP OK — vecteur de", v.shape[1], "dimensions")
    else:
        print("Échec :", eng.error)


if __name__ == "__main__":
    main()
