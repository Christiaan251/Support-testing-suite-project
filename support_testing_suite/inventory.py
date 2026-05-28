from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any


def safe_machine_id() -> str:
    candidates = [
        Path("/etc/machine-id"),
        Path("/var/lib/dbus/machine-id"),
    ]
    for path in candidates:
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if value:
            return _clean_id(value)
    fallback = f"{socket.gethostname()}-{_mac_fingerprint()}"
    return _clean_id(fallback)


def collect_inventory() -> dict[str, Any]:
    inventory = {
        "machine_id": safe_machine_id(),
        "hostname": socket.gethostname(),
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "python": platform.python_version(),
        },
        "cpu": _cpu_inventory(),
        "memory": _memory_inventory(),
        "gpu": _gpu_inventory(),
        "storage": _storage_inventory(),
        "network": _network_inventory(),
        "commands": {},
    }
    for command in (["lscpu"], ["lspci"], ["lsusb"]):
        result = _run_command(command)
        inventory["commands"][" ".join(command)] = result
    return inventory


def _cpu_inventory() -> dict[str, Any]:
    return {
        "logical_cpu_count": os.cpu_count(),
        "model": _first_cpu_model(),
    }


def _first_cpu_model() -> str | None:
    path = Path("/proc/cpuinfo")
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        return None
    return None


def _memory_inventory() -> dict[str, Any]:
    info = {}
    path = Path("/proc/meminfo")
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            key, value = line.split(":", 1)
            if key in {"MemTotal", "MemAvailable", "SwapTotal"}:
                info[key] = value.strip()
    except OSError:
        pass
    return info


def _gpu_inventory() -> list[dict[str, Any]]:
    lspci = _run_command(["lspci"])
    output = lspci.get("stdout", "")
    devices = []
    for line in output.splitlines():
        if re.search(r"\b(VGA|3D|Display)\b", line, re.IGNORECASE):
            vendor = "Unknown"
            lowered = line.lower()
            if "nvidia" in lowered:
                vendor = "NVIDIA"
            elif (
                "advanced micro devices" in lowered
                or re.search(r"\bamd\b", lowered)
                or re.search(r"\bati\b", lowered)
            ):
                vendor = "AMD"
            elif "intel" in lowered:
                vendor = "Intel"
            devices.append({"vendor": vendor, "description": line})
    if not devices:
        devices.append({"vendor": "Unknown", "description": "No GPU found via lspci or lspci unavailable"})
    return devices


def _storage_inventory() -> list[dict[str, Any]]:
    devices = []
    sys_block = Path("/sys/block")
    for device in sorted(sys_block.glob("*")):
        name = device.name
        if name.startswith(("loop", "ram", "zram")):
            continue
        devices.append(
            {
                "name": name,
                "model": _read_sysfs(device / "device" / "model"),
                "vendor": _read_sysfs(device / "device" / "vendor"),
                "size_bytes": _block_size_bytes(device),
                "rotational": _read_sysfs(device / "queue" / "rotational"),
                "removable": _read_sysfs(device / "removable"),
                "safety_mode": "read_only",
            }
        )
    return devices


def _network_inventory() -> list[dict[str, Any]]:
    devices = []
    for iface in sorted(Path("/sys/class/net").glob("*")):
        name = iface.name
        devices.append(
            {
                "name": name,
                "address": _read_sysfs(iface / "address"),
                "operstate": _read_sysfs(iface / "operstate"),
            }
        )
    return devices


def _read_sysfs(path: Path) -> str | None:
    try:
        value = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    return value or None


def _block_size_bytes(device: Path) -> int | None:
    sectors = _read_sysfs(device / "size")
    if sectors is None:
        return None
    try:
        return int(sectors) * 512
    except ValueError:
        return None


def _run_command(command: list[str], timeout: float = 3.0) -> dict[str, Any]:
    if shutil.which(command[0]) is None:
        return {
            "available": False,
            "returncode": None,
            "stdout": "",
            "stderr": f"{command[0]} not found",
        }
    try:
        completed = subprocess.run(
            command,
            check=False,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "available": True,
            "returncode": None,
            "stdout": "",
            "stderr": str(exc),
        }
    return {
        "available": True,
        "returncode": completed.returncode,
        "stdout": completed.stdout[-12000:],
        "stderr": completed.stderr[-4000:],
    }


def _mac_fingerprint() -> str:
    addresses = []
    for iface in sorted(Path("/sys/class/net").glob("*")):
        address = _read_sysfs(iface / "address")
        if address and address != "00:00:00:00:00:00":
            addresses.append(address)
    digest = hashlib.sha256(json.dumps(addresses).encode("utf-8")).hexdigest()
    return digest[:12]


def _clean_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-") or "unknown-machine"
