#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_BIN="$PROJECT_DIR/.venv/bin/tapo-manager"
APP_ARGS=()

for arg in "$@"; do
  case "$arg" in
    --x11)
      export QT_QPA_PLATFORM="xcb"
      ;;
    *)
      APP_ARGS+=("$arg")
      ;;
  esac
done

if [[ ! -x "$VENV_BIN" ]]; then
  echo "Errore: ambiente Python isolato non trovato in $PROJECT_DIR/.venv" >&2
  echo "Esegui prima: $PROJECT_DIR/scripts/install.sh" >&2
  exit 1
fi

export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland;xcb}"
exec "$VENV_BIN" "${APP_ARGS[@]}"
