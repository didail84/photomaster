# 📸 PhotoMaster 3.1 — photothèque intelligente

Logiciel Mac / Windows qui comprend vos photos, les classe tout seul et permet de les
retrouver par ce qu'elles représentent. **Tout fonctionne sur votre ordinateur** : aucune photo
n'est envoyée sur Internet, et vos fichiers originaux ne sont **jamais déplacés ni modifiés**.

---

## 1. Installation

### Prérequis
- **Python 3.12** (ou 3.11) : <https://www.python.org/downloads/>
  - Windows : cochez **« Add python.exe to PATH »** pendant l'installation.
- Environ 3 Go d'espace disque avec l'IA (≈ 300 Mo sans).
- Une connexion Internet **pour l'installation seulement** (et pour les fonds de carte et la météo).
- Mise à jour depuis une version précédente : décompressez la nouvelle version **à la place** de l'ancien
  dossier et relancez le script d'installation ; vos bibliothèques sont reprises et mises à niveau
  automatiquement (sauvegardez-les avant).
- **Mac Intel ancien** (ex. MacBook Pro 2011 sous macOS 12) : le script le détecte et installe des versions
  encore publiées pour ces Mac (PyTorch 2.2.2, NumPy 1.x — fichier `constraints-mac-intel.txt`). La rédaction
  par IA locale doit y être compilée (outils Apple : `xcode-select --install`) ; **Gemini** est plus simple
  sur ce Mac (Réglages ▸ Ordinateur et IA).

### Windows
1. Décompressez le dossier `PhotoMaster` où vous voulez (ex. `Documents\PhotoMaster`).
2. Double-cliquez sur **`Installer_Windows.bat`** et répondez **O** à la question sur l'IA
   (contenu des photos + notes vocales). La question suivante, **rédaction des comptes rendus par IA**,
   est facultative (≈ 2 Go de plus).
3. Un raccourci **PhotoMaster** est créé sur le Bureau et dans le menu Démarrer (sinon : `lancer_windows.bat`).
   PhotoMaster apparaît aussi dans **Paramètres ▸ Applications** (éditeur : didail84).

### Mac
1. Décompressez le dossier `PhotoMaster` (ex. dans `Documents`).
2. Clic droit sur **`Installer_Mac.command`** ▸ **Ouvrir** (la 1re fois, macOS demande confirmation).
   Mêmes questions que sous Windows (IA du contenu, puis rédaction facultative). Au premier
   enregistrement d'une note vocale, macOS demande l'autorisation d'utiliser le micro.
3. PhotoMaster apparaît dans **Applications** de votre compte (`~/Applications`) — glissez-le dans le Dock.

### Linux
`bash Installer_Linux.sh` (Ubuntu, Debian, Mint…) : PhotoMaster apparaît dans le menu des applications.

### Désinstaller
- Dans PhotoMaster : **Aide ▸ Désinstaller PhotoMaster…**
- Ou : `Desinstaller_Windows.bat` (aussi depuis **Paramètres ▸ Applications**), `Desinstaller_Mac.command`,
  `desinstaller_linux.sh`, ou **Grand Ménage**.
- Retire le programme, son environnement Python, les raccourcis et l'inscription Windows. **Vos photos ne sont
  jamais touchées.** Vos données PhotoMaster (étiquettes, visages, chantiers…) sont **gardées** par défaut pour
  une réinstallation ; si vous choisissez de les retirer, une sauvegarde .zip est faite d'abord dans Documents.
  Tout part à la Corbeille.

> Ne déplacez plus le dossier après l'installation (le raccourci pointe dessus). Si vous le déplacez,
> relancez simplement le script d'installation.

