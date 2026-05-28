from __future__ import annotations

import random
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .adapters import RealAdapterRunner
from .config import load_profile, load_settings, report_root
from .inventory import collect_inventory, safe_machine_id
from .models import Event, RunContext, RunReport, SensorSample, TestResult, utc_now_iso
from .reports import write_report_bundle

ProgressCallback = Callable[[dict[str, Any]], None]


class PrototypeRunner:
    """Simulation-first runner core used by both the CLI and GUI."""

    def __init__(
        self,
        config_path: str | Path | None = None,
        report_root_override: str | Path | None = None,
    ) -> None:
        self.settings, self.settings_path = load_settings(config_path)
        self.report_root = report_root(self.settings, report_root_override)

    def run(
        self,
        profile_id: str,
        job_reference: str,
        technician_id: str,
        customer_data_present: bool = False,
        notes: str = "",
        scenario: str = "default",
        progress_callback: ProgressCallback | None = None,
        abort_event: threading.Event | None = None,
    ) -> RunReport:
        profile, profile_path = load_profile(profile_id, self.settings)
        started = datetime.now(timezone.utc).replace(microsecond=0)
        run_id = _run_id(started, job_reference)
        inventory = collect_inventory()
        machine_id = inventory.get("machine_id") or safe_machine_id()
        report_dir = self._report_dir(machine_id, started, run_id)

        mode = _run_mode(profile, self.settings, scenario)
        context = RunContext(
            run_id=run_id,
            job_reference=job_reference,
            technician_id=technician_id,
            customer_data_present=customer_data_present,
            profile=profile_id,
            mode=mode,
            started_at=started.isoformat(),
        )

        events: list[Event] = []
        sensors: list[SensorSample] = []
        results: list[TestResult] = []

        def emit(event: Event) -> None:
            events.append(event)
            if progress_callback:
                progress_callback({"type": "event", "event": event})

        report_dir.mkdir(parents=True, exist_ok=True)

        emit(Event(utc_now_iso(), "INFO", f"Run {run_id} started in {mode} mode."))
        emit(Event(utc_now_iso(), "INFO", "Prototype V1 storage safety: destructive tests disabled."))

        tests = _tests_for_scenario(profile, scenario)
        real_runner = RealAdapterRunner(self.settings, inventory, report_dir, emit)
        total = max(len(tests), 1)
        for index, test in enumerate(tests, start=1):
            if abort_event and abort_event.is_set():
                test = {**test, "simulated_status": "Aborted"}
            if mode == "real":
                result = real_runner.run_test(context.run_id, context.profile, test, sensors, abort_event)
            else:
                result = self._simulate_test(context, test, sensors, emit, abort_event)
            results.append(result)
            if progress_callback:
                progress_callback(
                    {
                        "type": "result",
                        "result": result,
                        "index": index,
                        "total": total,
                    }
                )
            if result.status == "Aborted":
                emit(Event(utc_now_iso(), "WARNING", "Run aborted by technician or simulation.", result.test_id))
                break

        context.ended_at = utc_now_iso()
        final_status = _final_status(results)
        recommendation = _recommendation(final_status)
        emit(Event(utc_now_iso(), "INFO", f"Run completed with final status: {final_status}."))

        report = RunReport(
            context=context,
            machine_id=machine_id,
            inventory=inventory,
            results=results,
            events=events,
            sensors=sensors,
            notes=notes,
            final_status=final_status,
            recommendation=recommendation,
            report_dir=str(report_dir),
            destructive_storage_test=False,
            config_snapshot={
                "settings_path": str(self.settings_path),
                "profile_path": str(profile_path),
                "scenario": scenario,
            },
        )
        write_report_bundle(report, self.settings, profile)
        if progress_callback:
            progress_callback({"type": "report", "report": report})
        return report

    def _simulate_test(
        self,
        context: RunContext,
        test: dict[str, Any],
        sensors: list[SensorSample],
        emit: Callable[[Event], None],
        abort_event: threading.Event | None,
    ) -> TestResult:
        test_id = str(test.get("id", "unnamed.test"))
        label = str(test.get("label", test_id))
        component = str(test.get("component", "unknown"))
        tool = str(test.get("tool", "simulated-adapter"))
        status = str(test.get("simulated_status", "Pass"))
        if status not in {"Pass", "Warning", "Fail", "Skipped", "Inconclusive", "Aborted"}:
            status = "Inconclusive"
        if test.get("destructive", False) or test.get("storage_mode") in {"write", "wipe", "destructive"}:
            status = "Fail"
            emit(Event(utc_now_iso(), "ERROR", "Unsafe test definition blocked by Prototype V1 safety guard.", test_id))

        started_at = utc_now_iso()
        emit(Event(started_at, "INFO", f"Started {label}.", test_id))
        delay = float(self.settings.get("runner", {}).get("per_test_delay_seconds", 0.15))
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline:
            if abort_event and abort_event.is_set():
                status = "Aborted"
                break
            time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))

        sample = _sensor_sample_for(component, status, len(sensors))
        sensors.append(sample)
        duration = float(test.get("simulated_duration_seconds", 1))
        metrics = _metrics_for(component, status, test, sample)
        result_events = _result_events(test, status)
        for event in result_events:
            emit(event)
        ended_at = utc_now_iso()
        emit(Event(ended_at, _level_for_status(status), f"Finished {label}: {status}.", test_id))
        safe_id = test_id.replace("/", "_").replace(" ", "_")
        return TestResult(
            run_id=context.run_id,
            component=component,
            test_id=test_id,
            label=label,
            tool=tool,
            tool_version="simulated-adapter 0.1.0",
            profile=context.profile,
            status=status,
            started_at=started_at,
            ended_at=ended_at,
            duration_seconds=duration,
            metrics=metrics,
            events=result_events,
            artifacts=[f"logs/{safe_id}.stdout.log", f"logs/{safe_id}.stderr.log"],
            destructive=False,
        )

    def _report_dir(self, machine_id: str, started: datetime, run_id: str) -> Path:
        return self.report_root / machine_id / started.date().isoformat() / run_id


