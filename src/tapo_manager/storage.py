from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional, Tuple

import keyring
from cryptography.fernet import Fernet

from .models import SavedCamera

APP_CONFIG_DIR = Path.home() / ".config" / "tapo-manager"
CAMERAS_FILE = APP_CONFIG_DIR / "cameras.json"
VAULT_FILE = APP_CONFIG_DIR / "vault.enc"
VAULT_KEY_FILE = APP_CONFIG_DIR / ".vault.key"
KEYRING_SERVICE = "tapo-manager-linux"


def _ensure_secure_dir() -> None:
    APP_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(APP_CONFIG_DIR, 0o700)


class SecretVault:
    """Archiviazione sicura delle credenziali con keyring e fallback Fernet."""

    def __init__(self) -> None:
        _ensure_secure_dir()

    def _get_or_create_fernet(self) -> Fernet:
        if VAULT_KEY_FILE.exists():
            key = VAULT_KEY_FILE.read_bytes().strip()
        else:
            key = Fernet.generate_key()
            VAULT_KEY_FILE.write_bytes(key)
            os.chmod(VAULT_KEY_FILE, 0o600)
        return Fernet(key)

    def _read_encrypted_vault(self) -> dict[str, dict[str, str]]:
        if not VAULT_FILE.exists():
            return {}
        fernet = self._get_or_create_fernet()
        raw = fernet.decrypt(VAULT_FILE.read_bytes())
        return json.loads(raw.decode("utf-8"))

    def _write_encrypted_vault(self, data: dict[str, dict[str, str]]) -> None:
        fernet = self._get_or_create_fernet()
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        VAULT_FILE.write_bytes(fernet.encrypt(payload))
        os.chmod(VAULT_FILE, 0o600)

    def save_credentials(
        self, camera_id: str, password: str, cloud_password: str = ""
    ) -> str:
        payload = json.dumps(
            {"password": password, "cloud_password": cloud_password},
            ensure_ascii=False,
        )
        try:
            keyring.set_password(KEYRING_SERVICE, camera_id, payload)
            return "keyring"
        except Exception:
            vault = self._read_encrypted_vault()
            vault[camera_id] = {
                "password": password,
                "cloud_password": cloud_password,
            }
            self._write_encrypted_vault(vault)
            return "fernet"

    def load_credentials(
        self, camera_id: str, preferred_backend: str = "keyring"
    ) -> Optional[Tuple[str, str]]:
        if preferred_backend == "keyring":
            try:
                raw = keyring.get_password(KEYRING_SERVICE, camera_id)
                if raw:
                    data = json.loads(raw)
                    return data.get("password", ""), data.get("cloud_password", "")
            except Exception:
                pass

        try:
            vault = self._read_encrypted_vault()
            entry = vault.get(camera_id)
            if entry:
                return entry.get("password", ""), entry.get("cloud_password", "")
        except Exception:
            pass
        return None

    def delete_credentials(self, camera_id: str) -> None:
        try:
            keyring.delete_password(KEYRING_SERVICE, camera_id)
        except Exception:
            pass
        try:
            vault = self._read_encrypted_vault()
            if camera_id in vault:
                del vault[camera_id]
                self._write_encrypted_vault(vault)
        except Exception:
            pass


class CameraRepository:
    """Persistenza su JSON dei metadati delle telecamere configurate."""

    def __init__(self, vault: Optional[SecretVault] = None) -> None:
        _ensure_secure_dir()
        self.vault = vault or SecretVault()

    def load_cameras(self) -> list[SavedCamera]:
        if not CAMERAS_FILE.exists():
            return []
        try:
            raw = json.loads(CAMERAS_FILE.read_text(encoding="utf-8"))
            items = raw.get("cameras", [])
            return [SavedCamera.from_dict(item) for item in items]
        except Exception:
            return []

    def save_cameras(self, cameras: list[SavedCamera]) -> None:
        _ensure_secure_dir()
        payload = {"version": 1, "cameras": [cam.to_dict() for cam in cameras]}
        CAMERAS_FILE.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        os.chmod(CAMERAS_FILE, 0o600)

    def upsert_camera(
        self, camera: SavedCamera, password: str, cloud_password: str = ""
    ) -> SavedCamera:
        backend = self.vault.save_credentials(
            camera.camera_id, password, cloud_password
        )
        camera.secret_backend = backend
        cameras = self.load_cameras()
        updated = [c for c in cameras if c.camera_id != camera.camera_id]
        updated.append(camera)
        self.save_cameras(updated)
        return camera

    def remove_camera(self, camera_id: str) -> None:
        cameras = [c for c in self.load_cameras() if c.camera_id != camera_id]
        self.save_cameras(cameras)
        self.vault.delete_credentials(camera_id)
