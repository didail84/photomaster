#!/bin/bash
# Fabrique PhotoMaster.app (dans dist/) avec PyInstaller. À lancer après Installer_Mac.command.
cd "$(dirname "$0")"
source .venv/bin/activate
pip install pyinstaller
pyinstaller --noconfirm photomaster.spec
echo "Le logiciel est dans dist/PhotoMaster.app"
