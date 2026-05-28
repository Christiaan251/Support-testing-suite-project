from __future__ import annotations

import importlib
import json
import os
import platform
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .adapters import available_tools
from .config import ConfigError, list_profiles, load_profile, load_settings, report_root


@dataclass
class DoctorCheck:
    name: str
    status: str
    detail: str


def run_doctor(
    config_path: str | Path | None = None,
    report_root_override: str | Path | None = None,
    require_real_tools: bool = False,
) -> dict[str, Any]:
    checks: list[DoctorCheck] = []
    checks.append(DoctorCheck("python", "pass", platform.python_version()))

    try:
        importlib.import_module("yaml")
    except Exception as exc:
        checks.append(DoctorCheck("pyyaml", "fail", str(exc)))
    else:
        checks.append(DoctorCheck("pyyaml", "pass", "PyYAML import succeeded."))

    try:
        from .gui import _import_qt

        qt = _import_qt()
        detail = f"QApplication={qt['QApplication'].__module__}.{qt['QApplication'].__name__}"
    except Exception as exc:
        checks.append(DoctorCheck("pyside6", "fail", str(exc)))
    else:
        checks.append(DoctorCheck("pyside6", "pass", detail))

    settings: dict[str, Any] = {}
    settings_path: Path | None = None
    try:
        settings, settings_path = load_settings(config_path)
    except ConfigError as exc:
        checks.append(DoctorCheck("settings", "fail", str(exc)))
    else:
        checks.append(DoctorCheck("settings", "pass", str(settings_path)))

    profiles = []
    if settings:
        try:
            profiles = list_profiles(settings)
            for profile in profiles:
                load_profile(profile["id"], settings)
        except ConfigError as exc:
            checks.append(DoctorCheck("profiles", "fail", str(exc)))
        else:
            checks.append(DoctorCheck("profiles", "pass", f"{len(profiles)} profile(s) validated."))

        root = report_root(settings, report_root_override)
        checks.append(_check_report_root(root))

    tools = available_tools()
    for name, status in tools.items():
        check_status = "pass" if status["available"] else ("fail" if require_real_tools else "warning")
        detail = status["version"] if status["available"] else "not installed"
        checks.append(DoctorCheck(f"tool:{name}", check_status, detail))
    if tools.get("smartctl", {}).get("available") or tools.get("nvme", {}).get("available"):
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            checks.append(
                DoctorCheck(
                    "storage_permissions",
                    "warning",
                    "SMART/NVMe health commands may need root or device ACLs to read /dev block devices.",
                )
            )
        else:
            checks.append(DoctorCheck("storage_permissions", "pass", "Running with root-equivalent storage permissions."))

    ok = all(check.status in {"pass", "warning"} for check in checks)
    return {
        "ok": ok,
        "checks": [asdict(check) for check in checks],
    }


def render_doctor_text(result: dict[str, Any]) -> str:
    lines = ["Support Diagnostics Prototype V1 doctor"]
    for check in result["checks"]:
        lines.append(f"{check['status'].upper():7} {check['name']}: {check['detail']}")
    lines.append(f"Overall: {'PASS' if result['ok'] else 'FAIL'}")
    return "\n".join(lines)


def render_doctor_json(result: dict[str, Any]) -> str:
    return json.dumps(result, indent=2, sort_keys=True)


def _check_report_root(root: Path) -> DoctorCheck:
    root = root.expanduser()
    if not root.exists():
        parent = root.parent
        if parent.exists() and os.access(parent, os.W_OK):
            return DoctorCheck(
                "report_root",
                "pass",
                f"{root} does not exist yet; parent {parent} is writable.",
            )
        return DoctorCheck(
            "report_root",
            "fail",
            f"{root} does not exist and parent {parent} is not writable by the current user.",
        )
    if not root.is_dir():
        return DoctorCheck("report_root", "fail", f"{root} exists but is not a directory.")
    try:
        with tempfile.NamedTemporaryFile(prefix=".support-diagnostics-doctor-", dir=root, delete=True) as handle:
            handle.write(b"doctor\n")
            handle.flush()
    except OSError as exc:
        return DoctorCheck("report_root", "fail", f"{root} is not writable: {exc}")
    return DoctorCheck("report_root", "pass", f"{root} is writable.")
