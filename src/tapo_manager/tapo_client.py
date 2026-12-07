from __future__ import annotations

from typing import Any, Optional

from pytapo import Tapo

from .models import CapabilityResult, DeviceSnapshot


class TapoActionError(Exception):
    """Errore esplicito durante un'azione pytapo."""


def _create_tapo(
    host: str,
    user: str,
    password: str,
    cloud_password: str = "",
    control_port: int = 443,
) -> Tapo:
    return Tapo(
        host=host,
        user=user,
        password=password,
        cloudPassword=cloud_password or "",
        controlPort=control_port,
        reuseSession=True,
        redactConfidentialInformation=True,
        printDebugInformation=False,
        printWarnInformation=False,
    )


def _extract_basic_fields(basic_info: dict[str, Any]) -> dict[str, str]:
    info = basic_info.get("device_info", {}).get("basic_info", basic_info)
    if not isinstance(info, dict):
        info = {}
    return {
        "alias": str(info.get("device_alias") or info.get("alias") or ""),
        "model": str(info.get("device_model") or info.get("model") or "Tapo Camera"),
        "device_type": str(info.get("device_type") or info.get("type") or ""),
        "sw_version": str(info.get("sw_version") or ""),
        "hw_version": str(info.get("hw_version") or ""),
        "mac": str(info.get("mac") or ""),
        "dev_id": str(info.get("dev_id") or ""),
    }


def _safe_call(fn, *args, **kwargs) -> CapabilityResult:
    try:
        res = fn(*args, **kwargs)
        return CapabilityResult(supported=True, value=res)
    except Exception as exc:
        return CapabilityResult(supported=False, error=str(exc))


