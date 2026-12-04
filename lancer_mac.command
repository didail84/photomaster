#!/bin/bash
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "PhotoMaster n'est pas installé : lancez d'abord Installer_Mac.command"; read; exit 1
fi
exec .venv/bin/python main.py
