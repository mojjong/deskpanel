"""Read static PC inventory without serial numbers or per-sample WMI overhead."""
import json
import shutil
import subprocess
import sys

QUERY = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
[ordered]@{
    cpu = @(Get-CimInstance Win32_Processor | Select-Object Manufacturer,Name)
    memory = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Manufacturer,PartNumber)
    boards = @(Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer,Product)
    gpus = @(Get-CimInstance Win32_VideoController | Select-Object AdapterCompatibility,Name)
} | ConvertTo-Json -Depth 4 -Compress
"""

UNKNOWN = {"unknown", "not specified", "not available", "not applicable",
           "to be filled by o.e.m.", "to be filled by oem", "default string",
           "system product name", "system manufacturer", "none", "n/a", "null", "0000"}


def field(value):
    if not isinstance(value, str):
        return ""
    value = " ".join("".join(c if c.isprintable() else " " for c in value).split())[:160]
    return "" if value.casefold() in UNKNOWN else value


def manufacturer(value):
    value = field(value)
    aliases = {
        "genuineintel": "Intel",
        "authenticamd": "AMD",
        "advanced micro devices, inc.": "AMD",
        "advanced micro devices, inc": "AMD",
        "nvidia corporation": "NVIDIA",
        "intel corporation": "Intel",
        "asustek computer inc.": "ASUS",
        "gigabyte technology co., ltd.": "GIGABYTE",
        "micro-star international co., ltd.": "MSI",
    }
    return aliases.get(value.casefold(), value)


def parse_inventory(raw):
    try:
        data = json.loads(raw)
    except (ValueError, TypeError, UnicodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for group, model_key, maker_key in (
        ("cpu", "Name", "Manufacturer"),
        ("memory", "PartNumber", "Manufacturer"),
        ("boards", "Product", "Manufacturer"),
        ("gpus", "Name", "AdapterCompatibility"),
    ):
        rows = data.get(group)
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list):
            continue
        result = []
        for row in rows[:16]:
            if not isinstance(row, dict):
                continue
            maker, model = manufacturer(row.get(maker_key)), field(row.get(model_key))
            if maker or model:
                result.append({"manufacturer": maker, "model": model})
        if result:
            out[group] = result
    return out


def read_hardware():
    if sys.platform != "win32":
        return {}
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return {}
    try:
        result = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-Command", QUERY],
            capture_output=True, timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            return {}
        return parse_inventory(result.stdout.decode("utf-8-sig", errors="replace"))
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return {}
