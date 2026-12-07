#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DESKTOP_FILE="$PROJECT_DIR/tapo-manager.desktop"
HOST_HOME="${DISTROBOX_HOST_HOME:-$HOME}"
HOST_BIN_DIR="$HOST_HOME/.local/bin"

if ! command -v distrobox-export >/dev/null 2>&1; then
  echo "Errore: esegui questo script DENTRO il container Distrobox." >&2
  exit 1
fi

mkdir -p "$HOST_BIN_DIR"

cat <<DESKTOP > "$DESKTOP_FILE"
[Desktop Entry]
Type=Application
Name=Tapo Camera Manager
Comment=Gestione telecamere Tapo in LAN con pytapo
Exec=$PROJECT_DIR/scripts/run.sh
Icon=camera-video
Terminal=false
Categories=Network;Utility;Video;
DESKTOP

distrobox-export --app "$DESKTOP_FILE"
distrobox-export --bin "$PROJECT_DIR/scripts/run.sh" --export-path "$HOST_BIN_DIR"

echo "Esportazione completata verso la home dell'host ($HOST_HOME)."
echo "Ora trovi 'Tapo Camera Manager' nel menu applicazioni di Fedora."
