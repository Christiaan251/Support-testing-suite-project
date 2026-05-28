from __future__ import annotations

import hashlib
import html
import json
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

from .models import RunReport


def write_report_bundle(
    report: RunReport,
    settings: dict[str, Any],
    profile: dict[str, Any],
) -> Path:
    report_dir = Path(report.report_dir)
    logs_dir = report_dir / "logs"
    config_dir = report_dir / "config"
    logs_dir.mkdir(parents=True, exist_ok=True)
    config_dir.mkdir(parents=True, exist_ok=True)

    _write_json(report_dir / "report.json", report.to_dict())
    (report_dir / "report.html").write_text(render_html_report(report), encoding="utf-8")
    _write_json(report_dir / "hardware_inventory.json", report.inventory)
    _write_json(report_dir / "tool_versions.json", _tool_versions(report))
    _write_jsonl(report_dir / "events.jsonl", [asdict(event) for event in report.events])
    _write_jsonl(report_dir / "sensors.jsonl", [asdict(sample) for sample in report.sensors])
    (report_dir / "kernel_log_excerpt.txt").write_text(_kernel_log_excerpt(), encoding="utf-8")
    (config_dir / "settings.yaml").write_text(yaml.safe_dump(_clean_settings(settings), sort_keys=False), encoding="utf-8")
    (config_dir / "profile.yaml").write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")

    for result in report.results:
        safe_id = result.test_id.replace("/", "_").replace(" ", "_")
        stdout = logs_dir / f"{safe_id}.stdout.log"
        stderr = logs_dir / f"{safe_id}.stderr.log"
        stdout.write_text(_stdout_for_result(result), encoding="utf-8")
        stderr.write_text(_stderr_for_result(result), encoding="utf-8")

    _write_checksums(report_dir)
    return report_dir


def render_html_report(report: RunReport) -> str:
    rows = []
    for result in report.results:
        rows.append(
            "<tr>"
            f"<td>{html.escape(result.component)}</td>"
            f"<td>{html.escape(result.test_id)}</td>"
            f"<td>{html.escape(result.label)}</td>"
            f"<td>{html.escape(result.tool)}</td>"
            f"<td>{html.escape(result.status)}</td>"
            f"<td>{result.duration_seconds:.1f}</td>"
            f"<td>{html.escape(_metric_summary(result.metrics))}</td>"
            "</tr>"
        )

    events = "\n".join(
        f"<li><strong>{html.escape(event.timestamp)}</strong> [{html.escape(event.level)}] "
        f"{html.escape(event.message)}</li>"
        for event in report.events
    )
    inventory = html.escape(json.dumps(_inventory_summary(report.inventory), indent=2))
    notes = html.escape(report.notes or "No technician notes recorded.")
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Support Diagnostics Report {html.escape(report.context.run_id)}</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #1f2933; }}
    h1, h2 {{ margin-bottom: 0.35rem; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #e2e8f0; }}
    .summary {{ display: grid; grid-template-columns: repeat(2, minmax(180px, 1fr)); gap: 8px 24px; }}
    .badge {{ display: inline-block; padding: 4px 8px; border-radius: 4px; background: #e2e8f0; }}
    pre {{ background: #f8fafc; border: 1px solid #cbd5e1; padding: 12px; overflow: auto; }}
  </style>
</head>
<body>
  <h1>Support Diagnostics Report</h1>
  <p><span class="badge">{html.escape(report.final_status)}</span></p>
  <section class="summary">
    <div><strong>Run ID:</strong> {html.escape(report.context.run_id)}</div>
    <div><strong>Profile:</strong> {html.escape(report.context.profile)}</div>
    <div><strong>Job/reference:</strong> {html.escape(report.context.job_reference)}</div>
    <div><strong>Technician:</strong> {html.escape(report.context.technician_id)}</div>
    <div><strong>Started:</strong> {html.escape(report.context.started_at)}</div>
    <div><strong>Ended:</strong> {html.escape(report.context.ended_at or "")}</div>
    <div><strong>Machine ID:</strong> {html.escape(report.machine_id)}</div>
    <div><strong>Mode:</strong> {html.escape(report.context.mode)}</div>
    <div><strong>Customer data present:</strong> {report.context.customer_data_present}</div>
    <div><strong>Destructive storage test:</strong> {report.destructive_storage_test}</div>
    <div><strong>Recommendation:</strong> {html.escape(report.recommendation)}</div>
  </section>

  <h2>Results</h2>
  <table>
    <thead>
      <tr><th>Component</th><th>Test ID</th><th>Label</th><th>Tool</th><th>Status</th><th>Seconds</th><th>Metrics</th></tr>
    </thead>
    <tbody>
      {''.join(rows)}
    </tbody>
  </table>

  <h2>Technician Notes</h2>
  <p>{notes}</p>

  <h2>Inventory Summary</h2>
  <pre>{inventory}</pre>

  <h2>Event Timeline</h2>
  <ul>{events}</ul>
</body>
</html>
"""


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def _tool_versions(report: RunReport) -> dict[str, str]:
    versions = {}
    for result in report.results:
        versions[result.tool] = result.tool_version
    return versions


def _kernel_log_excerpt() -> str:
    if shutil.which("dmesg") is None:
        return "dmesg not available in this environment.\n"
    try:
        completed = subprocess.run(
            ["dmesg", "--ctime", "--level=err,warn"],
            text=True,
            capture_output=True,
            check=False,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"dmesg unavailable: {exc}\n"
    if completed.returncode != 0:
        return f"dmesg returned {completed.returncode}: {completed.stderr[-4000:]}\n"
    return completed.stdout[-12000:] or "No warning/error kernel messages captured.\n"


def _write_checksums(report_dir: Path) -> None:
    lines = []
    for path in sorted(report_dir.rglob("*")):
        if not path.is_file() or path.name == "SHA256SUMS":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        relative = path.relative_to(report_dir)
        lines.append(f"{digest}  {relative.as_posix()}")
    (report_dir / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _stdout_for_result(result: Any) -> str:
    if getattr(result, "stdout", ""):
        return result.stdout
    lines = [
        f"test_id={result.test_id}",
        f"component={result.component}",
        f"tool={result.tool}",
        f"status={result.status}",
        "Prototype output. No destructive storage action was executed.",
    ]
    if result.metrics:
        lines.append(json.dumps(result.metrics, indent=2, sort_keys=True))
    return "\n".join(lines) + "\n"


def _stderr_for_result(result: Any) -> str:
    if getattr(result, "stderr", ""):
        return result.stderr
    if result.status in {"Fail", "Warning", "Inconclusive", "Aborted", "Skipped"}:
        return f"Simulated {result.status.lower()} evidence for {result.test_id}.\n"
    return ""


def _metric_summary(metrics: dict[str, Any]) -> str:
    parts = []
    for key in ("max_temperature_c", "threshold_source", "simulated", "storage_mode"):
        if key in metrics:
            parts.append(f"{key}={metrics[key]}")
    return ", ".join(parts)


def _inventory_summary(inventory: dict[str, Any]) -> dict[str, Any]:
    return {
        "hostname": inventory.get("hostname"),
        "platform": inventory.get("platform"),
        "cpu": inventory.get("cpu"),
        "memory": inventory.get("memory"),
        "gpu": inventory.get("gpu"),
        "storage": inventory.get("storage"),
        "network": inventory.get("network"),
    }


def _clean_settings(settings: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in settings.items() if not key.startswith("_")}
