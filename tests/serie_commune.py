"""Série de tests commune — version des logiciels Python / PySide6 (PhytoQuant, PhotoMaster, TrailMaster Pro…)

    python tests/serie_commune.py           (copié depuis le socle : tests/commun/serie_commune.py)

Ouvre la vraie fenêtre sans écran (QT_QPA_PLATFORM=offscreen), dans un dossier de données temporaire,
avec Internet coupé, puis vérifie :
  2. Visite automatique : chaque onglet, rubrique et page s'ouvre sans erreur
  4. Saisies pièges : vide, négatif, texte, virgule, énorme, accents dans chaque champ → jamais d'erreur ni « nan »
  6. Hors ligne : toute la série tourne Internet coupé (les tentatives sont comptées)
  7. Charge : la fenêtre s'ouvre en moins de 8 s
  9. Identité : nom et version déclarés

Réglages dans tests/serie.json : {"fenetre": "paquet.module:Classe", "env": {"VAR": "valeur"}, "exclure": ["texte"]}
Un seul cas faux = code de sortie 1. SERIE_FAUX=1 fausse volontairement un cas (test du test).
"""
import importlib
import json
import os
import socket
import sys
import tempfile
import time
import traceback
from pathlib import Path

# Windows : la console n'affiche pas toujours les accents et les ✔ — on force l'UTF-8
for _flux in (sys.stdout, sys.stderr):
    try:
        _flux.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

RACINE = Path(os.environ.get("SERIE_RACINE") or Path(__file__).resolve().parent.parent)
CONF = {"exclure": [], "env": {}, "maxChamps": 40}
try:
    CONF.update(json.loads((RACINE / "tests" / "serie.json").read_text(encoding="utf-8")))
except (OSError, ValueError):
    pass

# Données temporaires : les vraies données de Didier ne sont jamais touchées
TMP = Path(tempfile.mkdtemp(prefix="serie-"))
for var in ("HOME", "APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
    os.environ[var] = str(TMP / var.lower())
    Path(os.environ[var]).mkdir(parents=True, exist_ok=True)
os.environ["DIDAIL_DOSSIER"] = str(TMP / "didail")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")  # cartes et pages web intégrées (machine de test)
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
for k, v in CONF.get("env", {}).items():
    os.environ[k] = str(v).replace("{tmp}", str(TMP))
sys.path.insert(0, str(RACINE))

# ---------- Internet coupé ----------
tentatives = []
_connect = socket.socket.connect


def _sans_internet(self, adresse):
    hote = adresse[0] if isinstance(adresse, tuple) else str(adresse)
    if hote in ("127.0.0.1", "localhost", "::1"):
        return _connect(self, adresse)
    tentatives.append(hote)
    raise OSError("Internet coupé pour le test")


socket.socket.connect = _sans_internet
_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda h, *a, **k: (_getaddrinfo(h, *a, **k) if h in ("127.0.0.1", "localhost", "::1", None) else (tentatives.append(str(h)), (_ for _ in ()).throw(socket.gaierror("Internet coupé pour le test")))[1])

# ---------- Résultats ----------
justes, faux, echecs, infos, groupes = 0, 0, [], [], {}


def cas(groupe, nom, cond, detail=None):
    global justes, faux
    g = groupes.setdefault(groupe, [0, 0])
    if cond:
        justes += 1
        g[0] += 1
    else:
        faux += 1
        g[1] += 1
        echecs.append(f"{groupe} · {nom}" + (f" → {str(detail)[:400]}" if detail is not None else ""))


erreurs = []
# Les pages web intégrées (cartes, graphiques) écrivent leurs erreurs JavaScript sur la sortie d'erreur : on la garde pour l'analyser
JOURNAL_ERR = TMP / "sortie-erreur.txt"
_fd_err = os.dup(2)
_f_err = open(JOURNAL_ERR, "w")
os.dup2(_f_err.fileno(), 2)


def _capture(t, v, tb):
    erreurs.append("".join(traceback.format_exception(t, v, tb))[-600:])


sys.excepthook = _capture

from PySide6 import QtCore, QtWidgets  # noqa: E402

# Aucune fenêtre bloquante pendant le test (messages, choix de fichier, dialogues)
QM = QtWidgets.QMessageBox
for nom in ("information", "warning", "critical"):
    setattr(QM, nom, staticmethod(lambda *a, **k: QM.StandardButton.Ok))
QM.question = staticmethod(lambda *a, **k: QM.StandardButton.No)
QM.exec = lambda self, *a, **k: 0
QtWidgets.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
QtWidgets.QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
QtWidgets.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
QtWidgets.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: ("", False))
QtWidgets.QInputDialog.getInt = staticmethod(lambda *a, **k: (0, False))
QtWidgets.QInputDialog.getDouble = staticmethod(lambda *a, **k: (0.0, False))
QtWidgets.QInputDialog.getItem = staticmethod(lambda *a, **k: ("", False))
dialogues = []
QtWidgets.QDialog.exec = lambda self, *a, **k: (dialogues.append(type(self).__name__), self.reject(), 0)[2]
QtCore.QTimer.singleShot  # (laisse les minuteries normales)

