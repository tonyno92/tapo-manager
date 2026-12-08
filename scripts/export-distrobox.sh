#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DESKTOP_FILE="$PROJECT_DIR/tapo-manager.desktop"
BIN_TARGET="$PROJECT_DIR/.venv/bin/tapo-manager"
HOST_HOME="${DISTROBOX_HOST_HOME:-$HOME}"
HOST_BIN_DIR="$HOST_HOME/.local/bin"
HOST_APPS_DIR="$HOST_HOME/.local/share/applications"
DELETE_MODE=false

usage() {
  cat <<USAGE
Uso: $0 [OPZIONI]

Esporta (o rimuove) Tapo Camera Manager nel menu applicazioni e nella CLI dell'host.
Va eseguito DENTRO il container Distrobox.

Opzioni:
  -d, --delete, --remove   Rimuove l'app dal menu applicazioni e il comando CLI dall'host
  -h, --help               Mostra questo aiuto
USAGE
}

for arg in "$@"; do
  case "$arg" in
    -d|--delete|--remove) DELETE_MODE=true ;;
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

if ! command -v distrobox-export >/dev/null 2>&1; then
  echo "Errore: esegui questo script DENTRO il container Distrobox." >&2
  exit 1
fi

write_desktop_file() {
  cat <<DESKTOP > "$DESKTOP_FILE"
[Desktop Entry]
Type=Application
Name=Tapo Camera Manager
Comment=Gestione telecamere Tapo in LAN con pytapo
Exec=$BIN_TARGET
Icon=camera-video
Terminal=false
Categories=Network;Utility;Video;
DESKTOP
}

if [[ "$DELETE_MODE" == true ]]; then
  echo "==> Rimozione applicazione dal menu e comando CLI dall'host..."
  if [[ ! -f "$DESKTOP_FILE" ]]; then
    write_desktop_file
  fi

  distrobox-export --app "$DESKTOP_FILE" --delete >/dev/null 2>&1 || true
  distrobox-export --bin "$BIN_TARGET" --export-path "$HOST_BIN_DIR" --delete >/dev/null 2>&1 || true

  rm -f "$DESKTOP_FILE"
  rm -f "$HOST_APPS_DIR"/*tapo-manager*.desktop
  if [[ -f "$HOST_BIN_DIR/tapo-manager" ]] && grep -q "distrobox" "$HOST_BIN_DIR/tapo-manager" 2>/dev/null; then
    rm -f "$HOST_BIN_DIR/tapo-manager"
  fi
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOST_APPS_DIR" >/dev/null 2>&1 || true

  echo "Applicazione e comando CLI 'tapo-manager' rimossi dall'host ($HOST_HOME)."
  exit 0
fi

if [[ ! -x "$BIN_TARGET" ]]; then
  echo "Errore: $BIN_TARGET non trovato. Esegui prima: $PROJECT_DIR/scripts/install.sh" >&2
  exit 1
fi

mkdir -p "$HOST_BIN_DIR"
write_desktop_file

distrobox-export --app "$DESKTOP_FILE"
distrobox-export --bin "$BIN_TARGET" --export-path "$HOST_BIN_DIR"

echo "Esportazione completata verso la home dell'host ($HOST_HOME)."
echo "Menu applicazioni : Tapo Camera Manager"
echo "Comando CLI       : tapo-manager (in $HOST_BIN_DIR)"