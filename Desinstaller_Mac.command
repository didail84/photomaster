#!/bin/bash
# Désinstallation de PhotoMaster (macOS).
#   --garder-donnees : garde étiquettes, visages, chantiers… (pour réinstaller plus tard)
#   --tout           : met aussi les données à la Corbeille (après une sauvegarde .zip dans Documents)
# Les photos ne sont JAMAIS touchées. Tout part à la Corbeille (sauf .venv, recréable).
main() {
  cd "$(dirname "$0")" || exit 1
  DIR="$(pwd)"
  DATA="$HOME/Library/Application Support/PhotoMaster"
  APP="$HOME/Applications/PhotoMaster.app"
  MODE=""
  for a in "$@"; do
    case "$a" in --tout) MODE="tout" ;; --garder-donnees) MODE="garder" ;; esac
  done
  echo "============================================================"
  echo "  Désinstallation de PhotoMaster"
  echo "============================================================"
  if [ ! -f "$DIR/main.py" ] || [ ! -f "$DIR/photomaster/__init__.py" ]; then
    echo "Ce dossier ne ressemble pas à PhotoMaster : rien n'est fait."; read -p "Entrée pour fermer…"; exit 1
  fi
  echo "Programme : $DIR"
  echo "Données   : $DATA"
  echo "Vos photos ne sont pas touchées."
  echo
  if [ -z "$MODE" ]; then
    read -p "Garder vos données PhotoMaster (étiquettes, visages, chantiers, journal) ? [O/n] " r
    case "$r" in n|N) MODE="tout" ;; *) MODE="garder" ;; esac
    read -p "Confirmer la désinstallation de PhotoMaster ? [o/N] " ok
    case "$ok" in o|O|y|Y) ;; *) echo "Annulé : rien n'a été modifié."; read -p "Entrée pour fermer…"; exit 0 ;; esac
  fi

  corbeille() {
    [ -e "$1" ] || return 0
    local base dest k
    base="$(basename "$1")"
    dest="$HOME/.Trash/$base"
    k=1
    while [ -e "$dest" ]; do dest="$HOME/.Trash/$base $k"; k=$((k+1)); done
    mv "$1" "$dest" 2>/dev/null || echo "   (impossible de mettre à la Corbeille : $1)"
  }

  echo "[1/4] Fermeture de PhotoMaster…"
  sleep 1
  pkill -f "$DIR/main.py" 2>/dev/null
  sleep 1

  echo "[2/4] Application ~/Applications/PhotoMaster.app…"
  corbeille "$APP"

  if [ "$MODE" = "tout" ] && [ -d "$DATA" ]; then
    echo "[3/4] Sauvegarde puis mise à la Corbeille des données…"
    ZIP="$HOME/Documents/PhotoMaster - sauvegarde $(date +%Y-%m-%d\ %Hh%M).zip"
    if (cd "$HOME/Library/Application Support" && zip -r -q "$ZIP" "PhotoMaster" \
          -x "PhotoMaster/models/*" "*/thumbnails/*" "*/faces/*" "*/cache/*"); then
      echo "   Sauvegarde : $ZIP"
      corbeille "$DATA"
    else
      echo "   Sauvegarde impossible : les données sont GARDÉES par sécurité."
    fi
  else
    echo "[3/4] Données gardées : $DATA"
    rm -f "$DATA/installation.json"
  fi

  echo "[4/4] Programme…"
  rm -rf "$DIR/.venv"
  corbeille "$DIR"

  echo
  echo "============================================================"
  echo "  PhotoMaster est désinstallé."
  [ "$MODE" != "tout" ] && echo "  Vos données sont gardées : une réinstallation les retrouvera."
  echo "  Tout est dans la Corbeille tant que vous ne la videz pas."
  echo "============================================================"
  read -p "Entrée pour fermer…"
  exit 0
}
main "$@"; exit
