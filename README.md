# Tapo Camera Manager (`pytapo` + `PySide6`)

Applicativo desktop Linux per rilevare, autenticare e gestire telecamere TP-Link Tapo in LAN tramite [`pytapo`](https://github.com/JurajNyiri/pytapo).
Pensato per girare in un **ambiente Python isolato (`venv`)**, con supporto nativo per **Distrobox (Ubuntu 24.04)** su host **Fedora 45** (Wayland / XWayland).

## Funzionalità principali

- **Scansione LAN asincrona:** probe TCP (`443`, `2020`, `554`, `8800`), WS-Discovery ONVIF, verifica endpoint Tapo e lookup MAC/Vendor.
- **Dashboard sicura:** salvataggio metadati in `cameras.json` (nessuna password in chiaro) e credenziali nel portachiavi di sistema (`keyring` con fallback cifrato `Fernet`).
- **Controlli `pytapo`:** stato Online/Offline, info dispositivo leggibili, LED, Privacy Mode, Motion Detection, Allarme, Visione Notturna, PTZ/Preset e **Riavvio con conferma**.

---

## 1. Setup per l'uso

```bash
git clone https://github.com/tonyno92/tapo-manager.git
cd tapo-manager
```

### Con Distrobox Ubuntu 24.04 (Fedora 45 — consigliato)

Esegui sull'host Fedora:

```bash
# Default: la HOME del container coincide con la cartella del progetto
./scripts/setup-container.sh

# Oppure: specifica una HOME personalizzata per il container
./scripts/setup-container.sh --home ~/containers/tapo-home
```

Avvio dall'host:

```bash
distrobox enter tapo-ubuntu24 -- ./scripts/run.sh
```

*(Opzionale) Aggiungi l'icona al menu applicazioni e il comando `tapo-manager` in `~/.local/bin`:*

```bash
distrobox enter tapo-ubuntu24 -- ./scripts/export-distrobox.sh
```

### Su Linux nativo (senza Distrobox)

```bash
./scripts/install.sh             # Ubuntu / Debian (include pacchetti apt Qt6/Wayland)
./scripts/install.sh --skip-apt  # Altre distro (es. Fedora, crea solo .venv)
./scripts/run.sh
```

---

## 2. Setup per lo sviluppo

Installa il progetto in modalità *editable* (`-e`) con `ruff` e `pytest` dentro l'ambiente isolato `.venv`:

```bash
# Con Distrobox (da Fedora)
./scripts/setup-container.sh --dev
distrobox enter tapo-ubuntu24

# Oppure direttamente nell'ambiente locale/container
./scripts/install.sh --dev --skip-apt
```

Attiva il `.venv` e usa gli strumenti di controllo:

```bash
source .venv/bin/activate
ruff check src
python -m py_compile src/tapo_manager/*.py
pytest
tapo-manager
```

---

## 3. Pulizia e disinstallazione

Rimuovi solo l'app dal menu e il comando CLI `tapo-manager` dall'host:

```bash
distrobox enter tapo-ubuntu24 -- ./scripts/export-distrobox.sh --delete
```

Disinstallazione completa (app esportate, container Distrobox, `.venv` e cache Python):

```bash
# Mantiene configurazioni e credenziali salvate
./scripts/uninstall.sh

# Elimina tutto, incluse config, credenziali (keyring/vault) e file HOME del container
./scripts/uninstall.sh --purge-data
```

Se hai usato `--name` o `--home` personalizzati:

```bash
./scripts/uninstall.sh --name mio-container --home ~/containers/tapo-home --purge-data
```

---

## 4. Parametri principali degli script

| Script | Parametro | Effetto |
| :--- | :--- | :--- |
| `setup-container.sh` | `-H, --home <dir>` | Imposta la HOME del container (default: cartella del progetto) |
| `setup-container.sh` | `-n, --name <nome>` | Nome del container Distrobox (default: `tapo-ubuntu24`) |
| `setup-container.sh` | `--dev` | Installa anche gli strumenti dev (`ruff`, `pytest`) |
| `setup-container.sh` | `--recreate` | Elimina e ricrea il container se già esistente |
| `install.sh` | `--dev` | Installazione *editable* con dipendenze dev |
| `install.sh` | `--skip-apt` | Salta `apt-get` su distro non Debian/Ubuntu |
| `run.sh` | `--x11` | Forza XWayland (`QT_QPA_PLATFORM=xcb`) in caso di problemi Wayland |
| `export-distrobox.sh` | `-d, --delete` | Rimuove launcher `.desktop` e comando CLI dall'host |
| `uninstall.sh` | `--purge-data` | Cancella anche `cameras.json`, credenziali e file HOME del container |
| `uninstall.sh` | `-y, --yes` | Esegue la disinstallazione senza chiedere conferma |

---

## Note su `pytapo`

- **Firmware tradizionali:** usa le credenziali del **Camera Account** (app Tapo → *Impostazioni avanzate → Account telecamera*).
- **Firmware recenti (SPAKE2+ / TPAP):** usa `admin` come username e la **password dell'account Cloud TP-Link** (compilando eventualmente *Cloud Password*).