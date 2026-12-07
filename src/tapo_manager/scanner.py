from __future__ import annotations

import ipaddress
import re
import socket
import ssl
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Optional

import requests
import urllib3

from .models import DiscoveredCamera

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TPLINK_OUIS = {
    "14:EB:B6", "1C:3B:F3", "28:87:BA", "30:DE:4B", "34:60:F9",
    "3C:52:A1", "40:ED:00", "48:22:54", "50:C7:BF", "54:AF:97",
    "5C:62:8B", "5C:A6:E6", "60:32:B1", "68:FF:7B", "70:4F:57",
    "74:DA:88", "78:8C:B5", "84:D8:1B", "98:DA:C4", "A8:42:A1",
    "AC:15:A2", "B0:95:75", "B0:BE:76", "C0:06:C3", "C0:C9:E3",
    "D8:07:B6", "E4:FA:C4", "E8:48:B8", "EC:08:6B", "F4:F2:6D",
}

TAPO_PROBE_PORTS = (443, 2020, 554, 8800)
MAX_SCAN_HOSTS = 1024


def detect_default_subnet() -> str:
    """Rileva la subnet IPv4 locale attiva (fallback /24)."""
    try:
        out = subprocess.check_output(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            text=True,
            timeout=2.0,
        )
        for line in out.splitlines():
            match = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+/\d+)", line)
            if match:
                net = ipaddress.ip_network(match.group(1), strict=False)
                if not net.is_loopback:
                    if net.num_addresses > MAX_SCAN_HOSTS:
                        ip_str = match.group(1).split("/")[0]
                        return str(ipaddress.ip_network(f"{ip_str}/24", strict=False))
                    return str(net)
    except Exception:
        pass

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
        return str(ipaddress.ip_network(f"{local_ip}/24", strict=False))
    except Exception:
        return "192.168.1.0/24"


def parse_target_hosts(target: str) -> list[str]:
    """Accetta singolo IP, CIDR (es. 192.168.1.0/24) o range (es. 192.168.1.10-50)."""
    target = target.strip()
    if not target:
        raise ValueError("Specificare una subnet o un intervallo IP valido.")

    if "-" in target and "/" not in target:
        start_s, end_s = [p.strip() for p in target.split("-", 1)]
        start_ip = ipaddress.IPv4Address(start_s)
        if "." not in end_s:
            prefix = ".".join(start_s.split(".")[:3])
            end_ip = ipaddress.IPv4Address(f"{prefix}.{end_s}")
        else:
            end_ip = ipaddress.IPv4Address(end_s)
        if int(end_ip) < int(start_ip):
            raise ValueError("L'IP finale del range è inferiore a quello iniziale.")
        count = int(end_ip) - int(start_ip) + 1
        if count > MAX_SCAN_HOSTS:
            raise ValueError(f"Intervallo troppo ampio ({count} host, max {MAX_SCAN_HOSTS}).")
        return [str(ipaddress.IPv4Address(i)) for i in range(int(start_ip), int(end_ip) + 1)]

    if "/" not in target:
        ip = ipaddress.IPv4Address(target)
        return [str(ip)]

    net = ipaddress.ip_network(target, strict=False)
    if not isinstance(net, ipaddress.IPv4Network):
        raise ValueError("Sono supportate solo reti IPv4.")
    hosts = [str(ip) for ip in net.hosts()]
    if len(hosts) > MAX_SCAN_HOSTS:
        raise ValueError(f"Subnet troppo ampia ({len(hosts)} host, max {MAX_SCAN_HOSTS}).")
    return hosts


def check_tcp_port(ip: str, port: int, timeout: float = 0.45) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def read_arp_table() -> dict[str, str]:
    """Legge la cache ARP / neighbor locale per mappare IP -> MAC."""
    mapping: dict[str, str] = {}
    arp_path = Path("/proc/net/arp")
    if arp_path.exists():
        try:
            lines = arp_path.read_text(encoding="utf-8", errors="ignore").splitlines()
            for line in lines[1:]:
                parts = line.split()
                if len(parts) >= 4:
                    ip_addr, mac = parts[0], parts[3].upper()
                    if mac != "00:00:00:00:00:00" and ":" in mac:
                        mapping[ip_addr] = mac
        except Exception:
            pass

    if not mapping:
        try:
            out = subprocess.check_output(["ip", "neigh", "show"], text=True, timeout=1.5)
            for line in out.splitlines():
                m = re.search(
                    r"^(\d+\.\d+\.\d+\.\d+)\s+.*lladdr\s+([0-9a-fA-F:]{17})", line
                )
                if m:
                    mapping[m.group(1)] = m.group(2).upper()
        except Exception:
            pass
    return mapping