def _parse_enabled_flag(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.lower()
        if low in ("on", "true", "1", "yes"):
            return True
        if low in ("off", "false", "0", "no"):
            return False
    if isinstance(value, dict):
        if "enabled" in value:
            return _parse_enabled_flag(value["enabled"])
        if "led_off" in value:
            return int(value["led_off"]) == 0
    return None


def format_sd_card(value: Any) -> str:
    """Converte la risposta grezza getSDCard() in testo leggibile."""
    if not value:
        return "Non rilevata"

    disks: list[dict[str, Any]] = []
    items = value if isinstance(value, list) else [value]
    for item in items:
        if isinstance(item, dict):
            nested = [v for k, v in item.items() if k.startswith("hd_info") and isinstance(v, dict)]
            if nested:
                disks.extend(nested)
            elif "status" in item or "detect_status" in item:
                disks.append(item)

    if not disks:
        return str(value)

    status_map = {
        "offline": "Non inserita / Offline",
        "normal": "Attiva (OK)",
        "unformatted": "Da formattare",
        "insufficient": "Spazio insufficiente / Lenta",
        "abnormal": "Anomala / Errore",
        "formatting": "Formattazione in corso...",
    }

    summaries: list[str] = []
    for idx, d in enumerate(disks, start=1):
        status = str(d.get("status", "")).lower()
        detect = str(d.get("detect_status", "")).lower()
        status_label = status_map.get(status, status or "Sconosciuto")

        if status == "offline" and detect == "offline":
            part = "Non inserita / Offline"
        else:
            details: list[str] = [status_label]
            percent = d.get("percent")
            if percent not in (None, "", "0", 0) or status == "normal":
                if percent not in (None, ""):
                    details.append(f"Uso: {percent}%")
            total = d.get("total_space")
            free = d.get("free_space")
            if total not in (None, "", "0", 0):
                if free not in (None, ""):
                    details.append(f"Libero: {free} / {total}")
                else:
                    details.append(f"Totale: {total}")
            if str(d.get("write_protect", "0")) == "1":
                details.append("Protetta da scrittura")
            part = " · ".join(details)

        if len(disks) > 1:
            summaries.append(f"Slot {idx}: {part}")
        else:
            summaries.append(part)

    return " | ".join(summaries)


def format_firmware_update(value: Any) -> str:
    """Converte getFirmwareUpdateStatus() in stato leggibile."""
    if not isinstance(value, dict):
        return str(value) if value else "N/D"

    upgrade = (
        value.get("cloud_config", {}).get("upgrade_status")
        if isinstance(value.get("cloud_config"), dict)
        else value.get("upgrade_status", value)
    )
    if not isinstance(upgrade, dict):
        return str(value)

    state = str(upgrade.get("state", "")).lower()
    new_ver = upgrade.get("version") or upgrade.get("fw_ver") or upgrade.get("new_version")
    last_ok = upgrade.get("lastUpgradingSuccess")

    state_map = {
        "normal": "Aggiornato",
        "downloading": "Download aggiornamento in corso...",
        "upgrading": "Installazione firmware in corso...",
        "preparing": "Preparazione aggiornamento...",
    }

    if new_ver:
        base = f"Disponibile v{new_ver}"
    else:
        base = state_map.get(state, f"Stato: {state}" if state else "N/D")

    if state == "normal" and last_ok is True:
        base += " (ultimo agg. riuscito)"
    elif state == "normal" and last_ok is False:
        base += " (ultimo agg. non riuscito)"

    return base


def format_device_time(value: Any) -> str:
    """Estrae l'orario locale dalla risposta getTime()."""
    if isinstance(value, dict):
        local_t = (
            value.get("system", {})
            .get("clock_status", {})
            .get("local_time")
        )
        if local_t:
            return str(local_t)
    return str(value) if value else "N/D"


def format_day_night(value: Any) -> str:
    """Normalizza la modalità giorno/notte."""
    if isinstance(value, dict):
        val = (
            value.get("inf_type")
            or value.get("night_vision_mode")
            or value.get("mode")
            or value.get("day_night_mode")
        )
        if isinstance(val, dict):
            val = val.get("mode") or val.get("inf_type")
        if val is not None:
            return str(val)
    return str(value) if value is not None else "N/D"


def authenticate_camera(
    host: str,
    user: str,
    password: str,
    cloud_password: str = "",
    control_port: int = 443,
) -> dict[str, Any]:
    """Verifica le credenziali con pytapo e restituisce i metadati base."""
    tapo = _create_tapo(host, user, password, cloud_password, control_port)
    basic = tapo.getBasicInfo()
    parsed = _extract_basic_fields(basic)
    return {"raw": basic, "parsed": parsed}


def fetch_device_snapshot(
    host: str,
    user: str,
    password: str,
    cloud_password: str = "",
    control_port: int = 443,
) -> DeviceSnapshot:
    """Interroga stato e funzionalità supportate dalla telecamera."""
    tapo = _create_tapo(host, user, password, cloud_password, control_port)
    basic = tapo.getBasicInfo()
    snapshot = DeviceSnapshot(online=True, basic_info=_extract_basic_fields(basic))

    snapshot.led = _safe_call(tapo.getLED)
    snapshot.privacy = _safe_call(tapo.getPrivacyMode)
    snapshot.motion = _safe_call(tapo.getMotionDetection)
    snapshot.day_night = _safe_call(tapo.getDayNightMode)
    snapshot.alarm = _safe_call(tapo.getAlarm)
    snapshot.sd_card = _safe_call(tapo.getSDCard)
    snapshot.presets = _safe_call(tapo.getPresets)
    snapshot.firmware_update = _safe_call(tapo.getFirmwareUpdateStatus)
    snapshot.device_time = _safe_call(tapo.getTime)
    return snapshot


def execute_camera_action(
    host: str,
    user: str,
    password: str,
    cloud_password: str,
    control_port: int,
    action: str,
    param: Any = None,
) -> Any:
    """Esegue un'operazione pytapo dalla Dashboard."""
    tapo = _create_tapo(host, user, password, cloud_password, control_port)

    if action == "reboot":
        return tapo.reboot()
    if action == "set_led":
        return tapo.setLEDEnabled(bool(param))
    if action == "set_privacy":
        return tapo.setPrivacyMode(bool(param))
    if action == "set_motion":
        return tapo.setMotionDetection(enabled=bool(param))
    if action == "set_day_night":
        return tapo.setDayNightMode(str(param))
    if action == "set_alarm":
        return tapo.setAlarm(enabled=bool(param))
    if action == "move_motor":
        dx, dy = param
        return tapo.moveMotor(int(dx), int(dy))
    if action == "calibrate_motor":
        return tapo.calibrateMotor()
    if action == "goto_preset":
        return tapo.setPreset(str(param))

    raise TapoActionError(f"Azione non riconosciuta: {action}")