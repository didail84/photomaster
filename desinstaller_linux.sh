#!/bin/bash
# Désinstallation de PhotoMaster (Linux). Options : --garder-donnees | --tout
# Les photos ne sont JAMAIS touchées. Tout part à la corbeille (gio trash) quand c'est possible.
main() {
  cd "$(dirname "$0")" || exit 1
  DIR="$(pwd)"
  DATA="${XDG_DATA_HOME:-$HOME/.local/share}/PhotoMaster"
  MODE=""
  for a in "$@"; do case "$a" in --tout) MODE="tout" ;; --garder-donnees) MODE="garder" ;; esac; done
  if [ ! -f "$DIR/main.py" ] || [ ! -f "$DIR/photomaster/__init__.py" ]; then
    echo "Ce dossier ne ressemble pas à PhotoMaster : rien n'est fait."; exit 1
  fi
  echo "Désinstallation de PhotoMaster — programme : $DIR — données : $DATA"
  if [ -z "$MODE" ]; then
    read -p "Garder vos données PhotoMaster ? [O/n] " r
    case "$r" in n|N) MODE="tout" ;; *) MODE="garder" ;; esac
    read -p "Confirmer ? [o/N] " ok
    case "$ok" in o|O|y|Y) ;; *) echo "Annulé."; exit 0 ;; esac
  fi
  corbeille() { [ -e "$1" ] || return 0; gio trash "$1" 2>/dev/null || rm -rf "$1"; }
  pkill -f "$DIR/main.py" 2>/dev/null
  rm -f "$HOME/.local/share/applications/photomaster.desktop"
  if [ "$MODE" = "tout" ] && [ -d "$DATA" ]; then
    ZIP="$HOME/PhotoMaster - sauvegarde $(date +%Y-%m-%d_%Hh%M).zip"
    if (cd "$(dirname "$DATA")" && zip -r -q "$ZIP" "PhotoMaster" -x "PhotoMaster/models/*" "*/thumbnails/*" \
          "*/faces/*" "*/cache/*"); then
      echo "Sauvegarde : $ZIP"; corbeille "$DATA"
    else
      echo "Sauvegarde impossible : données gardées."
    fi
  else
    rm -f "$DATA/installation.json"
  fi
  rm -rf "$DIR/.venv"
  corbeille "$DIR"
  echo "PhotoMaster est désinstallé."
  exit 0
}
main "$@"; exit
