#!/bin/bash
# Installation de PhotoMaster 3.1 (macOS) — double-cliquez sur ce fichier
# (la 1re fois : clic droit ▸ Ouvrir, puis « Ouvrir »).
cd "$(dirname "$0")"
DIR="$(pwd)"
echo "============================================================"
echo "  Installation de PhotoMaster 3.1 (macOS)"
echo "============================================================"

stop() { echo; echo "[ERREUR] $1"; echo "Faites une capture de cette fenêtre si l'erreur revient."; read -p "Entrée pour fermer…"; exit 1; }

# ---------------------------------------------------------------- 1. Python
PY=""
for c in python3.12 python3.11 python3.13 python3; do
  if command -v $c >/dev/null 2>&1; then PY=$c; break; fi
done
[ -z "$PY" ] && stop "Python 3 est introuvable. Installez Python 3.12 depuis https://www.python.org/downloads/macos/ (fichier « macOS 64-bit universal2 installer », compatible macOS 12), puis relancez ce fichier."
echo "[1/6] Python utilisé : $($PY --version)"

ARCH="$(uname -m)"
CONSTR=""
if [ "$ARCH" = "x86_64" ]; then
  # Mac Intel (ex. MacBook Pro 2011) : versions figées encore publiées pour ces Mac
  CONSTR="-c constraints-mac-intel.txt"
  echo "      Mac Intel détecté : versions compatibles (PyTorch 2.2.2, NumPy 1.x…)."
fi
echo "      macOS $(sw_vers -productVersion 2>/dev/null)"

# ---------------------------------------------------------------- 2. environnement
if [ ! -d .venv ]; then
  echo "[2/6] Création de l'environnement Python…"
  $PY -m venv .venv || stop "Création de l'environnement impossible."
else
  echo "[2/6] Environnement Python déjà présent : mise à jour."
fi
source .venv/bin/activate
python -m pip install --upgrade pip >/dev/null

# ---------------------------------------------------------------- 3. composants de base
echo "[3/6] Installation des composants de base (5 à 15 minutes)…"
pip install --prefer-binary -r requirements.txt $CONSTR || stop "L'installation des composants a échoué. Vérifiez la connexion Internet puis relancez."

# ---------------------------------------------------------------- 4. IA (contenu + voix)
echo
read -p "[4/6] Installer l'IA de reconnaissance du contenu et des notes vocales (recommandé, ≈ 1,5 Go) ? [O/n] " IA
if [ "$IA" != "n" ] && [ "$IA" != "N" ]; then
  pip install --prefer-binary "sentence-transformers>=2.7" $CONSTR || echo "[ATTENTION] IA du contenu non installée : la recherche se fera par mots-clés."
  pip install --prefer-binary "faster-whisper>=1.0" $CONSTR || echo "[ATTENTION] Transcription vocale non installée : les mémos restent écoutables."
  echo "Téléchargement des modèles d'IA (une seule fois)…"
  python -m photomaster.download_models
fi

# ---------------------------------------------------------------- 5. rédaction IA (facultatif)
echo
echo "[5/6] Rédaction des comptes rendus par IA locale : facultatif, ≈ 2 Go."
echo "      Sur un Mac ancien, Gemini est plus rapide et ne demande rien à installer"
echo "      (Réglages ▸ Ordinateur et IA)."
read -p "      Installer la rédaction par IA locale ? [o/N] " RED
if [ "$RED" = "o" ] || [ "$RED" = "O" ]; then
  if [ "$ARCH" = "x86_64" ]; then
    # Mac Intel : pas de paquet tout prêt → compilation, sans accélération Metal (non gérée par ces Mac)
    if ! xcode-select -p >/dev/null 2>&1; then
      echo "[ATTENTION] Il faut d'abord les outils de développement d'Apple :"
      echo "            tapez  xcode-select --install  dans le Terminal, acceptez, puis relancez ce fichier."
      echo "            (En attendant, utilisez Gemini : Réglages ▸ Ordinateur et IA.)"
    else
      echo "      Compilation pour Mac Intel (10 à 30 minutes)…"
      CMAKE_ARGS="-DGGML_METAL=OFF -DGGML_NATIVE=OFF -DGGML_AVX=ON -DGGML_AVX2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF" \
        pip install --no-cache-dir "llama-cpp-python>=0.3" $CONSTR \
        || echo "[ATTENTION] La rédaction IA n'a pas pu être installée : utilisez Gemini, le reste fonctionne normalement."
    fi
  else
    CMAKE_ARGS="-DGGML_METAL=ON" pip install -r requirements-redaction.txt \
      || echo "[ATTENTION] La rédaction IA n'a pas pu être installée : le reste fonctionne normalement."
  fi
fi

# ---------------------------------------------------------------- 6. application dans ~/Applications
echo
echo "[6/6] Création de l'application PhotoMaster…"
APP="$HOME/Applications/PhotoMaster.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp photomaster/assets/icon.icns "$APP/Contents/Resources/icon.icns"
cat > "$APP/Contents/MacOS/PhotoMaster" <<EOS
#!/bin/bash
cd "$DIR"
exec "$DIR/.venv/bin/python" "$DIR/main.py"
EOS
chmod +x "$APP/Contents/MacOS/PhotoMaster"
cat > "$APP/Contents/Info.plist" <<EOS
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>PhotoMaster</string>
<key>CFBundleDisplayName</key><string>PhotoMaster</string>
<key>CFBundleIdentifier</key><string>fr.didail84.photomaster</string>
<key>CFBundleVersion</key><string>3.2.0</string>
<key>CFBundleShortVersionString</key><string>3.2.0</string>
<key>CFBundleExecutable</key><string>PhotoMaster</string>
<key>CFBundleIconFile</key><string>icon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSMicrophoneUsageDescription</key><string>Enregistrer des notes vocales de chantier</string>
<key>NSLocalNetworkUsageDescription</key><string>Recevoir les photos du téléphone par le Wi-Fi</string>
</dict></plist>
EOS
chmod +x Desinstaller_Mac.command lancer_mac.command 2>/dev/null
python -m photomaster.install_info

echo
echo "============================================================"
echo "  Installation terminée."
echo "  PhotoMaster est dans le dossier Applications de votre compte"
echo "  (~/Applications). Vous pouvez le glisser dans le Dock."
echo "  Premier lancement conseillé : Outils ▸ Vérifier mon installation."
echo "  Désinstaller : Aide ▸ Désinstaller, ou Desinstaller_Mac.command"
echo "============================================================"
read -p "Entrée pour fermer…"
