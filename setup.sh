#!/usr/bin/env bash
# Arrête le script dès qu'une commande échoue, qu'une variable manque ou qu'un pipe échoue.
set -euo pipefail
# Se place dans le dossier du script afin que les commandes fonctionnent depuis tout dossier.
cd "$(dirname "$0")"
# Lit la sous-commande et le profil avant toute installation ou exécution.
COMMAND="${1:-install}"
PROFILE=""
RUN_ARGS=()
if [[ "$COMMAND" == "run" ]]; then
  shift
  if [[ $# -gt 0 && "$1" == "--profile" ]]; then
    if [[ $# -lt 2 ]]; then
      echo "Usage: ./setup.sh run [profil] [options main.py]" >&2
      exit 2
    fi
    PROFILE="$2"
    shift 2
  elif [[ $# -gt 0 && "$1" != -* ]]; then
    PROFILE="$1"
    shift
  else
    PROFILE="${BLOG_PROFILE:-}"
  fi
  if [[ -n "$PROFILE" ]]; then
    if [[ ! "$PROFILE" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]]; then
      echo "Nom de profil invalide: $PROFILE" >&2
      exit 2
    fi
    if [[ ! -f ".env.$PROFILE" ]]; then
      echo "Profil '$PROFILE' introuvable : le fichier .env.$PROFILE n'existe pas." >&2
      exit 2
    fi
    export BLOG_PROFILE="$PROFILE"
  fi
  RUN_ARGS=("$@")
fi
# Définit le chemin de l'environnement virtuel isolé du projet.
VENV_DIR=".venv"
# Choisit l'interpréteur Python installé sur le système.
PYTHON="${PYTHON:-python3}"
# Crée l'environnement virtuel seulement s'il n'existe pas déjà.
if [[ ! -x "$VENV_DIR/bin/python" && ! -x "$VENV_DIR/Scripts/python.exe" ]]; then
  "$PYTHON" -m venv "$VENV_DIR"
fi
# Définit l'interpréteur de projet à utiliser pour toutes les commandes.
if [[ -x "$VENV_DIR/Scripts/python.exe" ]]; then
  # Windows crée l'interpréteur sous Scripts, y compris depuis Git Bash.
  VENV_PYTHON="$VENV_DIR/Scripts/python.exe"
else
  # Linux, macOS et WSL placent l'interpréteur sous bin.
  VENV_PYTHON="$VENV_DIR/bin/python"
fi
# Met pip à jour puis installe les bibliothèques nécessaires au scénario.
"$VENV_PYTHON" -m pip install --upgrade pip
"$VENV_PYTHON" -m pip install -r requirements.txt
# Exécute la sous-commande demandée.
case "$COMMAND" in
  install)
    # Signale la fin de l'installation et le chemin d'activation.
    echo "Environnement prêt. Activez-le avec: source $VENV_DIR/bin/activate"
    ;;
  run)
    # Exécute le pipeline avec le profil sélectionné ou le .env par défaut.
    if [[ -n "$PROFILE" ]]; then
      exec "$VENV_PYTHON" main.py --profile "$PROFILE" "${RUN_ARGS[@]}"
    fi
    exec "$VENV_PYTHON" main.py "${RUN_ARGS[@]}"
    ;;
  test-module)
    # Exige un nom ou numéro de module pour le test isolé.
    if [[ $# -lt 2 ]]; then
      echo "Usage: ./setup.sh test-module <numero_ou_nom> [--mock]" >&2
      exit 2
    fi
    # Le mode mock évite toute interaction réseau et est recommandé pour les tests.
    exec "$VENV_PYTHON" main.py --module "$2" --mock "${@:3}"
    ;;
  *)
    # Les commandes inconnues sont refusées avec les choix disponibles.
    echo "Commande inconnue: $COMMAND (choix: install, run, test-module)" >&2
    exit 2
    ;;
esac
