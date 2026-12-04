#!/bin/bash
# Installation de PhotoMaster 3.1 (Linux : Ubuntu, Debian, Mint…) — bash Installer_Linux.sh
cd "$(dirname "$0")"
DIR="$(pwd)"
stop() { echo "[ERREUR] $1"; exit 1; }
PY=""
for c in python3.12 python3.11 python3.13 python3; do command -v $c >/dev/null 2>&1 && { PY=$c; break; }; done
[ -z "$PY" ] && stop "Python 3 introuvable : sudo apt install python3 python3-venv"
echo "[1/5] Python : $($PY --version)"
[ -d .venv ] || $PY -m venv .venv || stop "Environnement impossible : sudo apt install python3-venv"
source .venv/bin/activate
python -m pip install --upgrade pip >/dev/null
echo "[2/5] Composants de base…"
pip install --prefer-binary -r requirements.txt || stop "Installation des composants impossible (Internet ?)."
read -p "[3/5] IA du contenu et des notes vocales (≈ 1,5 Go) ? [O/n] " IA
if [ "$IA" != "n" ] && [ "$IA" != "N" ]; then
  pip install --prefer-binary "sentence-transformers>=2.7" || echo "[ATTENTION] IA du contenu non installée."
  pip install --prefer-binary "faster-whisper>=1.0" || echo "[ATTENTION] Transcription non installée."
  python -m photomaster.download_models
fi
read -p "[4/5] Rédaction par IA locale (facultatif, ≈ 2 Go) ? [o/N] " RED
if [ "$RED" = "o" ] || [ "$RED" = "O" ]; then
  pip install -r requirements-redaction.txt || echo "[ATTENTION] Rédaction IA non installée."
fi
echo "[5/5] Entrée dans le menu des applications…"
chmod +x lancer_linux.sh desinstaller_linux.sh
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/photomaster.desktop" <<EOS
[Desktop Entry]
Type=Application
Name=PhotoMaster
Comment=Photothèque intelligente, 100 % locale
Exec="$DIR/lancer_linux.sh"
Icon=$DIR/photomaster/assets/icon.png
Terminal=false
Categories=Graphics;Photography;
EOS
python -m photomaster.install_info
echo "Installation terminée : PhotoMaster est dans le menu des applications."
