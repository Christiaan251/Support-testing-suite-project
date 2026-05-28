from __future__ import annotations

import argparse
import json
from pathlib import Path

from .adapters import available_tools
from .config import ConfigError, list_profiles, load_settings
from .doctor import render_doctor_json, render_doctor_text, run_doctor
from .inventory import collect_inventory
from .runner import PrototypeRunner


SCENARIOS = ("default", "pass", "warning", "fail", "skipped", "inconclusive", "aborted", "all-statuses")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="support-diagnostics")
    parser.add_argument("--config", help="Path to settings YAML.")
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run", help="Run a profile through the CLI runner.")
    run_parser.add_argument("--profile", help="Profile ID. Defaults to settings runner.default_profile.")
    run_parser.add_argument("--job-ref", required=True, help="Job, ticket, build, or case reference.")
    run_parser.add_argument("--technician", required=True, help="Technician name or ID.")
    run_parser.add_argument("--customer-data-present", action="store_true", help="Record that customer data may be present.")
    run_parser.add_argument("--notes", default="", help="Technician notes to include in the report.")
    run_parser.add_argument("--scenario", choices=SCENARIOS, default="default", help="Simulation scenario.")
    run_parser.add_argument("--report-root", help="Override report root. Defaults to /support-results.")

    subparsers.add_parser("inventory", help="Print safe local hardware inventory JSON.")
    subparsers.add_parser("list-profiles", help="List configured YAML profiles.")
    doctor_parser = subparsers.add_parser("doctor", help="Check local Prototype V1 runtime readiness.")
    doctor_parser.add_argument("--report-root", help="Override report root for the doctor check.")
    doctor_parser.add_argument("--json", action="store_true", help="Print machine-readable doctor output.")
    doctor_parser.add_argument("--require-real-tools", action="store_true", help="Fail if any real adapter tool is missing.")
    tools_parser = subparsers.add_parser("list-tools", help="List real adapter tool availability.")
    tools_parser.add_argument("--json", action="store_true", help="Print machine-readable tool status.")
    gui_parser = subparsers.add_parser("gui", help="Launch the PySide6 GUI.")
    gui_parser.add_argument("--smoke-test", action="store_true", help="Instantiate the GUI and exit.")

    args = parser.parse_args(argv)
    command = args.command or "gui"

    try:
        if command == "gui":
            from .gui import main as gui_main

            gui_args = []
            if args.config:
                gui_args.extend(["--config", args.config])
            if getattr(args, "smoke_test", False):
                gui_args.append("--smoke-test")
            return gui_main(gui_args)
        if command == "inventory":
            print(json.dumps(collect_inventory(), indent=2, sort_keys=True))
            return 0
        if command == "list-profiles":
            settings, _ = load_settings(args.config)
            for profile in list_profiles(settings):
                print(f"{profile['id']}\t{profile['name']}\t{profile['path']}")
            return 0
        if command == "doctor":
            result = run_doctor(args.config, args.report_root, args.require_real_tools)
            print(render_doctor_json(result) if args.json else render_doctor_text(result))
            return 0 if result["ok"] else 4
        if command == "list-tools":
            tools = available_tools()
            if args.json:
                print(json.dumps(tools, indent=2, sort_keys=True))
            else:
                for name, status in tools.items():
                    state = "available" if status["available"] else "missing"
                    print(f"{name}\t{state}\t{status['version']}")
            return 0
        if command == "run":
            settings, _ = load_settings(args.config)
            profile_id = args.profile or settings.get("runner", {}).get("default_profile", "quick_full_system")
            runner = PrototypeRunner(config_path=args.config, report_root_override=args.report_root)
            report = runner.run(
                profile_id=profile_id,
                job_reference=args.job_ref,
                technician_id=args.technician,
                customer_data_present=args.customer_data_present,
                notes=args.notes,
                scenario=args.scenario,
            )
            print(f"Report bundle: {Path(report.report_dir)}")
            print(f"Final status: {report.final_status}")
            print(f"Recommendation: {report.recommendation}")
            return 0
    except ConfigError as exc:
        parser.exit(2, f"Configuration error: {exc}\n")
    except OSError as exc:
        parser.exit(3, f"OS error writing reports: {exc}\n")

    parser.print_help()
    return 1