DANGER = ("suppr", "effac", "vider", "réinit", "reinit", "quitter", "import", "exporter", "imprimer", "envoyer", "corbeille", "restaurer", "désinstall")
PIEGES = ["", "-5", "abc", "12,5", "0", "99999999999", "1e309", "  7  ", "Étang d’Apt <b>\"'&</b> 🐢"]
CASSE = ("nan", "inf", "None", "Traceback", "<built-in")


def pomper(ms=60):
    fin = time.time() + ms / 1000
    while time.time() < fin:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.005)


def textes(w):
    t = []
    for lab in w.findChildren(QtWidgets.QLabel):
        if lab.isVisible():
            t.append(lab.text())
    return " ".join(t)


def casse_dans(txt):
    import re
    return re.findall(r"\b(nan|NaN|inf|None)\b|Traceback|<built-in", txt)


def charger_fenetre():
    cible = CONF.get("fenetre")
    if not cible:
        raise RuntimeError('Préciser "fenetre": "paquet.module:Classe" dans tests/serie.json')
    mod, _, cls = cible.partition(":")
    return getattr(importlib.import_module(mod), cls)


def pages(fen):
    """Toutes les façons de changer de rubrique : onglets, listes latérales, piles de pages."""
    lst = []
    for tab in fen.findChildren(QtWidgets.QTabWidget):
        for i in range(tab.count()):
            lst.append(("onglet", tab, i, tab.tabText(i)))
    for l in fen.findChildren(QtWidgets.QListWidget):
        if l.isVisible() and 0 < l.count() <= 40 and l.width() < 400:
            for i in range(l.count()):
                lst.append(("liste", l, i, l.item(i).text()))
    for st in fen.findChildren(QtWidgets.QStackedWidget):
        if st.count() <= 40:
            for i in range(st.count()):
                w = st.widget(i)
                lst.append(("page", st, i, (w.objectName() or type(w).__name__)))
    vus, res = set(), []
    for genre, w, i, nom in lst:
        nom = (nom or "").replace("&", "").strip() or f"{genre} {i}"
        if any(d in nom.lower() for d in DANGER) or any(x.lower() in nom.lower() for x in CONF["exclure"]):
            continue
        cle = (id(w), i)
        if cle in vus:
            continue
        vus.add(cle)
        res.append((genre, w, i, nom))
    return res


def aller(genre, w, i):
    try:
        if genre == "onglet":
            w.setCurrentIndex(i)
        elif genre == "liste":
            w.setCurrentRow(i)
        else:
            w.setCurrentIndex(i)
    except RuntimeError:
        return False
    pomper(120)
    return True


