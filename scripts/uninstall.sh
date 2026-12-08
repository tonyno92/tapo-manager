#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER_NAME="tapo-ubuntu24"
CUSTOM_HOME=""
PURGE_DATA=false
AUTO_YES=false

usage() {
  cat <<USAGE
Uso: $0 [OPZIONI]

Disinstalla Tapo Camera Manager rimuovendo app esportate, container Distrobox,
ambiente virtuale Python (.venv) e cache locali.

Opzioni:
  -n, --name <NOME>       Nome del container Distrobox da rimuovere (default: $CONTAINER_NAME)
  -H, --home <PERCORSO>   Eventuale HOME personalizzata usata per il container
      --purge-data        Rimuove anche configurazioni salvate, credenziali e file della HOME del container
  -y, --yes               Procede senza chiedere conferma
  -h, --help              Mostra questo aiuto
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -n|--name)
      if [[ $# -lt 2 || -z "$2" ]]; then
        echo "Errore: --name richiede un nome valido." >&2
        exit 1
      fi
      CONTAINER_NAME="$2"
      shift 2
      ;;
    -H|--home)
      if [[ $# -lt 2 || -z "$2" ]]; then
        echo "Errore: --home richiede un percorso valido." >&2
        exit 1
      fi
      CUSTOM_HOME="$2"
      shift 2
      ;;
    --purge-data)
      PURGE_DATA=true
      shift
      ;;
    -y|--yes)
      AUTO_YES=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Opzione non riconosciuta: $1" >&2
      usage
      exit 1
      ;;
  esac
done

HOST_HOME="${DISTROBOX_HOST_HOME:-$HOME}"
INSIDE_CONTAINER=false
if [[ -f /run/.containerenv || -f /.dockerenv ]]; then
  INSIDE_CONTAINER=true
fi

echo "==> Riepilogo disinstallazione:"
echo "    - Progetto          : $PROJECT_DIR"
echo "    - App esportate     : $HOST_HOME/.local/share/applications & $HOST_HOME/.local/bin"
if [[ "$INSIDE_CONTAINER" == false ]]; then
  echo "    - Container         : $CONTAINER_NAME (se presente)"
else
  echo "    - Container         : (sei dentro al container: rimozione container da fare sull'host)"
fi
echo "    - Ambiente Python   : $PROJECT_DIR/.venv e cache Python"
if [[ "$PURGE_DATA" == true ]]; then
  echo "    - Dati e segreti    : RIMOZIONE ATTIVA (--purge-data)"
else
  echo "    - Dati e segreti    : Mantenuti (usa --purge-data per eliminarli)"
fi

if [[ "$AUTO_YES" == false ]]; then
  read -r -p "Vuoi continuare con la disinstallazione? [s/N] " REPLY
  if [[ ! "$REPLY" =~ ^[sSyY]$ ]]; then
    echo "Operazione annullata."
    exit 0
  fi
fi

# 1. Rimozione credenziali nel keyring prima di eliminare il .venv (solo con --purge-data)
if [[ "$PURGE_DATA" == true ]]; then
  echo "==> Pulizia configurazioni e credenziali salvate..."
  CONFIG_CANDIDATES=("$HOST_HOME/.config/tapo-manager" "$PROJECT_DIR/.config/tapo-manager")
  if [[ -n "$CUSTOM_HOME" ]]; then
    CONFIG_CANDIDATES+=("$(realpath -m "$CUSTOM_HOME")/.config/tapo-manager")
  fi

  PY_BIN="$PROJECT_DIR/.venv/bin/python"
  if [[ ! -x "$PY_BIN" ]]; then
    PY_BIN="$(command -v python3 || true)"
  fi

  for cfg_dir in "${CONFIG_CANDIDATES[@]}"; do
    if [[ -f "$cfg_dir/cameras.json" && -n "$PY_BIN" ]]; then
      "$PY_BIN" - "$cfg_dir/cameras.json" <<'PY_CLEAN' 2>/dev/null || true
import json, sys
from pathlib import Path
try:
    import keyring
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    for cam in data.get("cameras", []):
        cid = cam.get("camera_id")
        if cid:
            try:
                keyring.delete_password("tapo-manager-linux", str(cid))
            except Exception:
                pass
except Exception:
    pass
PY_CLEAN
    fi
    if [[ -d "$cfg_dir" ]]; then
      rm -rf "$cfg_dir"
      echo "    Rimosso: $cfg_dir"
    fi
  done
fi

# 2. Rimozione app esportate dal menu e CLI
echo "==> Rimozione app dal menu applicazioni e CLI..."
if [[ "$INSIDE_CONTAINER" == true ]]; then
  if command -v distrobox-export >/dev/null 2>&1; then
    "$PROJECT_DIR/scripts/export-distrobox.sh" --delete || true
  fi
elif command -v distrobox >/dev/null 2>&1; then
  if distrobox list --no-color | awk -F'|' 'NR>1 {gsub(/^ +| +$/, "", $2); print $2}' | grep -Fxq "$CONTAINER_NAME"; then
    distrobox enter "$CONTAINER_NAME" -- "$PROJECT_DIR/scripts/export-distrobox.sh" --delete || true
  fi
fi

# Pulizia di sicurezza lato host (anche se il container non esisteva più)
rm -f "$PROJECT_DIR/tapo-manager.desktop"
rm -f "$HOST_HOME/.local/share/applications"/*tapo-manager*.desktop
if [[ -f "$HOST_HOME/.local/bin/tapo-manager" ]] && grep -q "distrobox" "$HOST_HOME/.local/bin/tapo-manager" 2>/dev/null; then
  rm -f "$HOST_HOME/.local/bin/tapo-manager"
fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOST_HOME/.local/share/applications" >/dev/null 2>&1 || true

# 3. Rimozione container Distrobox (solo se eseguito dall'host)
if [[ "$INSIDE_CONTAINER" == false ]] && command -v distrobox >/dev/null 2>&1; then
  if distrobox list --no-color | awk -F'|' 'NR>1 {gsub(/^ +| +$/, "", $2); print $2}' | grep -Fxq "$CONTAINER_NAME"; then
    echo "==> Rimozione container Distrobox '$CONTAINER_NAME'..."
    distrobox rm -f "$CONTAINER_NAME"
  else
    echo "==> Container '$CONTAINER_NAME' non presente (nessuna azione)."
  fi
fi

# 4. Rimozione ambiente virtuale Python e cache
echo "==> Rimozione ambiente virtuale .venv e cache Python..."
rm -rf \
  "$PROJECT_DIR/.venv" \
  "$PROJECT_DIR/build" \
  "$PROJECT_DIR/dist" \
  "$PROJECT_DIR/.pytest_cache" \
  "$PROJECT_DIR/.ruff_cache" \
  "$PROJECT_DIR/src/"*.egg-info
find "$PROJECT_DIR" -maxdepth 4 -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true

# 5. Rimozione file di HOME creati dal container (solo con --purge-data)
if [[ "$PURGE_DATA" == true ]]; then
  echo "==> Rimozione file di runtime della HOME del container..."
  CONTAINER_DOTFILES=(
    ".cache" ".local" ".pki" ".gnupg" ".dbus"
    ".bash_history" ".bash_logout" ".bashrc" ".profile"
    ".lesshst" ".python_history" ".sudo_as_admin_successful"
    ".wget-hsts" ".Xauthority" ".ICEauthority"
  )
  for item in "${CONTAINER_DOTFILES[@]}"; do
    rm -rf "${PROJECT_DIR:?}/$item"
  done
  # Rimuove .config dentro il progetto solo se rimasta vuota
  rmdir "$PROJECT_DIR/.config" 2>/dev/null || true

  if [[ -n "$CUSTOM_HOME" ]]; then
    RESOLVED_CUSTOM="$(realpath -m "$CUSTOM_HOME")"
    if [[ "$RESOLVED_CUSTOM" != "/" && "$RESOLVED_CUSTOM" != "/home" && "$RESOLVED_CUSTOM" != "$HOST_HOME" && "$RESOLVED_CUSTOM" != "$PROJECT_DIR" ]]; then
      if [[ -d "$RESOLVED_CUSTOM" ]]; then
        rm -rf "$RESOLVED_CUSTOM"
        echo "    Rimossa HOME personalizzata del container: $RESOLVED_CUSTOM"
      fi
    fi
  fi
fi

echo ""
echo "Disinstallazione completata!"
if [[ "$INSIDE_CONTAINER" == true ]]; then
  echo "Nota: poiché hai eseguito lo script dentro il container, per rimuovere anche il container esegui dall'host:"
  echo "  distrobox rm -f $CONTAINER_NAME"
fi
echo "I file sorgente del repository sono rimasti intatti in: $PROJECT_DIR"