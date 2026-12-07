#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER_NAME="tapo-ubuntu24"
IMAGE="ubuntu:24.04"
CUSTOM_HOME=""
DEV_MODE=false
RECREATE=false

usage() {
  cat <<USAGE
Uso: $0 [OPZIONI]

Crea il container Distrobox (Ubuntu 24.04) e installa l'ambiente Python isolato.

Opzioni:
  -H, --home <PERCORSO>   HOME personalizzata del container.
                          Se omessa, coincide con la cartella del progetto:
                          $PROJECT_DIR
  -n, --name <NOME>       Nome del container Distrobox (default: $CONTAINER_NAME)
      --dev               Installa anche gli strumenti di sviluppo (ruff, pytest)
      --recreate          Elimina e ricrea il container se esiste già
  -h, --help              Mostra questo aiuto
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -H|--home)
      if [[ $# -lt 2 || -z "$2" ]]; then
        echo "Errore: --home richiede un percorso valido." >&2
        exit 1
      fi
      CUSTOM_HOME="$2"
      shift 2
      ;;
    -n|--name)
      if [[ $# -lt 2 || -z "$2" ]]; then
        echo "Errore: --name richiede un nome valido." >&2
        exit 1
      fi
      CONTAINER_NAME="$2"
      shift 2
      ;;
    --dev)
      DEV_MODE=true
      shift
      ;;
    --recreate)
      RECREATE=true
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

if ! command -v distrobox >/dev/null 2>&1; then
  echo "Errore: 'distrobox' non trovato. Esegui questo script dall'host (es. Fedora 45)." >&2
  exit 1
fi

if [[ -n "$CUSTOM_HOME" ]]; then
  CONTAINER_HOME="$(realpath -m "$CUSTOM_HOME")"
else
  CONTAINER_HOME="$PROJECT_DIR"
fi

mkdir -p "$CONTAINER_HOME"

echo "==> Directory progetto : $PROJECT_DIR"
echo "==> Container          : $CONTAINER_NAME ($IMAGE)"
echo "==> HOME del container : $CONTAINER_HOME"

if distrobox list --no-color | awk -F'|' 'NR>1 {gsub(/^ +| +$/, "", $2); print $2}' | grep -Fxq "$CONTAINER_NAME"; then
  if [[ "$RECREATE" == true ]]; then
    echo "==> Rimozione container esistente '$CONTAINER_NAME'..."
    distrobox rm -f "$CONTAINER_NAME"
  else
    echo "Errore: il container '$CONTAINER_NAME' esiste già. Usa --recreate oppure --name." >&2
    exit 1
  fi
fi

CREATE_ARGS=(
  create
  --name "$CONTAINER_NAME"
  --image "$IMAGE"
  --home "$CONTAINER_HOME"
  --yes
)

# Se la home personalizzata è diversa dal progetto, monta il progetto nello stesso percorso
if [[ "$CONTAINER_HOME" != "$PROJECT_DIR" ]]; then
  CREATE_ARGS+=(--volume "$PROJECT_DIR:$PROJECT_DIR:rw")
fi

echo "==> Creazione container Distrobox..."
distrobox "${CREATE_ARGS[@]}"

INSTALL_ARGS=()
if [[ "$DEV_MODE" == true ]]; then
  INSTALL_ARGS+=(--dev)
fi

echo "==> Installazione dipendenze e ambiente Python isolato nel container..."
distrobox enter "$CONTAINER_NAME" -- "$PROJECT_DIR/scripts/install.sh" "${INSTALL_ARGS[@]}"

echo ""
echo "Setup completato!"
echo "Per avviare l'app da host: distrobox enter $CONTAINER_NAME -- $PROJECT_DIR/scripts/run.sh"
