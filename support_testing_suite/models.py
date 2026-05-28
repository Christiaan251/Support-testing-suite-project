from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


TEST_STATUSES = ("Pass", "Warning", "Fail", "Skipped", "Inconclusive", "Aborted")
FINAL_STATUSES = ("Pass", "Pass With Warnings", "Fail", "Inconclusive", "Aborted")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Event:
    timestamp: str
    level: str
    message: str
    test_id: str | None = None


@dataclass
class SensorSample:
    timestamp: str
    cpu_temp_c: float | None = None
    gpu_temp_c: float | None = None
    storage_temp_c: float | None = None
    cpu_load_percent: float | None = None
    ram_used_percent: float | None = None
    note: str | None = None


@dataclass
class TestResult:
    run_id: str
    component: str
    test_id: str
    label: str
    tool: str
    tool_version: str
    profile: str
    status: str
    started_at: str
    ended_at: str
    duration_seconds: float
    metrics: dict[str, Any] = field(default_factory=dict)
    events: list[Event] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    destructive: bool = False
    stdout: str = ""
    stderr: str = ""


@dataclass
class RunContext:
    run_id: str
    job_reference: str
    technician_id: str
    customer_data_present: bool
    profile: str
    mode: str
    started_at: str
    ended_at: str | None = None


@dataclass
class RunReport:
    context: RunContext
    machine_id: str
    inventory: dict[str, Any]
    results: list[TestResult]
    events: list[Event]
    sensors: list[SensorSample]
    notes: str
    final_status: str
    recommendation: str
    report_dir: str
    destructive_storage_test: bool = False
    config_snapshot: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["results"] = [
            {
                **asdict(result),
                "events": [asdict(event) for event in result.events],
            }
            for result in self.results
        ]
        data["events"] = [asdict(event) for event in self.events]
        data["sensors"] = [asdict(sample) for sample in self.sensors]
        return data
