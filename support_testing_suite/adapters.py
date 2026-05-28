from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .models import Event, SensorSample, TestResult, utc_now_iso


EmitCallback = Callable[[Event], None]
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def bootstrap_local_real_tools() -> None:
    stage = PROJECT_ROOT / ".local-real-tools"
    if not stage.exists():
        return
    _prepend_env_path("PATH", stage / "usr" / "bin")
    _prepend_env_path("PATH", stage / "usr" / "sbin")
    _prepend_env_path("LD_LIBRARY_PATH", stage / "usr" / "lib" / "x86_64-linux-gnu")
    _prepend_env_path("LD_LIBRARY_PATH", stage / "usr" / "lib" / "x86_64-linux-gnu" / "ceph")
    _prepend_env_path("XDG_DATA_DIRS", stage / "usr" / "share")


def _prepend_env_path(name: str, path: Path) -> None:
    if not path.exists():
        return
    current = os.environ.get(name, "")
    parts = [part for part in current.split(os.pathsep) if part]
    value = str(path)
    if value not in parts:
        os.environ[name] = os.pathsep.join([value, *parts])


bootstrap_local_real_tools()


@dataclass
class CommandOutcome:
    args: list[str]
    available: bool
    returncode: int | None
    stdout: str
    stderr: str
    duration_seconds: float
    timed_out: bool = False
    aborted: bool = False


@dataclass
class AdapterOutcome:
    status: str
    tool: str
    tool_version: str
    duration_seconds: float
    metrics: dict[str, Any] = field(default_factory=dict)
    events: list[Event] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""