def ws_discovery_probe(timeout: float = 1.2) -> dict[str, str]:
    """Invia una sonda WS-Discovery ONVIF multicast per intercettare camere Tapo."""
    results: dict[str, str] = {}
    msg_id = uuid.uuid4()
    probe_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope"
            xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing"
            xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
            xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
  <e:Header>
    <w:MessageID>uuid:{msg_id}</w:MessageID>
    <w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>
    <w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>
  </e:Header>
  <e:Body>
    <d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe>
  </e:Body>
</e:Envelope>"""

    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.settimeout(timeout)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.sendto(probe_xml.encode("utf-8"), ("239.255.255.250", 3702))
        while True:
            try:
                data, addr = sock.recvfrom(8192)
            except socket.timeout:
                break
            text = data.decode("utf-8", errors="ignore")
            lower = text.lower()
            if "tapo" in lower or "tp-link" in lower or "onvif" in lower:
                model_match = re.search(r"hardware/([A-Za-z0-9_-]+)", text)
                results[addr[0]] = model_match.group(1) if model_match else "ONVIF/Tapo"
        sock.close()
    except Exception:
        pass
    return results


def _probe_tapo_https(ip: str, port: int = 443) -> tuple[bool, str]:
    """Verifica leggera senza credenziali per identificare endpoint JSON Tapo."""
    try:
        resp = requests.post(
            f"https://{ip}:{port}/",
            json={"method": "login", "params": {"encrypt_type": "3", "username": "probe"}},
            verify=False,
            timeout=1.4,
        )
        text = resp.text.lower()
        if "error_code" in text or "encrypt_type" in text or "tpap" in text:
            return True, "Endpoint Tapo HTTPS confermato"
    except requests.exceptions.SSLError:
        return False, "HTTPS (SSL handshake)"
    except Exception:
        pass

    try:
        ctx = ssl._create_unverified_context()
        with socket.create_connection((ip, port), timeout=1.0) as raw:
            with ctx.wrap_socket(raw, server_hostname=ip) as tls:
                cert = tls.getpeercert(binary_form=False) or {}
                cert_str = str(cert).lower()
                if "tp-link" in cert_str or "tapo" in cert_str:
                    return True, "Certificato TLS TP-Link/Tapo"
    except Exception:
        pass
    return False, ""


def scan_network(
    target: str,
    timeout: float = 0.45,
    on_log: Optional[Callable[[str], None]] = None,
) -> list[DiscoveredCamera]:
    """Scansiona la rete e restituisce i dispositivi rilevati ordinati per probabilità Tapo."""
    hosts = parse_target_hosts(target)
    if on_log:
        on_log(f"Avvio scansione su {len(hosts)} indirizzi ({target})...")

    ws_hits = ws_discovery_probe()
    if ws_hits and on_log:
        on_log(f"WS-Discovery ONVIF: rilevate {len(ws_hits)} risposte.")

    def probe_host(ip: str) -> Optional[DiscoveredCamera]:
        open_ports = [p for p in TAPO_PROBE_PORTS if check_tcp_port(ip, p, timeout=timeout)]
        if not open_ports and ip not in ws_hits:
            return None

        likely_tapo = False
        notes: list[str] = []
        if 443 in open_ports:
            is_tapo_ep, ep_note = _probe_tapo_https(ip, 443)
            if is_tapo_ep:
                likely_tapo = True
            if ep_note:
                notes.append(ep_note)

        if 2020 in open_ports or 554 in open_ports or 8800 in open_ports:
            notes.append("Porte streaming/ONVIF aperte")
            if 443 in open_ports:
                likely_tapo = True

        if ip in ws_hits:
            likely_tapo = True
            notes.append(f"ONVIF ({ws_hits[ip]})")

        return DiscoveredCamera(
            ip=ip,
            port=443 if 443 in open_ports else (open_ports[0] if open_ports else 443),
            online=True,
            is_likely_tapo=likely_tapo,
            open_ports=open_ports,
            discovery_note=", ".join(notes) if notes else "Porta raggiungibile",
            model_hint=ws_hits.get(ip, ""),
        )

    found: list[DiscoveredCamera] = []
    with ThreadPoolExecutor(max_workers=64) as pool:
        futures = {pool.submit(probe_host, ip): ip for ip in hosts}
        for fut in as_completed(futures):
            res = fut.result()
            if res is not None:
                found.append(res)

    arp_map = read_arp_table()
    for cam in found:
        mac = arp_map.get(cam.ip, "")
        cam.mac = mac
        if mac:
            oui = mac[:8]
            if oui in TPLINK_OUIS:
                cam.vendor = "TP-Link / Tapo"
                cam.is_likely_tapo = True
            else:
                cam.vendor = "Altro"

    found.sort(
        key=lambda c: (
            not c.is_likely_tapo,
            tuple(int(x) for x in c.ip.split(".")),
        )
    )
    if on_log:
        on_log(f"Scansione completata: {len(found)} dispositivi candidati individuati.")
    return found


def check_host_online(host: str, port: int = 443, timeout: float = 0.8) -> bool:
    return check_tcp_port(host, port, timeout=timeout)
