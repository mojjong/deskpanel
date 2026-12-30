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
from datetime import datetime

import psutil

DISCOVERY_PORT = 8766
USB = re.compile(r"rndis|remote ndis|usb.*(?:ethernet|network|ncm)|cdc[ -]?ncm|android.*(?:usb|ethernet)", re.I)
LAN = tuple(ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
TS = ipaddress.ip_network("100.64.0.0/10")
NONCE = re.compile(r"[0-9a-f]{32}")
MAC = re.compile(r"[0-9a-f]{64}")


def allowed_ip(value):
    if not isinstance(value,str):return False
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


POWERSHELL_ADAPTERS = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [Console]::OutputEncoding
Get-NetIPConfiguration -All | ForEach-Object {
    [pscustomobject]@{
        name=$_.InterfaceAlias
        desc=$_.InterfaceDescription
        index=$_.InterfaceIndex
        ips=@($_.IPv4Address | ForEach-Object {$_.IPAddress})
        gateway=@($_.IPv4DefaultGateway | ForEach-Object {$_.NextHop})
    }
} | ConvertTo-Json -Depth 4 -Compress
"""


def list_values(value):
    if isinstance(value,list): return value
    return [value] if isinstance(value,str) else []


def adapter_index(data):
    """Join Windows metadata to psutil by IPv4, not localized interface aliases."""
    result={}
    for row in data if isinstance(data,list) else [data]:
        if not isinstance(row,dict): continue
        meta={"name":str(row.get("name") or ""),"desc":str(row.get("desc") or ""),
              "index":row.get("index"),"gateway":[g for g in list_values(row.get("gateway")) if allowed_ip(g)]}
        for ip in list_values(row.get("ips")):
            if allowed_ip(ip): result[ip]=meta
    return result


def windows_adapters():
    """Read native metadata; None is an error, {} is valid no-address data."""
    if os.name != "nt": return {}
    try:
        from deskpanel.network.windows_adapters import read_adapter_rows
        return adapter_index(read_adapter_rows())
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        return None


def powershell_adapters():
    # Compatibility fallback only. Never start PowerShell on a healthy or
    # legitimately empty native result, or on every discovery tick.
    if os.name != "nt": return {}
    try:
        p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", POWERSHELL_ADAPTERS],
                           capture_output=True, timeout=8, encoding="utf-8-sig", errors="strict", check=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return adapter_index(json.loads(p.stdout))
    except (ValueError, OSError, subprocess.SubprocessError, TypeError):
        return None


def log_line(message):
    print(f"[NET {datetime.now().strftime('%H:%M:%S')}] {message}",flush=True)


def route_kind(routes,address):
    return next((r["kind"] for r in routes if r["ip"]==address),"other")


class RouteDiagnostics:
    """Log only actual authenticated metric-route changes, not polling or probes."""
    def __init__(self,logger=log_line):
        self.logger=logger
        self.lock=threading.Lock()
        self.last={}
    def metric(self,device,local,remote,kind):
        if not isinstance(device,str) or not re.fullmatch(r"dev-[0-9a-f]{8}",device): return
        try: local=str(ipaddress.ip_address(local));remote=str(ipaddress.ip_address(remote))
        except ValueError: return
        value=(kind,local,remote)
        with self.lock:
            if self.last.get(device)==value:return
            if len(self.last)>=128 and device not in self.last:self.last.pop(next(iter(self.last)))
            self.last[device]=value
            self.logger(f"LIVE {device} · {kind.upper()} · PC {local} ← 기기 {remote}")


def remembered_peers(records):
    """Only recent private/VPN addresses of still-paired devices, never token material."""
    result=[]
    for record in records:
        for ip in record.get("route_peers", []) if isinstance(record.get("route_peers"),list) else []:
            if allowed_ip(ip) and ip not in result:result.append(ip)
            if len(result)>=24:return result
    return result


def collect_routes(adapters, bind="0.0.0.0", peers=()):
    routes, destinations = [], []
    stats = psutil.net_if_stats()
    for name, addrs in psutil.net_if_addrs().items():
        if not stats.get(name) or not stats[name].isup:
            continue
        for entry in addrs:
            ip = entry.address
            if entry.family != socket.AF_INET or not allowed_ip(ip) or bind not in ("0.0.0.0", ip):
                continue
            meta = adapters.get(ip, {})
            desc = name + " " + str(meta.get("desc", ""))
            kind = "usb" if USB.search(desc) else "tailscale" if "tailscale" in desc.lower() or ipaddress.IPv4Address(ip) in TS else "lan"
            routes.append({"ip": ip, "kind": kind})
            if kind == "tailscale":
                # Tailscale does not carry LAN broadcast; a previously authenticated
                # device endpoint can receive an untrusted, credential-free unicast hint.
                for peer in peers:
                    if allowed_ip(peer) and ipaddress.IPv4Address(peer) in TS and peer!=ip:
                        destinations.append((ip,peer))
                continue
            try:
                network = ipaddress.IPv4Network(f"{ip}/{entry.netmask}", strict=False)
                if network.prefixlen < 31:
                    destinations.append((ip, str(network.broadcast_address)))
                for peer in peers:
                    if allowed_ip(peer) and ipaddress.IPv4Address(peer) in network and peer!=ip:
                        destinations.append((ip,peer))
                if kind == "usb":
                    for gw in meta.get("gateway") or []:
                        if allowed_ip(gw) and ipaddress.IPv4Address(gw) in network and gw != ip:
                            destinations.append((ip, gw))
            except (ValueError, TypeError):
                pass
    routes.sort(key=lambda r: ({"usb": 0, "lan": 1, "tailscale": 2}[r["kind"]], r["ip"]))
    return routes[:12], list(dict.fromkeys(destinations))[:32]


class AdapterMetadata:
    """Three-second native cache; bounded fallback on actual query errors."""
    def __init__(self):
        self.adapters = {}
        self.next_read = self.next_fallback = float("-inf")
        self.query_failed = False

    def refresh(self, now):
        if now < self.next_read:
            return self.adapters
        self.next_read = now + 3
        fresh = windows_adapters()
        if fresh is not None:
            self.adapters = fresh
            if self.query_failed:
                log_line("Windows 네이티브 어댑터 조회 복구")
            self.query_failed = False
            return self.adapters
        if not self.query_failed:
            log_line("Windows 네이티브 어댑터 조회 실패 · 호환 조회 재시도")
        self.query_failed = True
        # Keep last known metadata through transient failures. psutil still
        # filters actual up IPv4 interfaces every tick; never broadcast stale IPs.
        if now >= self.next_fallback:
            self.next_fallback = now + 300
            fallback = powershell_adapters()
            if fallback is not None:
                self.adapters = fallback
        return self.adapters


class RouteAnnouncer:
    def __init__(self, stop, bind, port, peers=lambda:[]):
        self.stop, self.bind, self.port = stop, bind, port
        self.peers=peers
        self.routes = []
        self.diagnostics = RouteDiagnostics()
        self.thread = threading.Thread(target=self.run, daemon=True, name="deskpanel-route-discovery")

    def start(self):
        self.thread.start()

    def run(self):
        metadata = AdapterMetadata()
        previous = None
        packet = json.dumps({"deskpanel": 1, "port": self.port}, separators=(",", ":")).encode()
        while not self.stop.is_set():
            adapters = metadata.refresh(time.monotonic())
            try:
                self.routes, destinations = collect_routes(adapters, self.bind, self.peers())
                inventory=tuple((r["ip"],r["kind"],adapters.get(r["ip"],{}).get("name",""),
                                 tuple(adapters.get(r["ip"],{}).get("gateway",[]))) for r in self.routes)
                if inventory!=previous:
                    previous=inventory
                    details=" | ".join(f"{kind.upper()} {ip} ({name or 'interface'})"+(f" GW {','.join(gw)}" if gw else "") for ip,kind,name,gw in inventory)
                    log_line("연결 경로 목록: "+(details or "없음"))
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
