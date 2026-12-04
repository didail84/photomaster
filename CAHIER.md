# PhotoMaster — fiche projet

Suites **Famille** et **Chantier**. Dépôt : `didail84/photomaster`.

## État au 4 décembre 2026

- Version mise en ligne : **3.1.0**, telle que livrée par Didier (code du kit d'installation, sans modification).
- Ce que fait le logiciel : photothèque intelligente pour les photos de famille et de chantier, avec IA locale (visages, classement), sur Mac, Windows et Linux.
- Technique : Python 3 + PySide6 ; lanceurs `lancer_mac.command`, `lancer_windows.bat`, `lancer_linux.sh` ; installateurs et désinstalleurs fournis ; `relais.json` pour Relais et Grand Ménage ; tests dans `tests/`. Les modèles d'IA et l'environnement `.venv` ne sont pas dans le dépôt (voir `.gitignore`).
- Publication : voir `docs/GitHub.txt` et `docs/Release-3.1.0.txt` (texte de la release).

## Reste à faire

- Le socle 2.0 est en JavaScript : reprendre ses fonctions en Python (sauvegardes automatiques, historique, recherche, profils, contrôle qualité sur le modèle de TrailMaster Pro).
- Lien avec la photothèque de chantier de Berge & Bois (photos WhatsApp).

## Historique

- 2026-12-04 : première mise en ligne du code sur GitHub.
