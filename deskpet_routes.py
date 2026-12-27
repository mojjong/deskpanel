"""Local route discovery. Never changes Windows routes or firewall configuration."""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import subprocess
import threading
import time

import psutil

DISCOVERY_PORT = 8766
USB = re.compile(r"rndis|remote ndis|usb.*(?:ethernet|network|ncm)|cdc[ -]?ncm|android.*(?:usb|ethernet)", re.I)
LAN = tuple(ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
TS = ipaddress.ip_network("100.64.0.0/10")
NONCE = re.compile(r"[0-9a-f]{32}")
MAC = re.compile(r"[0-9a-f]{64}")


def allowed_ip(value):
    try:
        ip = ipaddress.IPv4Address(value)
        return ip in TS or any(ip in n for n in LAN)
    except (ValueError, TypeError):
        return False


def sign(key_hex, text):
    return hmac.new(bytes.fromhex(key_hex), text.encode("utf-8"), hashlib.sha256).hexdigest()


def route_proof(records, nonce, request_mac, address, port, routes):
    # Anonymous requests carry a fresh proof, never the bearer or stored hash.
    if not NONCE.fullmatch(nonce) or not MAC.fullmatch(request_mac):
        return None
    for record in records:
        key = record.get("token_hash", "")
        if not MAC.fullmatch(key):
            continue
        if hmac.compare_digest(sign(key, "deskpanel-route-request:" + nonce), request_mac):
            kind = next((r["kind"] for r in routes if r["ip"] == address), "other")
            payload = json.dumps({"nonce": nonce, "ip": address, "port": port, "kind": kind,
                                  "routes": routes[:12]}, separators=(",", ":"), ensure_ascii=True)
            return {"payload": payload, "mac": sign(key, "deskpanel-route-response:" + payload)}
    return None


def windows_adapters():
    # DHCP/default gateway is read only; never add/modify any network configuration.
    if os.name == "nt":
        cmd = "$ErrorActionPreference='Stop'; Get-NetIPConfiguration | ForEach-Object { [pscustomobject]@{name=$_.InterfaceAlias; desc=$_.InterfaceDescription; gateway=@($_.IPv4DefaultGateway | ForEach-Object {$_.NextHop})} } | ConvertTo-Json -Compress"
        try:
            p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                               capture_output=True, timeout=5, encoding="utf-8", errors="replace",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            data = json.loads(p.stdout)
            return {x["name"]: x for x in (data if isinstance(data, list) else [data]) if isinstance(x, dict)}
        except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError):
            pass
    return {}


def collect_routes(adapters, bind="0.0.0.0"):
    routes, destinations = [], []
    stats = psutil.net_if_stats()
    for name, addrs in psutil.net_if_addrs().items():
        if not stats.get(name) or not stats[name].isup:
            continue
        meta = adapters.get(name, {})
        desc = name + " " + str(meta.get("desc", ""))
        for entry in addrs:
            ip = entry.address
            if entry.family != socket.AF_INET or not allowed_ip(ip) or bind not in ("0.0.0.0", ip):
                continue
            kind = "usb" if USB.search(desc) else "tailscale" if "tailscale" in desc.lower() or ipaddress.IPv4Address(ip) in TS else "lan"
            routes.append({"ip": ip, "kind": kind})
            if kind == "tailscale":
                continue
            try:
                network = ipaddress.IPv4Network(f"{ip}/{entry.netmask}", strict=False)
                if network.prefixlen < 31:
                    destinations.append((ip, str(network.broadcast_address)))
                if kind == "usb":
                    for gw in meta.get("gateway") or []:
                        if allowed_ip(gw) and ipaddress.IPv4Address(gw) in network and gw != ip:
                            destinations.append((ip, gw))
            except (ValueError, TypeError):
                pass
    routes.sort(key=lambda r: ({"usb": 0, "lan": 1, "tailscale": 2}[r["kind"]], r["ip"]))
    return routes[:12], list(dict.fromkeys(destinations))[:16]


class RouteAnnouncer:
    def __init__(self, stop, bind, port):
        self.stop, self.bind, self.port = stop, bind, port
        self.routes = []
        self.thread = threading.Thread(target=self.run, daemon=True, name="deskpanel-route-discovery")

    def start(self):
        self.thread.start()

    def run(self):
        adapters, refreshed = {}, -100.0
        packet = json.dumps({"deskpanel": 1, "port": self.port}, separators=(",", ":")).encode()
        while not self.stop.is_set():
            now = time.monotonic()
            if now - refreshed >= 12:
                adapters, refreshed = windows_adapters(), now
            try:
                self.routes, destinations = collect_routes(adapters, self.bind)
                # Low-rate untrusted presence hint. Only a signed HTTP challenge can activate it.
                for source, target in destinations:
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                        try:
                            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                            s.bind((source, 0))
                            s.sendto(packet, (target, DISCOVERY_PORT))
                        except OSError:
                            pass
            except (OSError, ValueError):
                pass
            self.stop.wait(3)