### Faire un vrai `.exe` / `.app` autonome (facultatif)
Après l'installation : `fabriquer_exe_windows.bat` ou `fabriquer_app_mac.sh` (PyInstaller).
Le résultat (dossier `dist/`) est gros (≈ 1,5 Go avec l'IA) mais se lance sans Python.

---

## 2. Premiers pas

1. **＋ Dossier** : choisissez vos dossiers de photos (disque interne, disque externe, NAS…).
2. L'analyse démarre en tâche de fond (barre en bas à droite). Vous pouvez continuer à travailler ;
   **Pause** l'interrompt, elle reprendra là où elle s'était arrêtée.
3. Au premier lancement avec l'IA, le modèle (≈ 1,1 Go) est téléchargé une seule fois.

Deux bibliothèques sont prêtes : **Famille** et **Chantiers** (liste en haut à gauche).
Chacune a ses propres dossiers, personnes, étiquettes et chantiers. Vous pouvez en créer d'autres
dans **Réglages ▸ Bibliothèques**.

---

## 3. Ce que fait PhotoMaster

| Fonction | Où |
|---|---|
| Recherche en phrase : « terrasses bois 2025 », « chantier avec gabions », « Mont Ventoux », « Noémie et les enfants été 2024 » | Barre de recherche |
| Recherche par image (photos qui se ressemblent, avec un %) | Glisser une photo dans la barre de recherche ou sur la grille, bouton **Par image**, ou clic droit ▸ Photos similaires |
| Étiquettes automatiques (bois, eau, gabions, nature, famille…) | Barre de gauche ▸ Catégories |
| Reconnaissance des visages, regroupement par personne | Onglet **Personnes** |
| Chronologie année / mois | Barre de gauche ▸ Chronologie |
| Carte des photos, filtre par zone dessinée | Onglet **Carte** |
| Noms de lieux automatiques (commune, département, sommets connus, vos lieux) | Barre de gauche ▸ Lieux |
| Doublons exacts, quasi-doublons, photos floues / sombres / surexposées | Onglet **Doublons et tri** |
| Fiches chantier, rattachement automatique, rapport photo PDF | Onglet **Chantiers** |
| Favoris, notes ★, albums, notes et phases (avant / pendant / après / réserve) | Clic droit sur une sélection |
| Filtres combinés : personne + étiquette + date + lieu + chantier + appareil + couleur… | Barre de gauche (Ctrl/Cmd + clic pour cumuler), **Filtres…** |
| Export d'une sélection (redimensionnée pour le mail si besoin) | **Exporter** (Ctrl+E) |
| Sauvegarde / restauration de la base | Réglages ▸ Bibliothèques et sauvegarde |

La ligne **« Compris : … »** sous la barre de recherche indique comment votre phrase a été
interprétée (personne, lieu, année, étiquette, recherche visuelle…).

### Chantiers
Créez une fiche (nom, client, adresse, dates, ouvrage, matériaux, référence, position GPS, rayon,
dossier lié). Les photos sont rattachées automatiquement :
- si elles sont dans le **dossier lié**, ou
- si elles ont été prises **dans le rayon GPS** et **pendant la période** (± 7 jours, réglable).

Astuce : sélectionnez quelques photos du chantier ▸ clic droit ▸ **Chantier ▸ Nouveau chantier avec
ces photos** : la position et les dates sont reprises des photos.
Le **Rapport PDF** contient la fiche, un plan de situation (si Internet) et les photos datées avec
phase, note et étiquettes (1, 2 ou 4 photos par page).

### Doublons et corbeille
Rien n'est jamais supprimé sans confirmation : les photos écartées vont dans la **Corbeille de
PhotoMaster** (barre de gauche), d'où l'on peut les **restaurer** ou les **envoyer à la corbeille
de l'ordinateur** (encore récupérables là).

### Catégories modifiables
**Réglages ▸ Catégories** : ajoutez vos propres étiquettes (ex. « Noue plantée ») avec une
description de ce qu'on voit sur la photo. **Outils ▸ Recalculer les étiquettes** les applique à
toute la bibliothèque en quelques secondes (sans relire les photos).

---

## 3 bis. Nouveautés de la version 2

| Fonction | Où |
|---|---|
| **Annoter** une photo : flèches, cotes (« 3,20 m »), rectangles, cercles, texte, numéros, main levée. L'original n'est pas touché ; la version annotée sert aux rapports, galeries et exports | Clic droit ▸ Annoter, touche **A**, ou bouton ✏️ de la visionneuse |
| **Comparer avant / après** : rideau à glisser ou côte à côte, export d'une image « AVANT / APRÈS » | Clic droit sur 2 photos, visionneuse ▸ Comparer, Chantier ▸ Frise |
| **Frise du chantier** par phase (avant / pendant / après) et **points de vue repères** pour suivre l'évolution d'un même endroit (pousse des roseaux…) | Chantiers ▸ Frise ; clic droit ▸ Repère |
| **Plans** : importer un plan PDF ou image, glisser les photos dessus, placer les réserves | Chantiers ▸ Plans |
| **Réserves** : intitulé, localisation, responsable, échéance, photo du constat et photo après reprise, statut ouverte / levée | Chantiers ▸ Réserves, ou clic droit ▸ Créer une réserve |
| **Rapports PDF à votre image** : logo, nom, adresse, couleur ; modèles *visite de chantier*, *PV de réception avec réserves et signatures*, *dossier photo de fin de chantier* ; tampon date · GPS · chantier sur les photos ; 1, 2, 4 ou 6 photos par page | Chantiers ▸ Rapport PDF / Plus ▾ — identité : Réglages ▸ Rapports et entreprise |
| **Book de références** : une page par chantier avec les plus belles photos (favoris, ★, phase « Après », note de qualité), client, ouvrage, matériaux, montant | Chantiers ▸ Plus ▾ ▸ Book de références |
| **Lecture du texte** (OCR) : bons de livraison, étiquettes de tuyaux, panneaux, plaques deviennent trouvables | Automatique (réglable) ; clic droit ▸ Plus ▸ Lire le texte |
| **À trier** : les nouvelles photos (téléphone, WhatsApp, carte SD) avec le chantier proposé (GPS, même jour, même dossier) | Onglet 📥 À trier |
| **Position des photos sans GPS** : d'après une trace GPX (montre, téléphone), d'après les photos voisines dans le temps, ou placée à la main sur la carte | Outils ▸ Importer une trace GPX ; clic droit ▸ Position |
| **Rafales** : la meilleure photo est proposée (netteté, exposition, yeux fermés) ; tri « Meilleures photos » | Doublons et tri ▸ Rafales ; menu de tri |
| **Vidéos** (MP4, MOV…) avec lecture intégrée, et **photos de drone** (hauteur, inclinaison de la nacelle) | Barre de gauche ▸ Vidéos / Drone |
| **Galerie web à envoyer** : un dossier ou un .zip qui s'ouvre dans n'importe quel navigateur, sans Internet ni compte | Clic droit ▸ Galerie web, Chantiers ▸ Plus ▾ |
| **Souvenirs** : « ce jour-là » et événements détectés, avec diaporama | Onglet ✨ Souvenirs |
| **Métadonnées XMP** : étiquettes, note, personnes, lieu, chantier écrits en fichiers annexes .xmp (originaux intacts) ou dans les JPEG (visibles dans l'Explorateur / le Finder / Lightroom). Les mots-clés déjà présents dans vos photos sont repris à l'import | Réglages ▸ Analyse ; Outils ▸ Écrire les métadonnées |
| **Albums intelligents et règles** : garder une recherche (elle se met à jour toute seule) ou créer une règle « gabions 2026 → album Références gabions » appliquée après chaque analyse | Bouton « ☆ Enregistrer ▾ » ; Réglages ▸ Automatisations |

> Les photos de drone qui contiennent déjà des métadonnées XMP (DJI…) ne sont jamais modifiées :
> PhotoMaster écrit alors un fichier annexe à la place.

## 3 ter. Nouveautés de la version 3

### Provenance des photos et copies WhatsApp

Chaque photo reçoit sa **provenance** : 📷 appareil photo, 📱 téléphone, 🟢 WhatsApp, 💬 autre
messagerie (Telegram, Signal, Messenger…), ✉️ e-mail, 🌐 réseau social, 🖥 capture d'écran,
⬇️ téléchargement, 🖨 scan, 🚁 drone, 🎨 retouchée (Lightroom, Snapseed…), 🎬 vidéo.
Elle est déduite du nom du fichier (`IMG-20250604-WA0007.jpg`, `Screenshot_…`), du dossier
(« WhatsApp Images », « Telegram »…), de la marque de l'appareil et du logiciel inscrits dans la photo.

Les photos **reçues** (WhatsApp, messageries, e-mail…) ont perdu leur date et leur position GPS.
PhotoMaster cherche l'**original** dans la bibliothèque par empreinte visuelle (même photo,
même si elle a été recompressée ou réduite) et :

- relie la copie à l'original (badge ♊ sur la miniature, lien dans la visionneuse) ;
- **reprend la date, la position GPS et le chantier de l'original** ;
- propose de l'écarter : *Doublons et tri ▸ Copies WhatsApp / reçues* (l'original est coché
  d'office ; bouton « Écarter TOUTES les copies »). Rien n'est supprimé : tout passe par la Corbeille.

En cas de doublon, l'original conseillé est choisi dans cet ordre : appareil photo / téléphone /
drone avant les copies reçues, puis date d'origine présente, résolution, netteté, taille du fichier.
Barre de gauche ▸ *📥 Provenance* et *♊ Copies dont j'ai l'original*. Recherche : « photos whatsapp »,
« captures d'écran », « photos du téléphone ».

### Chantier

| Fonction | Où |
|---|---|
| **Journal de chantier** : un jour par date de photo, avec la **météo réelle** (Open-Meteo : temps, températures, pluie, rafales ; intempérie probable signalée), effectif, engins, livraisons, journée d'intempérie et heures perdues, notes, photos du jour. Export PDF | Chantiers ▸ Journal ; Plus ▾ ▸ Journal PDF |
| **Photos obligatoires** : liste d'étapes à photographier par type d'ouvrage (phyto-épuration, bassin / mare, bois, gabions, générique), barre d'avancement, ✔ / ✘ ; une étape avec une étiquette se coche toute seule. Section ajoutée au rapport PDF | Chantiers ▸ Photos obligatoires ; modèles : Réglages ▸ Photos obligatoires |
| **Notes vocales** : enregistrement au micro ou import des mémos du téléphone (m4a, mp3, wav, ogg/opus WhatsApp…), **transcription hors ligne** (Whisper) ; le mémo est rattaché à la photo prise à quelques minutes près. Le texte est cherchable et repris dans le journal | Visionneuse ▸ Notes vocales ; Outils ▸ Importer des mémos vocaux |
| **Cartes IGN** : photo aérienne, Plan IGN, **photos anciennes 1950-1965**, **cadastre** par-dessus ; aussi sur la carte des rapports | Carte ▸ sélecteur de couches ; Réglages ▸ Rapports et entreprise |
| **Timelapse** : vidéo MP4 de l'évolution d'un chantier (photos recalées sur le même point de vue, fondu, date incrustée) | Clic droit ▸ Timelapse ; Chantiers ▸ Plus ▾ |
| **Mesure sur photo** : tracez un étalon (mire, planche, regard de taille connue) puis mesurez (« ≈ 5,00 m », approximatif, dans le même plan) | Annoter ▸ 📏 Étalon puis 📐 Mesure |
| **Floutage** des visages et plaques d'immatriculation à l'export, dans les galeries, le book et (option) les rapports ; floutage manuel d'une zone | Case « Flouter visages et plaques » ; Annoter ▸ ▦ Flouter |
| **Compte rendu de visite** : brouillon structuré (avancement, météo, réserves, photos obligatoires, notes vocales), puis **rédaction en texte suivi par une IA locale** (option, hors ligne, n'invente rien) | Chantiers ▸ Plus ▾ ▸ Compte rendu |
| **Passerelle vers vos autres logiciels** : dossier `chantier.json` + photos + plans + `photos.csv` (format `photomaster-chantier/1`), export pour photogrammétrie (originaux + positions.csv), import d'un chantier en JSON | Chantiers ▸ Plus ▾ ▸ Envoyer vers un autre logiciel |

### Photos

| Fonction | Où |
|---|---|
| **Retouches sur copie** : rotation, redressement (auto), recadrage, lumière, contraste, couleurs, netteté, gomme. L'original n'est jamais modifié ; la version retouchée sert au livre, aux galeries et aux exports — **jamais aux rapports de chantier** (preuve) | Clic droit ▸ Retoucher ; visionneuse ▸ 🎨 |
| **Vue 360°** des panoramas équirectangulaires (téléphone, drone, caméra 360) | Barre de gauche ▸ Photos 360° ; visionneuse ▸ 360° |
| **Livre photo** PDF prêt à imprimer (A4 paysage / portrait, carré 21 ou 30 cm, fond perdu, légendes) | Clic droit ▸ Livre photo ; Souvenirs ▸ 📖 Livre |

### Sécurité des données

| Fonction | Où |
|---|---|
| **Sauvegarde programmée** de la base (étiquettes, personnes, chantiers, journal…) vers un disque externe ou un NAS, 10 dernières gardées, et **miroir des photos originales** en option | Réglages ▸ Sauvegarde |
| **Contrôle d'intégrité** : relit chaque photo et compare son empreinte à celle de l'import ; les fichiers abîmés (disque qui faiblit) sont signalés ⚠ | Réglages ▸ Sauvegarde ; barre de gauche ▸ Fichiers abîmés |
| **Bibliothèque partagée sur NAS** | Réglages ▸ Dossiers ▸ « Ouvrir une bibliothèque existante ou partagée » |

**Bibliothèque partagée — à savoir :**
- un seul poste à la fois peut la modifier ; les autres l'ouvrent automatiquement **en lecture seule**
  (🔒 dans le titre) ; le verrou est libéré à la fermeture, ou au bout de 15 min si le poste a planté ;
- le poste qui analyse et modifie doit voir les photos au **même chemin** que celui enregistré dans la base ;
  les autres postes indiquent la correspondance (ex. `\\NAS\photos` ↔ `/Volumes/photos`) ;
- évitez de travailler sur la base à travers le Wi-Fi ou un VPN lent.

### Fonctions qui utilisent Internet

Tout le reste fonctionne hors ligne. Utilisent Internet : la **météo** (Open-Meteo, gratuit, sans compte ;
gardée en mémoire ensuite), les **fonds de carte** (IGN, OpenStreetMap, Esri) et le **premier
téléchargement** des modèles (Whisper ≈ 470 Mo, rédaction IA ≈ 2 Go). Aucune photo n'est envoyée.

## 3 quater. Nouveautés de la version 3.1

| Fonction | Où |
|---|---|
| **Vérifier mon installation** : Internet, météo, cartes IGN, modèles d'IA, micro, affichage 3D, vidéo, réception Wi-Fi, mises à jour — ✔ / ✘ avec le conseil, rapport à copier | Outils ▸ 🩺 Vérifier mon installation (aussi dans Aide) |
| **IA légère** pour les ordinateurs anciens (choisie automatiquement sur un Mac Intel sous macOS 12, ou avec peu de mémoire) : modèles plus petits, moins de calculs en parallèle | Réglages ▸ Ordinateur et IA |
| **Mises à jour** : vérification au démarrage sur GitHub (`didail84/photomaster`), ou via Relais / le NAS (adresse d'un `relais.json`) ; « Ignorer cette version » possible | Aide ▸ Vérifier les mises à jour ; Réglages ▸ Mises à jour |
| **Recevoir les photos du téléphone par le Wi-Fi** : un QR code à scanner, les photos arrivent avec leur date d'origine, sans passer par WhatsApp (rangées dans `Reçues par Wi-Fi`) | Bouton 📱 Recevoir ; Fichier |
| **Page Claude de consultation** : exporter des chantiers (fiche, journal + météo, pointage, photos obligatoires, réserves, notes vocales, miniatures) en un fichier `.json` à ouvrir dans la page Claude « PhotoMaster consultation », depuis n'importe quel PC, sans rien installer ; le compte rendu y est rédigé par Claude | Chantiers ▸ Plus ▾ ▸ Exporter pour la page Claude ; Fichier |
| **Espèces végétales** sur les photos (roseaux, iris, massettes…), invasives en rouge (jussie, renouée…) ; liste importée de **L'Herbier de France** (JSON ou CSV) ; recherche « iris », barre de gauche 🌿 | Clic droit ▸ 🌿 Espèce végétale ; visionneuse ; Réglages ▸ Espèces |
| **Pointage des heures** : import du formulaire Google, de l'appli Pointage chantier, d'un Excel ou CSV ; le journal reçoit l'effectif du jour (« 3 pers. : Paul, Marc, Léo · 19 h ») ; heures pointées dans les récapitulatifs | Chantiers ▸ Plus ▾ ▸ Importer le pointage ; Outils |
| **Photos récupérées** (RecupMaster, PhotoRec) : vignettes et doublons écartés, rangement par date, provenance retrouvée, marquées 🛟 | Fichier ▸ Importer des photos récupérées |
| **Excel / CSV** : liste des photos d'un chantier (+ journal) et récapitulatif de tous les chantiers (+ réserves, journal) | Chantiers ▸ Plus ▾ ; Fichier |
| **Profils de la famille** : au démarrage « Qui utilise PhotoMaster ? » ; les enfants ne voient que leurs bibliothèques, jamais les photos 🔒 privées, et ne peuvent rien supprimer ; code parent facultatif | Réglages ▸ Profils ; clic droit ▸ 🔒 Rendre privée |
| **Mode simple** à grosses images pour le plus jeune : les plus belles, les personnes, les albums, par année, au hasard, diaporama ; on en sort avec le code d'un parent (ou une petite multiplication) | Profil enfant « mode simple » ; Fichier ▸ Mode simple |
| **Gemini en option** pour rédiger les comptes rendus (seul le texte est envoyé, jamais les photos) — clé gratuite sur aistudio.google.com/apikey | Réglages ▸ Ordinateur et IA |
| **Désinstallateur** (Mac, Windows, Linux) et fiche `installation.json` lue par Relais et Grand Ménage | Aide ▸ Désinstaller |

---

## 4. Raccourcis clavier

| Grille | | Visionneuse | |
|---|---|---|---|
| Entrée / double-clic | ouvrir | ← → | photo précédente / suivante |
| F | favori | Espace | diaporama |
| T | étiquettes | V | afficher les visages |
| N | note / phase | 0 / 1 | ajuster / taille réelle |
| S | photos similaires | Entrée | plein écran |
| Suppr | corbeille | I | panneau d'informations |
| Ctrl + molette | taille des miniatures | Échap | quitter le plein écran / fermer |
| Ctrl+F | rechercher | | |
| Échap | effacer tous les filtres | | |

---

## 5. Où sont mes données ?

- Windows : `%APPDATA%\PhotoMaster`
- Mac : `~/Library/Application Support/PhotoMaster`

```
PhotoMaster/
├── app_settings.json
├── models/                 modèles d'IA téléchargés
└── libraries/
    ├── Famille/
    │   ├── database.sqlite  la base intelligente
    │   ├── settings.json    dossiers, seuils
    │   ├── taxonomy.json    catégories
    │   ├── thumbnails/      miniatures
    │   └── faces/           vignettes des visages
    └── Chantiers/ …
```

Formats lus : JPG, PNG, HEIC/HEIF (iPhone), TIFF, WebP, BMP, GIF et RAW (CR2, CR3, NEF, ARW, DNG,
ORF, RW2, RAF… via l'aperçu intégré).
Vidéos : MP4, MOV, M4V, AVI, MTS, 3GP, MKV (lecture intégrée, date et GPS iPhone / Android / DJI).

---

## 6. Technique

- Python + PySide6 (Qt) · base SQLite (mode WAL) · analyse multi-cœur, reprise automatique.
- **Contenu** : CLIP ViT-B/32 (images) + CLIP multilingue (texte français), via sentence-transformers.
  Les étiquettes sont attribuées par comparaison avec les descriptions de la taxonomie ; la
  recherche par le sens compare votre phrase aux photos.
- **Visages** : YuNet (détection) + SFace (reconnaissance), modèles ONNX d'OpenCV. Le modèle SFace
  (≈ 37 Mo) est téléchargé automatiquement à l'installation (ou au premier lancement).
- **Doublons** : empreinte MD5 (exacts), hachage perceptuel pHash + similarité CLIP (quasi-doublons).
- **Qualité** : variance du laplacien (flou), luminosité moyenne, pixels brûlés.
- **Texte** : RapidOCR (ONNX, modèles inclus, hors ligne). **Plans PDF** : pypdfium2.
- **Lieux** : géocodage inverse hors ligne GeoNames (communes > 1000 hab.) + sommets et sites connus
  + vos lieux personnalisés.
- **Carte** : Leaflet + IGN Géoplateforme (photo aérienne, Plan IGN, 1950-1965, cadastre),
  OpenStreetMap, Esri (fonds de carte en ligne). **Vue 360°** : Pannellum (inclus).
- **Provenance** : nom de fichier, dossier, marque / modèle et logiciel EXIF. **Copies reçues** : pHash.
- **Météo** : Open-Meteo (archives et prévisions), mise en cache dans la base.
- **Voix** : faster-whisper (modèle « small », hors ligne). **Rédaction** : llama-cpp-python +
  Qwen2.5-3B-Instruct (GGUF, option).
- **Floutage** : YuNet (visages) + lecture des plaques françaises (OCR). **Timelapse** : recalage ORB +
  homographie (OpenCV).
- **Description en phrase** (option, désactivée par défaut) : rédigée à partir des éléments
  reconnus (étiquettes, lieu, date, personnes, couleurs).

Sans le module d'IA, tout fonctionne sauf les étiquettes automatiques et la recherche par le sens :
la recherche se fait alors par mots-clés (vos étiquettes, notes, noms de fichiers, lieux) et la
recherche par image utilise une comparaison visuelle simple.

### Tests
```
python tests/test_core.py                               # cœur (sans interface)
python tests/test_v2.py                                 # fonctions de la version 2
QT_QPA_PLATFORM=offscreen python tests/test_ui.py       # interface + captures
QT_QPA_PLATFORM=offscreen python tests/test_ui_v2.py    # interface V2 + captures
python tests/test_v3.py                                 # fonctions de la version 3
QT_QPA_PLATFORM=offscreen python tests/test_ui_v3.py    # interface V3 + captures
python tests/test_v31.py                                # fonctions de la version 3.1
QT_QPA_PLATFORM=offscreen python tests/test_ui_v31.py   # interface V3.1 + captures
```
