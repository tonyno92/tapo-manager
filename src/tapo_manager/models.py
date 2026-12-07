from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DiscoveredCamera:
    ip: str
    port: int = 443
    online: bool = True
    mac: str = ""
    vendor: str = ""
    is_likely_tapo: bool = False
    open_ports: list[int] = field(default_factory=list)
    discovery_note: str = ""
    model_hint: str = ""


@dataclass
class SavedCamera:
    camera_id: str
    name: str
    host: str
    control_port: int = 443
    user: str = "admin"
    model: str = "Sconosciuto"
    device_type: str = ""
    mac: str = ""
    sw_version: str = ""
    hw_version: str = ""
    secret_backend: str = "keyring"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SavedCamera":
        return cls(
            camera_id=str(data["camera_id"]),
            name=str(data.get("name") or data["host"]),
            host=str(data["host"]),
            control_port=int(data.get("control_port", 443)),
            user=str(data.get("user", "admin")),
            model=str(data.get("model", "Sconosciuto")),
            device_type=str(data.get("device_type", "")),
            mac=str(data.get("mac", "")),
            sw_version=str(data.get("sw_version", "")),
            hw_version=str(data.get("hw_version", "")),
            secret_backend=str(data.get("secret_backend", "keyring")),
        )


@dataclass
class CapabilityResult:
    supported: bool
    value: Any = None
    error: str = ""


@dataclass
class DeviceSnapshot:
    online: bool
    basic_info: dict[str, Any] = field(default_factory=dict)
    led: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
    privacy: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
    motion: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
    day_night: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
    alarm: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
    sd_card: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
    presets: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
    firmware_update: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
    device_time: CapabilityResult = field(default_factory=lambda: CapabilityResult(False))
