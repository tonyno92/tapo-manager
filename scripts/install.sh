#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"
DEV_MODE=false
SKIP_APT=false

usage() {
  cat <<USAGE
Uso: $0 [OPZIONI]

Configura le dipendenze di sistema (Ubuntu/Debian) e l'ambiente Python isolato (.venv).

Opzioni:
      --dev        Installa anche gli strumenti di sviluppo (ruff, pytest)
      --skip-apt   Salta apt-get (utile su host non Ubuntu/Debian)
  -h, --help       Mostra questo aiuto
USAGE
}

for arg in "$@"; do
  case "$arg" in
    --dev) DEV_MODE=true ;;
    --skip-apt) SKIP_APT=true ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Opzione non riconosciuta: $arg" >&2
      usage
      exit 1
      ;;
  esac
done

echo "==> Directory progetto: $PROJECT_DIR"

if [[ "$SKIP_APT" == false ]] && command -v apt-get >/dev/null 2>&1; then
  echo "==> Installazione pacchetti di sistema (Ubuntu/Debian)..."
  sudo apt-get update
  sudo apt-get install -y \
    python3 python3-venv python3-pip \
    iproute2 \
    libxcb-cursor0 libxcb-xinerama0 libxcb-icccm4 libxcb-image0 \
    libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 \
    libxcb-xfixes0 libxcb-xkb1 libxkbcommon0 libxkbcommon-x11-0 \
    libwayland-client0 libwayland-cursor0 libwayland-egl1 \
    libegl1 libgl1 libfontconfig1 libdbus-1-3 libsecret-1-0
else
  echo "==> Passo apt saltato."
fi

echo "==> Creazione ambiente Python isolato in $VENV_DIR..."
python3 -m venv "$VENV_DIR"

"$VENV_DIR/bin/python" -m pip install --upgrade pip setuptools wheel

if [[ "$DEV_MODE" == true ]]; then
  echo "==> Installazione in modalità sviluppo (editable + [dev])..."
  "$VENV_DIR/bin/pip" install -e "$PROJECT_DIR[dev]"
else
  echo "==> Installazione pacchetto in .venv..."
  "$VENV_DIR/bin/pip" install -e "$PROJECT_DIR"
fi

echo "==> Verifica moduli..."
"$VENV_DIR/bin/python" -m py_compile "$PROJECT_DIR"/src/tapo_manager/*.py
"$VENV_DIR/bin/python" -c "import tapo_manager, pytapo, PySide6; print('OK:', tapo_manager.__version__)"

echo ""
echo "Installazione completata!"
echo "Avvia l'app con: $PROJECT_DIR/scripts/run.sh"