def pieger(fen):
    n = 0
    champs = [c for c in fen.findChildren(QtWidgets.QLineEdit) if c.isVisible() and c.isEnabled() and not c.isReadOnly()
              and not isinstance(c.parent(), (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox))][: CONF["maxChamps"]]
    for c in champs:
        for v in PIEGES:
            try:
                c.setText(v)
                c.textEdited.emit(v)
                c.editingFinished.emit()
                c.returnPressed.emit()
                n += 1
            except RuntimeError:
                break
            pomper(5)
    boites = [b for b in fen.findChildren(QtWidgets.QAbstractSpinBox) if b.isVisible() and b.isEnabled()][: CONF["maxChamps"]]
    for b in boites:
        for v in ("min", "max", "zero"):
            try:
                if isinstance(b, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
                    b.setValue({"min": b.minimum(), "max": b.maximum(), "zero": 0}[v])
                    b.editingFinished.emit()
                    n += 1
            except RuntimeError:
                break
            pomper(5)
    zones = [z for z in fen.findChildren(QtWidgets.QPlainTextEdit) if z.isVisible() and not z.isReadOnly()][:10]
    for z in zones:
        z.setPlainText(PIEGES[-1])
        n += 1
    pomper(150)
    return len(champs) + len(boites) + len(zones), n


def principal():
    nom_logiciel = CONF.get("logiciel") or RACINE.name
    print(f"Série commune — {nom_logiciel} (Python)")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([sys.argv[0]])
    try:
        Fenetre = charger_fenetre()
        t0 = time.time()
        fen = Fenetre()
        fen.resize(1366, 820)
        fen.show()
        pomper(800)
        duree = time.time() - t0
        cas("2 Visite", "la fenêtre s'ouvre sans erreur", not erreurs, erreurs[:2])
        cas("2 Visite", "la fenêtre a un titre", bool(fen.windowTitle().strip()), fen.windowTitle())
        cas("7 Charge", f"ouverture en moins de 8 s ({duree:.1f} s)", duree < 8, duree)

        liste = pages(fen)
        infos.append(f"{len(liste)} rubriques / onglets visités : " + " · ".join(n for _, _, _, n in liste)[:400])
        depart = len(casse_dans(textes(fen)))
        total = 0
        for genre, w, i, nom in liste:
            avant = len(erreurs)
            if not aller(genre, w, i):
                continue
            cas("2 Visite", f"« {nom} » sans erreur", len(erreurs) == avant, erreurs[avant:avant + 1])
            avant = len(erreurs)
            nb, _ = pieger(fen)
            total += nb
            cas("4 Saisies pièges", f"« {nom} » : {nb} champ(s) piégé(s) sans erreur", len(erreurs) == avant, erreurs[avant:avant + 1])
            c = casse_dans(textes(fen))
            cas("4 Saisies pièges", f"« {nom} » : pas de nan / None affiché", len(c) <= depart, c[:5])
        # Logiciels à fenêtre d'accueil (ex. TrailMaster) : chaque bouton ouvre une autre fenêtre, visitée à son tour
        boutons = [b for b in fen.findChildren(QtWidgets.QAbstractButton)
                   if isinstance(b, (QtWidgets.QPushButton, QtWidgets.QToolButton, QtWidgets.QCommandLinkButton)) and b.isVisible() and b.isEnabled()
                   and b.text().strip() and not any(d in b.text().lower() for d in DANGER) and not any(x.lower() in b.text().lower() for x in CONF["exclure"])]
        if not liste or CONF.get("boutons"):
            infos.append(f"{len(boutons)} bouton(s) de la fenêtre d'accueil essayé(s)")
            for b in boutons[: CONF.get("maxBoutons", 40)]:
                nomb = b.text().replace("&", "").replace("\n", " ").strip()[:50]
                avant_fen = set(QtWidgets.QApplication.topLevelWidgets())
                avant = len(erreurs)
                try:
                    b.click()
                except RuntimeError:
                    continue
                pomper(400)
                cas("2 Visite", f"bouton « {nomb} » sans erreur", len(erreurs) == avant, erreurs[avant:avant + 1])
                nouvelles = [w for w in QtWidgets.QApplication.topLevelWidgets() if w not in avant_fen and w.isVisible() and isinstance(w, (QtWidgets.QMainWindow, QtWidgets.QWidget)) and not isinstance(w, QtWidgets.QMenu)]
                for nf in nouvelles:
                    for genre, w, i, nomp in pages(nf) or [("fenetre", None, 0, nf.windowTitle() or nomb)]:
                        if w is not None and not aller(genre, w, i):
                            continue
                        avant = len(erreurs)
                        nb, _ = pieger(nf)
                        total += nb
                        cas("4 Saisies pièges", f"« {nomb} › {nomp} » : {nb} champ(s) piégé(s) sans erreur", len(erreurs) == avant, erreurs[avant:avant + 1])
                        c = casse_dans(textes(nf))
                        cas("4 Saisies pièges", f"« {nomb} › {nomp} » : pas de nan / None affiché", not c, c[:5])
                    try:
                        nf.close()
                    except RuntimeError:
                        pass
                    pomper(100)
        infos.append(f"{total} champs piégés")
        cas("2 Visite", "au moins une rubrique ou un bouton visité", bool(liste) or bool(boutons), len(liste))
        cas("6 Hors ligne", "toute la visite a tourné sans Internet, sans erreur", not erreurs, erreurs[:1])
        infos.append(f"{len(tentatives)} tentative(s) d'accès à Internet bloquée(s)" + (f" ({', '.join(sorted(set(tentatives))[:5])})" if tentatives else ""))
        if dialogues:
            infos.append(f"{len(dialogues)} fenêtre(s) de dialogue ouvertes puis fermées : {', '.join(sorted(set(dialogues))[:8])}")

        # 9. Identité
        version = None
        for f in ("version.json", "VERSION"):
            p = RACINE / f
            if p.exists():
                txt = p.read_text(encoding="utf-8").strip()
                try:
                    version = str(json.loads(txt).get("version"))
                except (ValueError, AttributeError):
                    version = txt
                break
        if version is None:
            try:
                version = str(importlib.import_module(CONF.get("paquet", CONF["fenetre"].split(".")[0])).__dict__.get("APP_VERSION") or "")
            except Exception:
                version = ""
        cas("9 Identité", "version déclarée", bool(version), version)
        infos.append(f"Version {version}")
        fen.close()
        pomper(200)
    except Exception:
        cas("Série", "déroulement complet", False, traceback.format_exc()[-800:])

    try:
        sys.stderr.flush()
        os.dup2(_fd_err, 2)
        lignes = JOURNAL_ERR.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lignes = []
    js = [l for l in lignes if l.startswith("js:") and ("Uncaught" in l or "Error" in l)]
    cas("6 Hors ligne", "pages web intégrées (cartes, graphiques) sans erreur JavaScript", not js, sorted(set(js))[:3])
    if os.environ.get("SERIE_BAVARD"):
        print("\n".join(lignes[-40:]), file=sys.stderr)
    if os.environ.get("SERIE_FAUX") == "1":
        cas("Test du test", "cas faussé exprès (SERIE_FAUX=1)", False, "doit être détecté")
    for t in infos:
        print("  · " + t)
    for g, (j, f) in groupes.items():
        print(f"  {'✘' if f else '✔'} {g} : {j} juste(s), {f} faux")
    for e in echecs:
        print("  ✘ " + e)
    rapport = {"serie": "commune", "socle": "3.1.0", "logiciel": nom_logiciel, "date": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "justes": justes, "faux": faux, "ok": faux == 0, "groupes": groupes, "echecs": echecs}
    try:
        (RACINE / "controle-serie.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    print(f"{'❌' if faux else '✅'} Série commune de {nom_logiciel} : {justes} cas justes, {faux} faux")
    return 1 if faux else 0


if __name__ == "__main__":
    try:
        code = principal()
    except BaseException:
        # en cas d'arrêt brutal, on rend la sortie d'erreur pour qu'on voie la cause dans le rapport GitHub
        try:
            os.dup2(_fd_err, 2)
            print(traceback.format_exc(), file=sys.stderr)
            print(JOURNAL_ERR.read_text(encoding="utf-8", errors="replace")[-4000:], file=sys.stderr)
        except Exception:
            pass
        code = 1
    sys.stdout.flush()
    os._exit(code)
