from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "settings.yaml"


class ConfigError(RuntimeError):
    """Raised when prototype configuration is invalid."""


class SafetyConfigError(ConfigError):
    """Raised when a config attempts an unsafe Prototype V1 action."""


def load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"Missing config file: {path}")
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"Expected a mapping in {path}")
    return data


def load_settings(config_path: str | Path | None = None) -> tuple[dict[str, Any], Path]:
    path = Path(config_path).expanduser().resolve() if config_path else DEFAULT_CONFIG_PATH
    settings = load_yaml(path)
    settings["_config_path"] = str(path)
    settings["_project_root"] = str(PROJECT_ROOT)
    validate_settings_safety(settings)
    return settings, path


def profile_dir(settings: dict[str, Any]) -> Path:
    configured = settings.get("paths", {}).get("profile_dir", "configs/profiles")
    path = Path(configured)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def list_profiles(settings: dict[str, Any]) -> list[dict[str, str]]:
    profiles = []
    for path in sorted(profile_dir(settings).glob("*.yaml")):
        data = load_yaml(path)
        profiles.append(
            {
                "id": str(data.get("id", path.stem)),
                "name": str(data.get("name", path.stem)),
                "path": str(path),
            }
        )
    return profiles


def load_profile(profile_id: str, settings: dict[str, Any]) -> tuple[dict[str, Any], Path]:
    for profile in list_profiles(settings):
        if profile["id"] == profile_id:
            path = Path(profile["path"])
            data = load_yaml(path)
            validate_profile_safety(data)
            return data, path
    available = ", ".join(profile["id"] for profile in list_profiles(settings)) or "none"
    raise ConfigError(f"Unknown profile '{profile_id}'. Available profiles: {available}")


def validate_settings_safety(settings: dict[str, Any]) -> None:
    storage = settings.get("storage_safety", {})
    if not storage.get("prototype_v1_no_destructive_storage", True):
        raise SafetyConfigError("Prototype V1 must keep destructive storage tests disabled.")
    if storage.get("allow_destructive_tests", False):
        raise SafetyConfigError("Prototype V1 refuses allow_destructive_tests=true.")
    if storage.get("allow_raw_device_write", False):
        raise SafetyConfigError("Prototype V1 refuses allow_raw_device_write=true.")


def validate_profile_safety(profile: dict[str, Any]) -> None:
    if profile.get("destructive_storage_test", False):
        raise SafetyConfigError("Prototype V1 profile declares destructive_storage_test=true.")
    for test in profile.get("tests", []):
        test_id = test.get("id", "<unnamed>")
        if test.get("destructive", False):
            raise SafetyConfigError(f"Prototype V1 refuses destructive test: {test_id}")
        storage_mode = str(test.get("storage_mode", "")).lower()
        if storage_mode in {"write", "wipe", "destructive", "raw_device_write"}:
            raise SafetyConfigError(f"Prototype V1 refuses unsafe storage mode in {test_id}.")
        if test.get("adapter") == "generic_command":
            _validate_generic_command_safety(test, test_id)
        if test.get("adapter") == "fio_scratch" and storage_mode not in {"scratch_file", ""}:
            raise SafetyConfigError(f"fio_scratch must use storage_mode=scratch_file in {test_id}.")


def report_root(settings: dict[str, Any], override: str | Path | None = None) -> Path:
    configured = override or settings.get("paths", {}).get("report_root", "/support-results")
    return Path(configured).expanduser()


def _validate_generic_command_safety(test: dict[str, Any], test_id: str) -> None:
    command = test.get("command", [])
    if not isinstance(command, list):
        raise SafetyConfigError(f"generic_command requires a structured list command in {test_id}.")
    command_text = " ".join(str(part).lower() for part in command)
    unsafe_fragments = [
        " mkfs",
        " dd ",
        " shred",
        " wipefs",
        "blkdiscard",
        "--rw=write",
        "--rw=randwrite",
        "--filename=/dev/",
        " /dev/",
    ]
    if any(fragment in f" {command_text} " for fragment in unsafe_fragments):
        raise SafetyConfigError(f"Prototype V1 refuses unsafe generic command in {test_id}.")
