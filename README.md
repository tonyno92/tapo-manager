# Tapo Camera Manager (`pytapo` + `PySide6`)

Applicativo desktop Linux con interfaccia grafica per **rilevare**, **autenticare** e **gestire** telecamere TP-Link Tapo sulla rete locale tramite [`pytapo`](https://github.com/JurajNyiri/pytapo).

Progettato per funzionare in un **ambiente Python isolato (`venv`)**, con supporto pronto per **Distrobox (Ubuntu 24.04)** su host **Fedora 45** (Wayland / XWayland).

---

## Funzionalità principali

- **Rilevamento LAN asincrono:** scansione TCP (`443`, `2020`, `554`, `8800`), sonda multicast ONVIF WS-Discovery, verifica endpoint HTTPS Tapo e lookup MAC/Vendor da tabella ARP.
- **Autenticazione verificata:** aggiunge la telecamera alla Dashboard solo dopo verifica reale con `pytapo.getBasicInfo()`.
- **Archiviazione sicura:** salva i metadati in `~/.config/tapo-manager/cameras.json` senza password in chiaro; le credenziali vengono salvate nel **Secret Service** di sistema (`keyring`) con fallback automatico cifrato (`cryptography.fernet`).
- **Dashboard operativa:** stato Online/Offline, info dispositivo leggibili (modello, firmware, MAC, SD, orario, update), controlli LED, Privacy Mode, Motion Detection, Allarme, Visione Notturna, PTZ/Preset e **Riavvio con conferma**.
- **Diagnostica:** indicatori di caricamento ed esiti in un pannello log dedicato.

---

## Getting Started

### 1. Clona il repository

```bash
git clone https://github.com/<TUO_USERNAME>/tapo-manager.git
cd tapo-manager
```

### 2. Crea l'ambiente (scegli uno dei due scenari)

#### Scenario A — Con Distrobox Ubuntu 24.04 su Fedora 45 (Consigliato)

Esegui sull'host Fedora:

- **Default (la HOME del container coincide con la cartella del progetto):**
  ```bash
  ./scripts/setup-container.sh
  ```
  In questo modo configurazioni e file di runtime del container restano confinati nella cartella del progetto (già ignorati da `.gitignore`).

- **Con HOME del container personalizzata (`--home` / `-H`):**
  ```bash
  ./scripts/setup-container.sh --home ~/containers/tapo-home
  ```
  Lo script crea la HOME indicata per il container e monta automaticamente la cartella del progetto al suo interno.

*(Aggiungi `--dev` se vuoi installare anche `ruff` e `pytest`, oppure `--recreate` per ricreare un container esistente.)*

#### Scenario B — Direttamente sul tuo sistema Linux (senza Distrobox)

```bash
# Ubuntu / Debian (installa dipendenze apt + .venv isolato)
./scripts/install.sh

# Altre distribuzioni (salta apt, usa solo .venv isolato)
./scripts/install.sh --skip-apt
```

---

### 3. Avvia l'applicativo

- **Con Distrobox (da Fedora):**
  ```bash
  distrobox enter tapo-ubuntu24 -- ./scripts/run.sh
  ```
- **Dentro il container o su Linux nativo:**
  ```bash
  ./scripts/run.sh
  ```
- **Se riscontri problemi grafici sotto Wayland, forza XWayland:**
  ```bash
  ./scripts/run.sh --x11
  ```

### 4. (Opzionale) Aggiungi l'icona al menu applicazioni di Fedora 45

```bash
distrobox enter tapo-ubuntu24 -- ./scripts/export-distrobox.sh
```

---

## Sviluppo (in ambiente isolato)

Per iniziare a modificare il codice con linter e test disponibili:

```bash
# Setup completo con dipendenze dev (o aggiungi --dev a setup-container.sh)
./scripts/install.sh --dev --skip-apt

# Attiva l'ambiente virtuale isolato
source .venv/bin/activate

# Controlli rapidi
ruff check src
python -m py_compile src/tapo_manager/*.py
tapo-manager
```

---

## Note sull'autenticazione `pytapo`

- **Firmware tradizionali:** usa le credenziali del **Camera Account** configurato nell'app Tapo (*Impostazioni dispositivo -> Impostazioni avanzate -> Account telecamera*).
- **Firmware recenti (SPAKE2+ / TPAP):** alcuni firmware richiedono `admin` come username e la **password dell'account Cloud TP-Link** (compilando eventualmente anche *Cloud Password*).