def _tests_for_scenario(profile: dict[str, Any], scenario: str) -> list[dict[str, Any]]:
    if scenario == "default":
        return list(profile.get("tests", []))
    statuses = {
        "pass": ["Pass"],
        "warning": ["Pass", "Warning"],
        "fail": ["Pass", "Fail"],
        "skipped": ["Skipped"],
        "inconclusive": ["Inconclusive"],
        "aborted": ["Pass", "Aborted"],
        "all-statuses": ["Pass", "Warning", "Fail", "Skipped", "Inconclusive", "Aborted"],
    }.get(scenario)
    if not statuses:
        return list(profile.get("tests", []))
    base_tests = list(profile.get("tests", [])) or [{"id": "simulated.test", "component": "workflow"}]
    generated = []
    for index, status in enumerate(statuses):
        base = base_tests[min(index, len(base_tests) - 1)]
        generated.append(
            {
                **base,
                "id": f"scenario.{status.lower().replace(' ', '_')}",
                "component": base.get("component", "workflow"),
                "label": f"Scenario {status}",
                "tool": base.get("tool", "simulated-adapter"),
                "destructive": False,
                "simulated_status": status,
                "simulated_duration_seconds": base.get("simulated_duration_seconds", 5),
                "simulated_warning": f"Scenario generated {status} result.",
            }
        )
    return generated


def _run_mode(profile: dict[str, Any], settings: dict[str, Any], scenario: str) -> str:
    if scenario != "default":
        return "simulated"
    mode = str(profile.get("mode") or "").lower()
    if mode in {"real", "simulated"}:
        return mode
    return "simulated" if settings.get("runner", {}).get("simulated_mode", True) else "real"


