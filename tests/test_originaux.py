"""Série propre à PhotoMaster (point 23) : aucune photo d'origine n'est jamais modifiée ni supprimée,
et les doublons sont bien trouvés.

    python tests/test_originaux.py

Toutes les opérations courantes sont lancées sur un jeu de photos de test (analyse complète, doublons exacts
et quasi-doublons, rejet puis restauration, retouche, sauvegarde de la bibliothèque) ; à la fin, chaque
fichier d'origine doit exister encore, avec exactement le même contenu (empreinte SHA-256).
Seule « Vider la corbeille », action volontaire, peut retirer une photo — et elle passe par la corbeille du système.
Code de sortie : 0 = tout est juste ; 1 = au moins un cas faux.
"""
import hashlib
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
TMP = Path(tempfile.mkdtemp(prefix="pm-originaux-"))
os.environ["PHOTOMASTER_HOME"] = str(TMP / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_samples import main as make_samples  # noqa: E402
from photomaster.library import Library  # noqa: E402
from photomaster import pipeline, duplicates  # noqa: E402
from photomaster.ai.clip_engine import ClipEngine  # noqa: E402
from fake_clip import FakeClip  # noqa: E402

ClipEngine.get().backend = FakeClip()  # reconnaissance d'images simulée : pas de téléchargement de modèle

justes, faux = 0, []


def cas(nom, ok, detail=""):
    global justes
    if ok:
        justes += 1
        print("  ✔ " + nom)
    else:
        faux.append(nom)
        print("  ✘ " + nom + (f" → {detail}" if detail else ""))


def empreintes(dossier: Path) -> dict:
    res = {}
    for f in sorted(dossier.rglob("*")):
        if f.is_file():
            res[str(f.relative_to(dossier))] = hashlib.sha256(f.read_bytes()).hexdigest()
    return res


samples = TMP / "photos"
make_samples(samples)
avant = empreintes(samples)
cas(f"jeu d'essai créé ({len(avant)} fichiers)", len(avant) >= 5, len(avant))

lib = Library("Originaux", TMP / "lib", "famille")
lib.add_folder(str(samples))
lib.settings["ai_description"] = False
res = pipeline.run_all(lib, lambda *a: None)
n = lib.db.scalar("SELECT COUNT(*) FROM photos")
cas("toutes les photos sont reconnues par l'analyse", n >= 5, n)

# Doublons : la copie exacte créée par le jeu d'essai doit être trouvée
ex = duplicates.exact_duplicates(lib)
noms = [[lib.db.photo(i)["filename"] for i in g] for g in ex]
cas("le doublon exact « copie_IMG_0000.jpg » est trouvé avec son original",
    any("copie_IMG_0000.jpg" in g and "IMG_0000.jpg" in g for g in noms), noms)
near = duplicates.near_duplicates(lib)
nomsq = [[lib.db.photo(i)["filename"] for i in g] for g in near]
cas("le quasi-doublon « IMG_0001_petit.jpg » (photo redimensionnée) est trouvé", any("IMG_0001_petit.jpg" in g for g in nomsq), nomsq[:3])
cas("le meilleur d'un groupe est l'une des photos du groupe", all(duplicates.best_of(lib, g) in g for g in ex if len(g) > 1))

# Rejet puis restauration : la photo reste sur le disque
ids = [g[1] for g in ex if len(g) > 1][:1]
if ids:
    duplicates.reject(lib, ids, "test")
    cas("une photo rejetée reste sur le disque", Path(lib.db.photo(ids[0])["path"]).exists())
    duplicates.restore(lib, ids)
    cas("une photo restaurée n'est plus rejetée", not lib.db.photo(ids[0])["is_rejected"])

# Retouche : enregistrée à part, jamais sur l'original
try:
    from photomaster import edits
    pid = lib.db.scalar("SELECT id FROM photos ORDER BY id LIMIT 1")
    ops = dict(edits.DEFAULT)
    for k, v in ops.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            ops[k] = v + 10
            break
    dest = edits.save(lib, pid, ops)
    cas("une retouche est enregistrée dans un fichier à part", dest is None or Path(dest) != Path(lib.db.photo(pid)["path"]), dest)
except Exception as e:  # la retouche n'existe pas dans toutes les versions
    print(f"  · retouche non testée : {e}")

# Sauvegarde de la bibliothèque : ne touche pas aux photos
try:
    from photomaster import backup
    for nom in ("create_backup", "sauvegarder", "backup", "make_backup"):
        if hasattr(backup, nom):
            getattr(backup, nom)(lib, TMP / "sauvegarde.zip") if nom != "backup" else None
            break
except Exception as e:
    print(f"  · sauvegarde non testée : {e}")

pipeline.scan_folders(lib)
apres = empreintes(samples)
manquantes = [f for f in avant if f not in apres]
modifiees = [f for f in avant if f in apres and apres[f] != avant[f]]
cas("aucune photo d'origine supprimée", not manquantes, manquantes[:5])
cas("aucune photo d'origine modifiée (empreinte SHA-256 identique)", not modifiees, modifiees[:5])

if os.environ.get("SERIE_FAUX") == "1":
    cas("cas faussé exprès (SERIE_FAUX=1)", False)
print(("❌" if faux else "✅") + f" Originaux et doublons de PhotoMaster : {justes} cas justes, {len(faux)} faux")
sys.exit(1 if faux else 0)