class RealAdapterRunner:
    def __init__(
        self,
        settings: dict[str, Any],
        inventory: dict[str, Any],
        report_dir: Path,
        emit: EmitCallback,
    ) -> None:
        self.settings = settings
        self.inventory = inventory
        self.report_dir = report_dir
        self.emit = emit

    def run_test(
        self,
        run_id: str,
        profile_id: str,
        test: dict[str, Any],
        sensors: list[SensorSample],
        abort_event: threading.Event | None = None,
    ) -> TestResult:
        test_id = str(test.get("id", "unnamed.real_test"))
        label = str(test.get("label", test_id))
        component = str(test.get("component", "unknown"))
        adapter = str(test.get("adapter", test.get("tool", "generic_command")))
        started_at = utc_now_iso()
        self.emit(Event(started_at, "INFO", f"Started {label} with adapter {adapter}.", test_id))

        outcome = self._dispatch(adapter, test, test_id, sensors, abort_event)
        for event in outcome.events:
            self.emit(event)

        ended_at = utc_now_iso()
        self.emit(Event(ended_at, _level_for_status(outcome.status), f"Finished {label}: {outcome.status}.", test_id))
        safe_id = _safe_id(test_id)
        return TestResult(
            run_id=run_id,
            component=component,
            test_id=test_id,
            label=label,
            tool=outcome.tool,
            tool_version=outcome.tool_version,
            profile=profile_id,
            status=outcome.status,
            started_at=started_at,
            ended_at=ended_at,
            duration_seconds=outcome.duration_seconds,
            metrics=outcome.metrics,
            events=outcome.events,
            artifacts=[f"logs/{safe_id}.stdout.log", f"logs/{safe_id}.stderr.log"],
            destructive=False,
            stdout=outcome.stdout,
            stderr=outcome.stderr,
        )

    def _dispatch(
        self,
        adapter: str,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        adapters = {
            "stress_ng_cpu": self._stress_ng_cpu,
            "stress_ng_per_cpu": self._stress_ng_per_cpu,
            "stress_ng_vm": self._stress_ng_vm,
            "stressapptest_memory": self._stressapptest_memory,
            "glmark2": self._glmark2,
            "vkmark": self._vkmark,
            "smartctl_health": self._smartctl_health,
            "nvme_smart_log": self._nvme_smart_log,
            "fio_scratch": self._fio_scratch,
            "fio_readonly_devices": self._fio_readonly_devices,
            "combined_load": self._combined_load,
            "cooling_observation": self._cooling_observation,
            "sensors_snapshot": self._sensors_snapshot,
            "generic_command": self._generic_command,
        }
        handler = adapters.get(adapter)
        if handler is None:
            return _skipped(adapter, f"Unknown adapter: {adapter}", test_id)
        return handler(test, test_id, sensors, abort_event)

    def _stress_ng_cpu(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        seconds = _positive_int(test.get("duration_seconds"), 30)
        workers = str(test.get("workers", "0"))
        cpu_method = str(test.get("cpu_method", "matrixprod"))
        args = [
            "stress-ng",
            "--cpu",
            workers,
            "--cpu-method",
            cpu_method,
            "--verify",
            "--metrics-brief",
            "--timeout",
            f"{seconds}s",
        ]
        return self._single_command_adapter("stress-ng", args, seconds + 10, test_id, sensors, abort_event)

    def _stress_ng_per_cpu(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        if shutil.which("stress-ng") is None:
            return _skipped("stress-ng", "stress-ng is not installed.", test_id)
        seconds = _positive_int(test.get("duration_seconds_per_cpu"), 10)
        cpu_count = os.cpu_count() or 1
        limit = _cpu_limit(test.get("max_cpus"), cpu_count, min(cpu_count, 8))
        outcomes = []
        stdout_parts = []
        stderr_parts = []
        status = "Pass"
        start = time.monotonic()
        for cpu_id in range(limit):
            if abort_event and abort_event.is_set():
                status = "Aborted"
                break
            args = [
                "stress-ng",
                "--cpu",
                "1",
                "--taskset",
                str(cpu_id),
                "--cpu-method",
                str(test.get("cpu_method", "matrixprod")),
                "--verify",
                "--metrics-brief",
                "--timeout",
                f"{seconds}s",
            ]
            outcome = _run_command(args, seconds + 10, abort_event)
            outcomes.append(outcome)
            stdout_parts.append(_format_command_output(outcome))
            stderr_parts.append(outcome.stderr)
            sensors.append(_sample_sensors(note=f"After stress-ng CPU {cpu_id}"))
            if outcome.aborted:
                status = "Aborted"
                break
            if outcome.timed_out or outcome.returncode not in (0,):
                status = "Fail"
        metrics = {
            "simulated": False,
            "logical_cpus_detected": cpu_count,
            "logical_cpus_tested": len(outcomes),
            "max_cpus_limit": limit,
            "destructive": False,
        }
        if limit < cpu_count:
            metrics["coverage_warning"] = f"Limited to {limit} of {cpu_count} logical CPUs by profile."
        events = []
        if limit < cpu_count:
            events.append(Event(utc_now_iso(), "WARNING", metrics["coverage_warning"], test_id))
            if status == "Pass":
                status = "Warning"
        return AdapterOutcome(
            status=status,
            tool="stress-ng",
            tool_version=_tool_version("stress-ng", ["stress-ng", "--version"]),
            duration_seconds=time.monotonic() - start,
            metrics=metrics,
            events=events,
            stdout="\n".join(stdout_parts),
            stderr="\n".join(stderr_parts),
        )

    def _stress_ng_vm(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        seconds = _positive_int(test.get("duration_seconds"), 30)
        vm_workers = str(test.get("vm_workers", 1))
        vm_bytes = str(test.get("vm_bytes", "25%"))
        args = ["stress-ng"]
        if _truthy(test.get("page_in", False)):
            args.append("--page-in")
        args.extend(["--vm", vm_workers, "--vm-bytes", vm_bytes])
        vm_method = test.get("vm_method")
        if vm_method:
            args.extend(["--vm-method", str(vm_method)])
        if _truthy(test.get("vm_keep", False)):
            args.append("--vm-keep")
        if _truthy(test.get("vm_populate", False)):
            args.append("--vm-populate")
        args.extend(["--verify", "--metrics-brief", "--timeout", f"{seconds}s"])
        return self._single_command_adapter("stress-ng", args, seconds + 10, test_id, sensors, abort_event)

    def _stressapptest_memory(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        seconds = _positive_int(test.get("duration_seconds"), 30)
        memory_mb = _memory_target_mb(test, 512)
        args = ["stressapptest", "-s", str(seconds), "-M", str(memory_mb)]
        reserve_memory_mb = _optional_positive_int(test.get("reserve_memory_mb"))
        if reserve_memory_mb:
            args.extend(["--reserve-memory", str(reserve_memory_mb)])
        thread_options = {
            "copy_threads": "-m",
            "invert_threads": "-i",
            "cpu_threads": "-C",
        }
        for key, flag in thread_options.items():
            value = _optional_positive_int(test.get(key))
            if value is not None:
                args.extend([flag, str(value)])
        outcome = self._single_command_adapter("stressapptest", args, seconds + 20, test_id, sensors, abort_event)
        outcome.metrics["memory_target_mb"] = memory_mb
        if "memory_percent" in test:
            outcome.metrics["memory_percent"] = test.get("memory_percent")
        if reserve_memory_mb:
            outcome.metrics["reserve_memory_mb"] = reserve_memory_mb
        return outcome

    def _glmark2(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        glmark_tool = _preferred_glmark2_tool()
        args = [glmark_tool]
        data_path = PROJECT_ROOT / ".local-real-tools" / "usr" / "share" / "glmark2"
        if data_path.exists():
            args.extend(["--data-path", str(data_path)])
        fullscreen = _truthy(test.get("fullscreen", False))
        if fullscreen:
            args.append("--fullscreen")
        elif test.get("offscreen", True):
            args.append("--off-screen")
        size = test.get("size")
        if size and not fullscreen:
            args.extend(["--size", str(size)])
        args.extend(str(arg) for arg in test.get("extra_args", []))
        timeout = _positive_int(test.get("timeout_seconds"), 120)
        return self._single_command_adapter(glmark_tool, args, timeout, test_id, sensors, abort_event, parse=_parse_glmark_score)

    def _vkmark(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        args = ["vkmark"]
        winsys_dir = PROJECT_ROOT / ".local-real-tools" / "usr" / "lib" / "x86_64-linux-gnu" / "vkmark"
        data_dir = PROJECT_ROOT / ".local-real-tools" / "usr" / "share" / "vkmark"
        if winsys_dir.exists():
            args.extend(["--winsys-dir", str(winsys_dir)])
        if data_dir.exists():
            args.extend(["--data-dir", str(data_dir)])
        if "WAYLAND_DISPLAY" in os.environ:
            args.extend(["--winsys", "wayland"])
        elif "DISPLAY" in os.environ:
            args.extend(["--winsys", "xcb"])
        fullscreen = _truthy(test.get("fullscreen", False))
        if fullscreen:
            args.append("--fullscreen")
        elif test.get("offscreen", False):
            args.append("--off-screen")
        size = test.get("size")
        if size and not fullscreen:
            args.extend(["--size", str(size)])
        args.extend(str(arg) for arg in test.get("extra_args", []))
        timeout = _positive_int(test.get("timeout_seconds"), 120)
        return self._single_command_adapter("vkmark", args, timeout, test_id, sensors, abort_event, parse=_parse_vkmark_score)

    def _smartctl_health(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        if shutil.which("smartctl") is None:
            return _skipped("smartctl", "smartctl is not installed.", test_id)
        devices = _storage_devices(self.inventory, test, include_nvme=True)
        if not devices:
            return _skipped("smartctl", "No storage devices found for smartctl.", test_id)
        missing_device_nodes = [device for device in devices if not Path(device).exists()]
        devices = [device for device in devices if Path(device).exists()]
        if not devices:
            return AdapterOutcome(
                status="Warning",
                tool="smartctl",
                tool_version=_tool_version("smartctl", ["smartctl", "--version"]),
                duration_seconds=0.0,
                metrics={
                    "simulated": False,
                    "destructive": False,
                    "storage_mode": "read_only",
                    "missing_device_nodes": missing_device_nodes,
                },
                events=[Event(utc_now_iso(), "WARNING", "Storage block devices are not visible in this runtime.", test_id)],
                stderr="Storage block devices are not visible in this runtime.\n",
            )
        start = time.monotonic()
        stdout_parts = []
        stderr_parts = []
        status = "Pass"
        device_results = {}
        permission_denied_devices = []
        for device in devices:
            if abort_event and abort_event.is_set():
                status = "Aborted"
                break
            outcome = _run_command(["smartctl", "-H", "-A", "-j", device], _positive_int(test.get("timeout_seconds"), 20), abort_event)
            stdout_parts.append(_format_command_output(outcome))
            stderr_parts.append(outcome.stderr)
            parsed = _parse_smartctl_json(outcome.stdout)
            device_results[device] = parsed
            if outcome.aborted:
                status = "Aborted"
            elif _permission_denied(outcome):
                permission_denied_devices.append(device)
                if status == "Pass":
                    status = "Warning"
            elif parsed.get("passed") is False:
                status = "Fail"
            elif outcome.returncode not in (0,) and status == "Pass":
                status = "Warning"
        metrics = {
            "simulated": False,
            "destructive": False,
            "storage_mode": "read_only",
            "devices": device_results,
        }
        if missing_device_nodes:
            metrics["missing_device_nodes"] = missing_device_nodes
        if permission_denied_devices:
            metrics["permission_denied_devices"] = permission_denied_devices
        events = []
        if permission_denied_devices:
            events.append(
                Event(
                    utc_now_iso(),
                    "WARNING",
                    "SMART health reads need root or block-device ACLs; run the real profile with sudo for full SSD health data.",
                    test_id,
                )
            )
        return AdapterOutcome(
            status=status,
            tool="smartctl",
            tool_version=_tool_version("smartctl", ["smartctl", "--version"]),
            duration_seconds=time.monotonic() - start,
            metrics=metrics,
            events=events,
            stdout="\n".join(stdout_parts),
            stderr="\n".join(stderr_parts),
        )

    def _nvme_smart_log(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        if shutil.which("nvme") is None:
            return _skipped("nvme", "nvme-cli is not installed.", test_id)
        devices = [device for device in _storage_devices(self.inventory, test, include_nvme=True) if "/nvme" in device]
        if not devices:
            return _skipped("nvme", "No NVMe namespaces found.", test_id)
        missing_device_nodes = [device for device in devices if not Path(device).exists()]
        devices = [device for device in devices if Path(device).exists()]
        if not devices:
            return AdapterOutcome(
                status="Warning",
                tool="nvme",
                tool_version=_tool_version("nvme", ["nvme", "version"]),
                duration_seconds=0.0,
                metrics={
                    "simulated": False,
                    "destructive": False,
                    "storage_mode": "read_only",
                    "missing_device_nodes": missing_device_nodes,
                },
                events=[Event(utc_now_iso(), "WARNING", "NVMe block devices are not visible in this runtime.", test_id)],
                stderr="NVMe block devices are not visible in this runtime.\n",
            )
        start = time.monotonic()
        stdout_parts = []
        stderr_parts = []
        status = "Pass"
        device_results = {}
        permission_denied_devices = []
        for device in devices:
            if abort_event and abort_event.is_set():
                status = "Aborted"
                break
            outcome = _run_command(["nvme", "smart-log", device, "-o", "json"], _positive_int(test.get("timeout_seconds"), 20), abort_event)
            stdout_parts.append(_format_command_output(outcome))
            stderr_parts.append(outcome.stderr)
            parsed = _parse_nvme_smart_json(outcome.stdout)
            device_results[device] = parsed
            if outcome.aborted:
                status = "Aborted"
            elif _permission_denied(outcome):
                permission_denied_devices.append(device)
                if status == "Pass":
                    status = "Warning"
            elif outcome.returncode not in (0,):
                status = "Warning" if status == "Pass" else status
            elif parsed.get("critical_warning"):
                status = "Fail"
        events = []
        if permission_denied_devices:
            events.append(
                Event(
                    utc_now_iso(),
                    "WARNING",
                    "NVMe SMART logs need root or block-device ACLs; run the real profile with sudo for full SSD health data.",
                    test_id,
                )
            )
        return AdapterOutcome(
            status=status,
            tool="nvme",
            tool_version=_tool_version("nvme", ["nvme", "version"]),
            duration_seconds=time.monotonic() - start,
            metrics={
                "simulated": False,
                "destructive": False,
                "storage_mode": "read_only",
                "devices": device_results,
                "missing_device_nodes": missing_device_nodes,
                "permission_denied_devices": permission_denied_devices,
            },
            events=events,
            stdout="\n".join(stdout_parts),
            stderr="\n".join(stderr_parts),
        )

    def _fio_scratch(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        if shutil.which("fio") is None:
            return _skipped("fio", "fio is not installed.", test_id)
        if not self.settings.get("storage_safety", {}).get("allow_scratch_file_write", True):
            return _skipped("fio", "Scratch-file fio is disabled by storage_safety.allow_scratch_file_write=false.", test_id)
        seconds = _positive_int(test.get("runtime_seconds"), 15)
        size = str(test.get("size", "64M"))
        rw = str(test.get("rw", "readwrite"))
        if rw in {"write", "randwrite"}:
            rw = "readwrite"
        configured_dir = test.get("scratch_dir")
        if configured_dir:
            base_dir = Path(str(configured_dir)).expanduser()
            if not base_dir.is_absolute():
                base_dir = self.report_dir / base_dir
            scratch_dir = base_dir / _safe_id(test_id)
        else:
            scratch_dir = self.report_dir / "scratch" / _safe_id(test_id)
        scratch_dir.mkdir(parents=True, exist_ok=True)
        ioengine = str(test.get("ioengine", "sync"))
        direct = "1" if _truthy(test.get("direct", False)) else "0"
        numjobs = _positive_int(test.get("numjobs"), 1)
        args = [
            "fio",
            f"--name={_safe_id(test_id)}",
            f"--directory={scratch_dir}",
            "--filename=fio-scratch-file",
            f"--size={size}",
            f"--rw={rw}",
            f"--ioengine={ioengine}",
            f"--direct={direct}",
            f"--numjobs={numjobs}",
            "--time_based",
            f"--runtime={seconds}",
            "--group_reporting",
            "--output-format=json",
        ]
        block_size = test.get("block_size", test.get("bs"))
        if block_size:
            args.append(f"--bs={block_size}")
        iodepth = _optional_positive_int(test.get("iodepth"))
        if iodepth:
            args.append(f"--iodepth={iodepth}")
        rwmixread = _optional_positive_int(test.get("rwmixread"))
        if rwmixread:
            args.append(f"--rwmixread={rwmixread}")
        outcome = self._single_command_adapter("fio", args, seconds + 20, test_id, sensors, abort_event, parse=_parse_fio_json)
        outcome.metrics["storage_mode"] = "scratch_file"
        outcome.metrics["scratch_dir"] = str(scratch_dir)
        return outcome

    def _fio_readonly_devices(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        if shutil.which("fio") is None:
            return _skipped("fio", "fio is not installed.", test_id)
        devices = _storage_devices(self.inventory, test, include_nvme=True)
        if not devices:
            return _skipped("fio", "No storage devices found for read-only fio.", test_id)
        missing_device_nodes = [device for device in devices if not Path(device).exists()]
        devices = [device for device in devices if Path(device).exists()]
        if not devices:
            return AdapterOutcome(
                status="Warning",
                tool="fio",
                tool_version=_tool_version("fio", ["fio", "--version"]),
                duration_seconds=0.0,
                metrics={
                    "simulated": False,
                    "destructive": False,
                    "storage_mode": "read_only",
                    "missing_device_nodes": missing_device_nodes,
                },
                events=[Event(utc_now_iso(), "WARNING", "Storage block devices are not visible in this runtime.", test_id)],
                stderr="Storage block devices are not visible in this runtime.\n",
            )
        seconds = _positive_int(test.get("runtime_seconds"), 30)
        rw = str(test.get("rw", "read"))
        if rw not in {"read", "randread"}:
            rw = "read"
        ioengine = str(test.get("ioengine", "sync"))
        direct = "1" if _truthy(test.get("direct", True)) else "0"
        block_size = str(test.get("block_size", test.get("bs", "1M")))
        size = test.get("size")
        start = time.monotonic()
        stdout_parts = []
        stderr_parts = []
        status = "Pass"
        device_results: dict[str, dict[str, Any]] = {}
        permission_denied_devices = []
        for device in devices:
            if abort_event and abort_event.is_set():
                status = "Aborted"
                break
            name = f"{_safe_id(test_id)}_{Path(device).name}"
            args = [
                "fio",
                f"--name={name}",
                f"--filename={device}",
                "--readonly",
                f"--rw={rw}",
                f"--ioengine={ioengine}",
                f"--direct={direct}",
                "--numjobs=1",
                "--time_based",
                f"--runtime={seconds}",
                f"--bs={block_size}",
                "--group_reporting",
                "--output-format=json",
            ]
            if size:
                args.append(f"--size={size}")
            outcome = _run_command(args, seconds + 20, abort_event)
            stdout_parts.append(_format_command_output(outcome))
            stderr_parts.append(outcome.stderr)
            parsed = _parse_fio_json(outcome.stdout)
            device_results[device] = {
                "returncode": outcome.returncode,
                "timed_out": outcome.timed_out,
                "aborted": outcome.aborted,
                **parsed,
            }
            if outcome.aborted:
                status = "Aborted"
                break
            if _permission_denied(outcome):
                permission_denied_devices.append(device)
                if status == "Pass":
                    status = "Warning"
            elif outcome.returncode not in (0,) or outcome.timed_out:
                status = "Fail"
        sensors.append(_sample_sensors(note="After read-only fio device test"))
        events = []
        if permission_denied_devices:
            events.append(
                Event(
                    utc_now_iso(),
                    "WARNING",
                    "Read-only raw-device fio needs root or block-device ACLs; run the real profile with sudo for SSD read testing.",
                    test_id,
                )
            )
        return AdapterOutcome(
            status=status,
            tool="fio",
            tool_version=_tool_version("fio", ["fio", "--version"]),
            duration_seconds=time.monotonic() - start,
            metrics={
                "simulated": False,
                "destructive": False,
                "storage_mode": "read_only",
                "devices": device_results,
                "missing_device_nodes": missing_device_nodes,
                "permission_denied_devices": permission_denied_devices,
                "rw": rw,
                "direct": direct,
                "block_size": block_size,
            },
            events=events,
            stdout="\n".join(stdout_parts),
            stderr="\n".join(stderr_parts),
        )

    def _combined_load(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        if shutil.which("stress-ng") is None:
            return _skipped("stress-ng", "stress-ng is not installed for combined load.", test_id)
        seconds = _positive_int(test.get("duration_seconds"), 30)
        stress_args = ["stress-ng"]
        if _truthy(test.get("page_in", False)):
            stress_args.append("--page-in")
        stress_args.extend(
            [
                "--cpu",
                str(test.get("cpu_workers", "0")),
                "--vm",
                str(test.get("vm_workers", 1)),
                "--vm-bytes",
                str(test.get("vm_bytes", "20%")),
            ]
        )
        vm_method = test.get("vm_method")
        if vm_method:
            stress_args.extend(["--vm-method", str(vm_method)])
        if _truthy(test.get("vm_keep", False)):
            stress_args.append("--vm-keep")
        if _truthy(test.get("vm_populate", False)):
            stress_args.append("--vm-populate")
        stress_args.extend(["--metrics-brief", "--timeout", f"{seconds}s"])
        gpu_args = self._combined_gpu_args(test)
        if gpu_args:
            commands = [stress_args, gpu_args]
            outcomes = _run_commands_parallel(commands, seconds + 10, abort_event)
            sensors.append(_sample_sensors(note="After combined CPU+memory+GPU load"))
            status = _combined_status(outcomes)
            stdout = "\n\n".join(_format_command_output(outcome) for outcome in outcomes)
            stderr = "\n".join(outcome.stderr for outcome in outcomes if outcome.stderr)
            tool = f"stress-ng+{gpu_args[0]}"
            events = []
            if status == "Fail":
                events.append(Event(utc_now_iso(), "ERROR", "Combined CPU/GPU load command failed.", test_id))
            elif status == "Inconclusive":
                events.append(Event(utc_now_iso(), "WARNING", "Combined GPU load could not run in the current graphics/runtime environment.", test_id))
            elif any(outcome.timed_out and not _is_expected_duration_command(outcome.args) for outcome in outcomes):
                events.append(Event(utc_now_iso(), "WARNING", "A combined-load command was terminated at the profile timeout.", test_id))
            return AdapterOutcome(
                status=status,
                tool=tool,
                tool_version=f"{_tool_version('stress-ng', _version_command('stress-ng'))}; {_tool_version(gpu_args[0], _version_command(gpu_args[0]))}",
                duration_seconds=max((outcome.duration_seconds for outcome in outcomes), default=0.0),
                metrics={
                    "simulated": False,
                    "destructive": False,
                    "commands": commands,
                    "combined_load_scope": "cpu+memory+gpu",
                    "psu_inference": "Concurrent CPU, memory, and GPU load ran where GPU tooling was available.",
                    "command_results": [
                        {
                            "command": outcome.args,
                            "returncode": outcome.returncode,
                            "timed_out": outcome.timed_out,
                            "aborted": outcome.aborted,
                        }
                        for outcome in outcomes
                    ],
                },
                events=events,
                stdout=stdout,
                stderr=stderr,
            )
        outcome = self._single_command_adapter("stress-ng", stress_args, seconds + 10, test_id, sensors, abort_event)
        outcome.metrics["combined_load_scope"] = "cpu+memory"
        outcome.metrics["psu_inference"] = "CPU+memory load only; no configured GPU load tool was available."
        if test.get("include_gpu", False) and outcome.status == "Pass":
            outcome.status = "Warning"
            outcome.events.append(Event(utc_now_iso(), "WARNING", "GPU load requested but glmark2/vkmark was unavailable.", test_id))
        return outcome

    def _combined_gpu_args(self, test: dict[str, Any]) -> list[str] | None:
        if not test.get("include_gpu", False):
            return None
        configured = test.get("gpu_command")
        if isinstance(configured, list) and configured and shutil.which(str(configured[0])):
            return [str(part) for part in configured]
        glmark_tool = _preferred_glmark2_tool()
        if shutil.which(glmark_tool):
            args = [glmark_tool]
            data_path = PROJECT_ROOT / ".local-real-tools" / "usr" / "share" / "glmark2"
            if data_path.exists():
                args.extend(["--data-path", str(data_path)])
            fullscreen = _truthy(test.get("gpu_fullscreen", False))
            if fullscreen:
                args.append("--fullscreen")
            else:
                args.extend(["--size", str(test.get("gpu_size", "128x128"))])
            gpu_benchmark = test.get("gpu_benchmark")
            if gpu_benchmark:
                args.extend(["--benchmark", str(gpu_benchmark)])
            if _truthy(test.get("gpu_run_forever", False)):
                args.append("--run-forever")
            if test.get("gpu_offscreen", True) and not fullscreen:
                args.append("--off-screen")
            return args
        if shutil.which("vkmark"):
            args = ["vkmark"]
            if _truthy(test.get("gpu_fullscreen", False)):
                args.append("--fullscreen")
            if _truthy(test.get("gpu_run_forever", False)):
                args.append("--run-forever")
            return args
        return None

    def _cooling_observation(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        before = _sample_sensors(note="Cooling observation before load")
        sensors.append(before)
        outcome = self._combined_load(test, test_id, sensors, abort_event)
        after = _sample_sensors(note="Cooling observation after load")
        sensors.append(after)
        outcome.tool = f"{outcome.tool}+sensors"
        outcome.metrics["cooling_observation"] = {
            "before": before.__dict__,
            "after": after.__dict__,
        }
        return outcome

    def _sensors_snapshot(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        sample = _sample_sensors(note="Sensors snapshot")
        sensors.append(sample)
        if shutil.which("sensors") is None:
            return AdapterOutcome(
                status="Warning",
                tool="sensors",
                tool_version="not installed",
                duration_seconds=0.0,
                metrics={"simulated": False, "sample": sample.__dict__, "sensor_source": "hwmon fallback"},
                events=[Event(utc_now_iso(), "WARNING", "lm-sensors command is not installed; used hwmon fallback.", test_id)],
            )
        outcome = _run_command(["sensors", "-j"], _positive_int(test.get("timeout_seconds"), 5), abort_event)
        status = "Pass" if outcome.returncode == 0 else "Warning"
        return AdapterOutcome(
            status=status,
            tool="sensors",
            tool_version=_tool_version("sensors", ["sensors", "--version"]),
            duration_seconds=outcome.duration_seconds,
            metrics={"simulated": False, "sample": sample.__dict__, "sensor_source": "sensors -j"},
            stdout=outcome.stdout,
            stderr=outcome.stderr,
        )

    def _generic_command(
        self,
        test: dict[str, Any],
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
    ) -> AdapterOutcome:
        command = test.get("command")
        if not isinstance(command, list) or not command:
            return _skipped("generic_command", "No structured command list configured.", test_id)
        args = [str(part) for part in command]
        timeout = _positive_int(test.get("timeout_seconds"), 60)
        return self._single_command_adapter(args[0], args, timeout, test_id, sensors, abort_event)

    def _single_command_adapter(
        self,
        tool: str,
        args: list[str],
        timeout_seconds: int,
        test_id: str,
        sensors: list[SensorSample],
        abort_event: threading.Event | None,
        parse: Callable[[str], dict[str, Any]] | None = None,
    ) -> AdapterOutcome:
        if shutil.which(tool) is None:
            return _skipped(tool, f"{tool} is not installed.", test_id)
        outcome = _run_command(args, timeout_seconds, abort_event)
        sample = _sample_sensors(note=f"After {' '.join(args[:2])}")
        sensors.append(sample)
        if outcome.aborted:
            status = "Aborted"
        elif outcome.timed_out:
            status = "Warning" if outcome.returncode == 0 else "Fail"
        elif outcome.returncode == 0:
            status = "Pass"
        elif _is_environment_limited(tool, outcome):
            status = "Inconclusive"
        else:
            status = "Fail"
        metrics = {
            "simulated": False,
            "command": args,
            "returncode": outcome.returncode,
            "timed_out": outcome.timed_out,
            "aborted": outcome.aborted,
            "destructive": False,
            "sensor_sample": sample.__dict__,
        }
        if parse:
            metrics.update(parse(outcome.stdout))
        events = []
        if status == "Fail":
            events.append(Event(utc_now_iso(), "ERROR", f"{tool} exited with {outcome.returncode}.", test_id))
        elif outcome.timed_out:
            events.append(Event(utc_now_iso(), "WARNING", f"{tool} reached the profile timeout.", test_id))
        elif status == "Inconclusive":
            events.append(Event(utc_now_iso(), "WARNING", f"{tool} could not run in the current graphics/runtime environment.", test_id))
        elif status == "Aborted":
            events.append(Event(utc_now_iso(), "WARNING", f"{tool} was aborted.", test_id))
        return AdapterOutcome(
            status=status,
            tool=tool,
            tool_version=_tool_version(tool, _version_command(tool)),
            duration_seconds=outcome.duration_seconds,
            metrics=metrics,
            events=events,
            stdout=_format_command_output(outcome),
            stderr=outcome.stderr,
        )


def available_tools(tool_names: list[str] | None = None) -> dict[str, dict[str, Any]]:
    names = tool_names or ["stress-ng", "stressapptest", "glmark2", "vkmark", "smartctl", "nvme", "fio", "sensors", "nvidia-smi"]
    status = {}
    for name in names:
        tool_name = _preferred_glmark2_tool() if name == "glmark2" else name
        path = shutil.which(tool_name)
        status[name] = {
            "available": path is not None,
            "path": path,
            "version": _tool_version(tool_name, _version_command(tool_name)) if path else "not installed",
        }
        if name == "glmark2":
            status[name]["selected_tool"] = tool_name
    return status


def _run_command(args: list[str], timeout_seconds: int, abort_event: threading.Event | None = None) -> CommandOutcome:
    start = time.monotonic()
    if shutil.which(args[0]) is None:
        return CommandOutcome(args, False, None, "", f"{args[0]} is not installed.", 0.0)
    process = subprocess.Popen(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    timed_out = False
    aborted = False
    while process.poll() is None:
        if abort_event and abort_event.is_set():
            aborted = True
            process.terminate()
            break
        if time.monotonic() - start > timeout_seconds:
            timed_out = True
            process.terminate()
            break
        time.sleep(0.05)
    try:
        stdout, stderr = process.communicate(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        stdout, stderr = process.communicate()
    duration = time.monotonic() - start
    return CommandOutcome(args, True, process.returncode, stdout or "", stderr or "", duration, timed_out, aborted)


def _run_commands_parallel(
    commands: list[list[str]],
    timeout_seconds: int,
    abort_event: threading.Event | None = None,
) -> list[CommandOutcome]:
    start = time.monotonic()
    processes: list[tuple[list[str], subprocess.Popen[str]]] = []
    outcomes: list[CommandOutcome] = []
    for args in commands:
        if shutil.which(args[0]) is None:
            outcomes.append(CommandOutcome(args, False, None, "", f"{args[0]} is not installed.", 0.0))
            continue
        processes.append((args, subprocess.Popen(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)))

    timed_out = False
    aborted = False
    while any(process.poll() is None for _args, process in processes):
        if abort_event and abort_event.is_set():
            aborted = True
            for _args, process in processes:
                if process.poll() is None:
                    process.terminate()
            break
        if time.monotonic() - start > timeout_seconds:
            timed_out = True
            for _args, process in processes:
                if process.poll() is None:
                    process.terminate()
            break
        time.sleep(0.05)

    for args, process in processes:
        try:
            stdout, stderr = process.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
        outcomes.append(
            CommandOutcome(args, True, process.returncode, stdout or "", stderr or "", time.monotonic() - start, timed_out, aborted)
        )
    return outcomes


def _combined_status(outcomes: list[CommandOutcome]) -> str:
    if any(outcome.aborted for outcome in outcomes):
        return "Aborted"
    if any(not outcome.available for outcome in outcomes):
        return "Warning"
    if any(outcome.timed_out for outcome in outcomes):
        stress_outcomes = [outcome for outcome in outcomes if outcome.args and outcome.args[0] == "stress-ng"]
        if any(outcome.returncode not in (0,) for outcome in stress_outcomes):
            return "Fail"
        unexpected_timeouts = [
            outcome
            for outcome in outcomes
            if outcome.timed_out and outcome.returncode not in (0,) and not _is_expected_duration_command(outcome.args)
        ]
        if not unexpected_timeouts:
            return "Pass"
        return "Warning"
    if any(outcome.returncode not in (0,) and not _is_environment_limited(outcome.args[0], outcome) for outcome in outcomes):
        return "Fail"
    if any(_is_environment_limited(outcome.args[0], outcome) for outcome in outcomes):
        return "Inconclusive"
    return "Pass"


def _is_expected_duration_command(args: list[str]) -> bool:
    return "--run-forever" in args


def _is_environment_limited(tool: str, outcome: CommandOutcome) -> bool:
    if outcome.returncode in (0, None):
        return False
    if tool not in {"glmark2", "vkmark"}:
        return False
    text = f"{outcome.stdout}\n{outcome.stderr}".lower()
    fragments = (
        "failed to open models directory",
        "failed to find usable window system",
        "could not initialize",
        "failed to create",
        "no display",
        "cannot open display",
        "vulkan",
        "directory iterator cannot open directory",
        "/dev/dri",
    )
    return any(fragment in text for fragment in fragments)


def _permission_denied(outcome: CommandOutcome) -> bool:
    text = f"{outcome.stdout}\n{outcome.stderr}".lower()
    fragments = (
        "permission denied",
        "operation not permitted",
        "must be root",
        "requires root",
        "insufficient privileges",
    )
    return any(fragment in text for fragment in fragments)


def _sample_sensors(note: str) -> SensorSample:
    sensors_json = _sensors_json()
    cpu_temp = _extract_max_temp(sensors_json, ("coretemp", "k10temp", "zenpower", "cpu"))
    gpu_temp = _extract_max_temp(sensors_json, ("amdgpu", "nouveau", "nvidia", "gpu"))
    storage_temp = _storage_temp_from_hwmon()
    load = _load_percent()
    ram = _ram_used_percent()
    return SensorSample(
        timestamp=utc_now_iso(),
        cpu_temp_c=cpu_temp,
        gpu_temp_c=gpu_temp,
        storage_temp_c=storage_temp,
        cpu_load_percent=load,
        ram_used_percent=ram,
        note=note,
    )


def _sensors_json() -> dict[str, Any]:
    if shutil.which("sensors") is None:
        return {}
    try:
        completed = subprocess.run(["sensors", "-j"], text=True, capture_output=True, timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if completed.returncode != 0:
        return {}
    try:
        data = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _extract_max_temp(data: dict[str, Any], name_hints: tuple[str, ...]) -> float | None:
    temps: list[float] = []

    def walk(obj: Any, path: str) -> None:
        if isinstance(obj, dict):
            for key, value in obj.items():
                child_path = f"{path}.{key}".lower()
                if key.endswith("_input") and "temp" in key.lower() and any(hint in child_path for hint in name_hints):
                    try:
                        temps.append(float(value))
                    except (TypeError, ValueError):
                        pass
                walk(value, child_path)
        elif isinstance(obj, list):
            for index, value in enumerate(obj):
                walk(value, f"{path}.{index}")

    walk(data, "")
    return round(max(temps), 1) if temps else None


def _storage_temp_from_hwmon() -> float | None:
    temps = []
    for path in Path("/sys/class/hwmon").glob("hwmon*/temp*_input"):
        try:
            value = int(path.read_text(encoding="utf-8").strip()) / 1000.0
        except (OSError, ValueError):
            continue
        if 0 < value < 125:
            temps.append(value)
    return round(max(temps), 1) if temps else None


def _load_percent() -> float | None:
    try:
        load1, _load5, _load15 = os.getloadavg()
    except OSError:
        return None
    cpus = os.cpu_count() or 1
    return round(min(100.0, load1 / cpus * 100), 1)


def _ram_used_percent() -> float | None:
    meminfo = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            key, value = line.split(":", 1)
            meminfo[key] = int(value.strip().split()[0])
    except (OSError, ValueError, IndexError):
        return None
    total = meminfo.get("MemTotal")
    available = meminfo.get("MemAvailable")
    if not total or available is None:
        return None
    return round((total - available) / total * 100, 1)


def _storage_devices(inventory: dict[str, Any], test: dict[str, Any], include_nvme: bool) -> list[str]:
    configured = test.get("devices")
    if isinstance(configured, list) and configured:
        return [str(device) for device in configured if str(device).startswith("/dev/")]
    devices = []
    for device in inventory.get("storage", []):
        name = device.get("name")
        if not name:
            continue
        if str(name).startswith("nvme") or include_nvme:
            devices.append(f"/dev/{name}")
    return devices


def _parse_smartctl_json(stdout: str) -> dict[str, Any]:
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return {"passed": None, "parse_error": "smartctl did not return JSON"}
    health = data.get("smart_status", {}) if isinstance(data, dict) else {}
    temperature = data.get("temperature", {}) if isinstance(data, dict) else {}
    return {
        "passed": health.get("passed"),
        "temperature_c": temperature.get("current"),
        "model_name": data.get("model_name") if isinstance(data, dict) else None,
        "serial_number": data.get("serial_number") if isinstance(data, dict) else None,
    }


def _parse_nvme_smart_json(stdout: str) -> dict[str, Any]:
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return {"parse_error": "nvme did not return JSON"}
    if not isinstance(data, dict):
        return {}
    critical = data.get("critical_warning")
    try:
        critical_value = int(str(critical), 0)
    except (TypeError, ValueError):
        critical_value = None
    return {
        "critical_warning": critical_value,
        "temperature": data.get("temperature"),
        "available_spare": data.get("avail_spare"),
        "percentage_used": data.get("percent_used"),
        "media_errors": data.get("media_errors"),
    }


def _parse_fio_json(stdout: str) -> dict[str, Any]:
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return {"fio_parse_error": "fio did not return JSON"}
    jobs = data.get("jobs", []) if isinstance(data, dict) else []
    if not jobs:
        return {}
    job = jobs[0]
    read = job.get("read", {})
    write = job.get("write", {})
    return {
        "read_iops": read.get("iops"),
        "write_iops": write.get("iops"),
        "read_bw_kib": read.get("bw"),
        "write_bw_kib": write.get("bw"),
    }


def _parse_glmark_score(stdout: str) -> dict[str, Any]:
    match = re.search(r"glmark2\s+Score:\s+(\d+)", stdout, re.IGNORECASE)
    return {"glmark2_score": int(match.group(1))} if match else {}


def _parse_vkmark_score(stdout: str) -> dict[str, Any]:
    match = re.search(r"vkmark\s+Score:\s+(\d+)", stdout, re.IGNORECASE)
    return {"vkmark_score": int(match.group(1))} if match else {}


def _version_command(tool: str) -> list[str]:
    return {
        "stress-ng": ["stress-ng", "--version"],
        "stressapptest": ["stressapptest", "-V"],
        "glmark2": ["glmark2", "--version"],
        "glmark2-wayland": ["glmark2-wayland", "--version"],
        "glmark2-drm": ["glmark2-drm", "--version"],
        "vkmark": ["vkmark", "--help"],
        "smartctl": ["smartctl", "--version"],
        "nvme": ["nvme", "version"],
        "fio": ["fio", "--version"],
        "sensors": ["sensors", "--version"],
        "nvidia-smi": ["nvidia-smi", "--version"],
    }.get(tool, [tool, "--version"])


def _tool_version(tool: str, args: list[str]) -> str:
    if shutil.which(tool) is None:
        return "not installed"
    try:
        completed = subprocess.run(args, text=True, capture_output=True, timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"version unavailable: {exc}"
    text = (completed.stdout or completed.stderr).strip().splitlines()
    return text[0][:200] if text else "version unavailable"


def _skipped(tool: str, reason: str, test_id: str) -> AdapterOutcome:
    return AdapterOutcome(
        status="Skipped",
        tool=tool,
        tool_version="not installed" if "not installed" in reason else "n/a",
        duration_seconds=0.0,
        metrics={"simulated": False, "skip_reason": reason, "destructive": False},
        events=[Event(utc_now_iso(), "INFO", reason, test_id)],
        stderr=reason + "\n",
    )


def _format_command_output(outcome: CommandOutcome) -> str:
    return (
        f"$ {' '.join(outcome.args)}\n"
        f"returncode={outcome.returncode} timed_out={outcome.timed_out} aborted={outcome.aborted}\n"
        f"duration_seconds={outcome.duration_seconds:.3f}\n\n"
        f"{outcome.stdout}"
    )


def _positive_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _optional_positive_int(value: Any) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _cpu_limit(value: Any, cpu_count: int, default: int) -> int:
    if isinstance(value, str) and value.strip().lower() in {"0", "all", "none"}:
        return cpu_count
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return min(cpu_count, default)
    if parsed <= 0:
        return cpu_count
    return min(cpu_count, parsed)


def _memory_target_mb(test: dict[str, Any], default: int) -> int:
    percent = test.get("memory_percent")
    total_mb = _meminfo_mb("MemTotal")
    if percent is not None and total_mb:
        try:
            parsed_percent = float(percent)
        except (TypeError, ValueError):
            parsed_percent = 0.0
        parsed_percent = max(1.0, min(parsed_percent, 90.0))
        target = int(total_mb * parsed_percent / 100.0)
        reserve_memory_mb = _optional_positive_int(test.get("reserve_memory_mb"))
        if reserve_memory_mb:
            target = min(target, max(1, total_mb - reserve_memory_mb))
        return max(1, target)
    return _positive_int(test.get("memory_mb"), default)


def _meminfo_mb(key: str) -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            name, value = line.split(":", 1)
            if name == key:
                return int(value.strip().split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _level_for_status(status: str) -> str:
    if status == "Fail":
        return "ERROR"
    if status in {"Warning", "Inconclusive", "Aborted"}:
        return "WARNING"
    return "INFO"


def _safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_") or "test"


def _preferred_glmark2_tool() -> str:
    if "WAYLAND_DISPLAY" in os.environ and shutil.which("glmark2-wayland"):
        return "glmark2-wayland"
    if not os.environ.get("DISPLAY") and shutil.which("glmark2-drm"):
        return "glmark2-drm"
    return "glmark2"