def _sensor_sample_for(component: str, status: str, index: int) -> SensorSample:
    seed = f"{component}-{status}-{index}"
    rng = random.Random(seed)
    base_cpu = 42 + rng.random() * 12
    base_gpu = 38 + rng.random() * 15
    base_storage = 32 + rng.random() * 12
    if component == "cpu":
        base_cpu += 25
    elif component == "gpu":
        base_gpu += 30
    elif component == "storage":
        base_storage += 18
    if status == "Warning":
        base_cpu += 8
    elif status == "Fail":
        base_cpu += 15
        base_gpu += 10
    return SensorSample(
        timestamp=utc_now_iso(),
        cpu_temp_c=round(base_cpu, 1),
        gpu_temp_c=round(base_gpu, 1),
        storage_temp_c=round(base_storage, 1),
        cpu_load_percent=round(min(100.0, 15 + index * 9 + rng.random() * 20), 1),
        ram_used_percent=round(min(100.0, 30 + index * 4 + rng.random() * 10), 1),
        note=f"Simulated sample during {component} test.",
    )


def _metrics_for(
    component: str,
    status: str,
    test: dict[str, Any],
    sample: SensorSample,
) -> dict[str, Any]:
    max_temp = max(
        value
        for value in (sample.cpu_temp_c, sample.gpu_temp_c, sample.storage_temp_c)
        if value is not None
    )
    metrics: dict[str, Any] = {
        "simulated": True,
        "max_temperature_c": max_temp,
        "threshold_source": "V1 default table",
        "max_throttle_observed": status in {"Warning", "Fail"},
        "destructive": False,
    }
    if component == "storage":
        metrics["storage_mode"] = test.get("storage_mode", "read_only")
    if status == "Fail":
        metrics["failure_evidence"] = "Simulated adapter reported a failure."
    if status == "Skipped":
        metrics["skip_reason"] = test.get("simulated_warning", "Simulated tool or hardware unavailable.")
    if status == "Inconclusive":
        metrics["inconclusive_reason"] = test.get("simulated_warning", "Simulated evidence was insufficient.")
    return metrics


def _result_events(test: dict[str, Any], status: str) -> list[Event]:
    test_id = str(test.get("id", "unnamed.test"))
    warning = test.get("simulated_warning")
    if status == "Warning":
        return [Event(utc_now_iso(), "WARNING", str(warning or "Simulated warning."), test_id)]
    if status == "Fail":
        return [Event(utc_now_iso(), "ERROR", "Simulated failure evidence captured.", test_id)]
    if status == "Skipped":
        return [Event(utc_now_iso(), "INFO", str(warning or "Simulated skip."), test_id)]
    if status == "Inconclusive":
        return [Event(utc_now_iso(), "WARNING", str(warning or "Simulated inconclusive evidence."), test_id)]
    if status == "Aborted":
        return [Event(utc_now_iso(), "WARNING", "Simulated abort.", test_id)]
    return []


def _final_status(results: list[TestResult]) -> str:
    statuses = {result.status for result in results}
    if "Aborted" in statuses:
        return "Aborted"
    if "Fail" in statuses:
        return "Fail"
    if "Inconclusive" in statuses:
        return "Inconclusive"
    if "Warning" in statuses:
        return "Pass With Warnings"
    return "Pass"


def _recommendation(final_status: str) -> str:
    return {
        "Pass": "Pass",
        "Pass With Warnings": "Retest required",
        "Fail": "Component isolation required",
        "Inconclusive": "Retest required",
        "Aborted": "Retest required",
    }.get(final_status, "Retest required")


def _level_for_status(status: str) -> str:
    if status == "Fail":
        return "ERROR"
    if status in {"Warning", "Inconclusive", "Aborted"}:
        return "WARNING"
    return "INFO"


def _run_id(started: datetime, job_reference: str) -> str:
    safe_job = re.sub(r"[^A-Za-z0-9_.-]+", "-", job_reference.strip())[:40].strip("-")
    suffix = f"-{safe_job}" if safe_job else ""
    return started.strftime("%Y-%m-%dT%H-%M-%SZ") + suffix
