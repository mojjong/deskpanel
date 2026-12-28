"""User-initiated UAC firewall exception for active USB tether adapters only."""
import base64
import ctypes
import os
from pathlib import Path
import subprocess

# Match phone tether interfaces rather than arbitrary USB Ethernet dongles.
# All adapter names/GUIDs are resolved again inside the fixed elevated script.
RULE_SCRIPT = r"""
$ErrorActionPreference='Stop'
$env:PSModulePath=Join-Path $PSHOME 'Modules'
$env:Path=[Environment]::GetFolderPath('System')
try {
    $port=__PORT__
    $pattern='rndis|remote ndis|cdc[ -]?ncm|android.*(?:usb|ethernet)'
    $adapters=@(Get-NetAdapter | Where-Object { $_.Status -eq 'Up' -and $_.InterfaceDescription -match $pattern })
    $count=0
    foreach ($adapter in $adapters) {
        $ips=@(Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)' })
        if (!$ips.Count) { continue }
        $alias=[string]$adapter.Name
        # Never pass a wildcard interface scope to the firewall.
        if (!$alias -or $alias -match '[\*\?\[\]`]' -or !$adapter.InterfaceGuid) { continue }
        $guid=([guid]$adapter.InterfaceGuid).ToString('N')
        $name="DeskPanel-USB-$guid-TCP-$port"
        $scope=@{Direction='Inbound';Action='Allow';Enabled='True';Protocol='TCP';LocalPort=$port;
            Profile=@('Public','Private');InterfaceAlias=$alias;RemoteAddress='LocalSubnet4';
            EdgeTraversalPolicy='Block'}
        $existing=Get-NetFirewallRule -Name $name -PolicyStore PersistentStore -ErrorAction SilentlyContinue
        if ($existing) {
            if ($existing.Group -ne 'DeskPanel USB managed') { throw 'Rule name conflict' }
            Set-NetFirewallRule -Name $name -PolicyStore PersistentStore @scope | Out-Null
        } else {
            New-NetFirewallRule -Name $name -DisplayName "DeskPanel USB TCP $port ($alias)" -Group 'DeskPanel USB managed' -PolicyStore PersistentStore @scope | Out-Null
        }
        $count++
    }
    if ($count -eq 0) { exit 3 }
    exit 0
} catch { exit 4 }
"""


def command_for_port(port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("잘못된 서버 포트")
    inner=base64.b64encode(RULE_SCRIPT.replace("__PORT__",str(port)).encode("utf-16le")).decode("ascii")
    outer=("$ErrorActionPreference='Stop'; "
           "try { $p=Start-Process -FilePath (Join-Path ([Environment]::GetFolderPath('System')) 'WindowsPowerShell\\v1.0\\powershell.exe') "
           "-Verb RunAs -Wait -PassThru -WindowStyle Hidden -ArgumentList @('-NoProfile','-NonInteractive','-EncodedCommand','"
           +inner+"'); exit $p.ExitCode } catch { exit 5 }")
    return base64.b64encode(outer.encode("utf-16le")).decode("ascii")


def setup_usb_firewall(port):
    if os.name!="nt":raise RuntimeError("Windows에서만 지원합니다.")
    buf=ctypes.create_unicode_buffer(32768)
    n=ctypes.windll.kernel32.GetSystemDirectoryW(buf,len(buf))
    if not 0<n<len(buf):raise RuntimeError("Windows 시스템 폴더를 확인할 수 없습니다.")
    exe=Path(buf.value)/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    try:
        p=subprocess.run([str(exe),"-NoProfile","-NonInteractive","-EncodedCommand",command_for_port(port)],
                     creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=180,
                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("관리자 승인 시간이 초과됐습니다. 방화벽 상태를 확인하세요.") from exc
    except OSError as exc:
        raise RuntimeError("Windows PowerShell을 시작하지 못했습니다.") from exc
    if p.returncode==3:raise RuntimeError("활성 USB 테더링 어댑터가 없습니다. 케이블과 USB 테더링 설정을 확인하세요.")
    if p.returncode==5:raise RuntimeError("관리자 권한 승인이 취소됐거나 실패했습니다.")
    if p.returncode!=0:raise RuntimeError("USB 방화벽 규칙 설정 실패. Windows 방화벽 정책을 확인하세요.")
