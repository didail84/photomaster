# PhotoMaster — fiche projet

Suites **Famille** et **Chantier**. Dépôt : `didail84/photomaster`.

## État au 4 décembre 2026

- Version en cours : **3.4.0** (menu « Partager »). 3.3.0 = (socle 3.0 « Le Carrefour » : inscription au registre des logiciels Didail, activité commune, envois entre logiciels). 3.2.0 = socle commun : base commune des chantiers, journal des plantages. 3.1.0 = version livrée par Didier.
- Ce que fait le logiciel : photothèque intelligente pour les photos de famille et de chantier, avec IA locale (visages, classement), sur Mac, Windows et Linux.
- Technique : Python 3 + PySide6 ; lanceurs `lancer_mac.command`, `lancer_windows.bat`, `lancer_linux.sh` ; installateurs et désinstalleurs fournis ; `relais.json` pour Relais et Grand Ménage ; tests dans `tests/`. Les modèles d'IA et l'environnement `.venv` ne sont pas dans le dépôt (voir `.gitignore`).
- Publication : voir `docs/GitHub.txt` et `NOTES-VERSION.md` (publication automatique à chaque étiquette v…) (texte de la release).

## Reste à faire

- Socle Python : fait en 3.2.0 pour la base commune et les plantages (`photomaster/socle.py`, même format que PhytoQuant). PhotoMaster avait déjà ses sauvegardes (`backup.py`), profils, recherche et vérification des mises à jour.
- Lien avec la photothèque de chantier de Berge & Bois (photos WhatsApp).

## Historique

- 2026-12-04 : 3.2.0 — socle commun (synchronisation des chantiers avec la base commune, journal des plantages avec signalement GitHub), banc `tests/test_socle.py` (11 cas), workflow `qualite.yml`.

- 2026-12-04 : première mise en ligne du code sur GitHub.

## Propriété (2026-12-11)
- Mention « © DIDIER BELTRAN — Toute reproduction et modification du logiciel est interdite. » en bas de la fenêtre (barre d'état) et dans « À propos » — socle 3.2.0 pour les logiciels JavaScript, étiquette permanente de la barre d'état pour les logiciels Python. Licence : tous droits réservés (fichier `LICENSE`, `"license": "UNLICENSED"`), validé par Didier le 11/12/2026.

- 2026-12-12 — **3.4.0** : menu « Partager » (module commun partage_qt.py : WhatsApp, mail .eml, impression, PDF de l’écran, numérisation, pièces jointes, contacts communs Documents/Didail/contacts.json).
