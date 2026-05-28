from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from support_testing_suite.adapters import RealAdapterRunner
from support_testing_suite.config import SafetyConfigError, load_profile, load_settings, validate_profile_safety
from support_testing_suite.doctor import run_doctor
from support_testing_suite.runner import PrototypeRunner


class PrototypeRunnerTests(unittest.TestCase):
    def test_all_statuses_report_bundle_is_written(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report = PrototypeRunner(report_root_override=temp_dir).run(
                profile_id="status_showcase",
                job_reference="UNIT-001",
                technician_id="tester",
                scenario="all-statuses",
            )
            report_dir = Path(report.report_dir)
            self.assertTrue((report_dir / "report.json").exists())
            self.assertTrue((report_dir / "report.html").exists())
            self.assertTrue((report_dir / "sensors.jsonl").exists())
            self.assertTrue((report_dir / "events.jsonl").exists())
            self.assertTrue((report_dir / "hardware_inventory.json").exists())
            self.assertTrue((report_dir / "SHA256SUMS").exists())
            statuses = {result.status for result in report.results}
            self.assertEqual(
                {"Pass", "Warning", "Fail", "Skipped", "Inconclusive", "Aborted"},
                statuses,
            )
            data = json.loads((report_dir / "report.json").read_text(encoding="utf-8"))
            self.assertFalse(data["destructive_storage_test"])

    def test_warning_only_final_status_is_pass_with_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report = PrototypeRunner(report_root_override=temp_dir).run(
                profile_id="status_showcase",
                job_reference="UNIT-002",
                technician_id="tester",
                scenario="warning",
            )
            self.assertEqual("Pass With Warnings", report.final_status)

    def test_destructive_profile_is_rejected(self) -> None:
        with self.assertRaises(SafetyConfigError):
            validate_profile_safety(
                {
                    "id": "unsafe",
                    "destructive_storage_test": False,
                    "tests": [
                        {
                            "id": "storage.wipe",
                            "component": "storage",
                            "destructive": True,
                            "storage_mode": "wipe",
                        }
                    ],
                }
            )

    def test_doctor_passes_with_writable_report_root_override(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result = run_doctor(report_root_override=temp_dir)
            self.assertTrue(result["ok"], result)

    def test_real_profiles_load_and_are_non_destructive(self) -> None:
        settings, _ = load_settings()
        for profile_id in ("real_smoke", "real_validation"):
            profile, _ = load_profile(profile_id, settings)
            self.assertEqual("real", profile["mode"])
            for test in profile["tests"]:
                self.assertFalse(test.get("destructive", False), test["id"])
                self.assertNotEqual("raw_device_write", test.get("storage_mode"))

    def test_unsafe_generic_storage_command_is_rejected(self) -> None:
        with self.assertRaises(SafetyConfigError):
            validate_profile_safety(
                {
                    "id": "unsafe_generic",
                    "tests": [
                        {
                            "id": "storage.raw_fio",
                            "component": "storage",
                            "adapter": "generic_command",
                            "destructive": False,
                            "storage_mode": "read_only",
                            "command": ["fio", "--filename=/dev/nvme0n1", "--rw=write"],
                        }
                    ],
                }
            )

    def test_real_adapter_missing_tool_skips_quickly(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            old_path = os.environ.get("PATH", "")
            os.environ["PATH"] = temp_dir
            try:
                events = []
                runner = RealAdapterRunner({}, {"storage": []}, Path(temp_dir), events.append)
                result = runner.run_test(
                    run_id="unit",
                    profile_id="unit",
                    test={
                        "id": "cpu.missing",
                        "component": "cpu",
                        "label": "Missing CPU Tool",
                        "adapter": "stress_ng_cpu",
                        "duration_seconds": 1,
                    },
                    sensors=[],
                )
            finally:
                os.environ["PATH"] = old_path
            self.assertEqual("Skipped", result.status)
            self.assertIn("not installed", result.stderr)

    def test_real_adapter_executes_installed_tool_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            tool = Path(temp_dir) / "stress-ng"
            tool.write_text(
                "#!/usr/bin/env sh\n"
                "if [ \"$1\" = \"--version\" ]; then echo 'stress-ng fake 1.0'; exit 0; fi\n"
                "echo 'stress-ng fake run'; exit 0\n",
                encoding="utf-8",
            )
            tool.chmod(0o755)
            old_path = os.environ.get("PATH", "")
            os.environ["PATH"] = f"{temp_dir}:{old_path}"
            try:
                events = []
                runner = RealAdapterRunner({}, {"storage": []}, Path(temp_dir), events.append)
                result = runner.run_test(
                    run_id="unit",
                    profile_id="unit",
                    test={
                        "id": "cpu.fake",
                        "component": "cpu",
                        "label": "Fake CPU",
                        "adapter": "stress_ng_cpu",
                        "duration_seconds": 1,
                        "workers": 1,
                    },
                    sensors=[],
                )
            finally:
                os.environ["PATH"] = old_path
            self.assertEqual("Pass", result.status)
            self.assertIn("stress-ng fake run", result.stdout)
            self.assertEqual("stress-ng fake 1.0", result.tool_version)

    def test_per_cpu_zero_limit_means_all_logical_cpus(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            tool = Path(temp_dir) / "stress-ng"
            tool.write_text(
                "#!/usr/bin/env sh\n"
                "if [ \"$1\" = \"--version\" ]; then echo 'stress-ng fake 1.0'; exit 0; fi\n"
                "echo 'stress-ng fake per-cpu run'; exit 0\n",
                encoding="utf-8",
            )
            tool.chmod(0o755)
            old_path = os.environ.get("PATH", "")
            os.environ["PATH"] = f"{temp_dir}:{old_path}"
            try:
                events = []
                runner = RealAdapterRunner({}, {"storage": []}, Path(temp_dir), events.append)
                result = runner.run_test(
                    run_id="unit",
                    profile_id="unit",
                    test={
                        "id": "cpu.per_cpu",
                        "component": "cpu",
                        "label": "Per CPU",
                        "adapter": "stress_ng_per_cpu",
                        "duration_seconds_per_cpu": 1,
                        "max_cpus": 0,
                    },
                    sensors=[],
                )
            finally:
                os.environ["PATH"] = old_path
            self.assertEqual("Pass", result.status)
            self.assertEqual(os.cpu_count() or 1, result.metrics["logical_cpus_tested"])


if __name__ == "__main__":
    unittest.main()
