from __future__ import annotations

import argparse
import ctypes
import importlib.util
import json
import sys
import threading
from pathlib import Path
from typing import Any

import yaml

from .config import PROJECT_ROOT, ConfigError, list_profiles, load_profile, load_settings
from .inventory import collect_inventory
from .runner import PrototypeRunner


def _bootstrap_local_pyside6() -> None:
    if importlib.util.find_spec("PySide6") is not None:
        return
    stage_dir = PROJECT_ROOT / ".local-pyside6"
    site_packages = stage_dir / "usr" / "lib" / "python3" / "dist-packages"
    lib_dir = stage_dir / "usr" / "lib" / "x86_64-linux-gnu"
    if not (site_packages / "PySide6").exists():
        return
    sys.path.insert(0, str(site_packages))
    for library in ("libshiboken6.abi3.so.6.10", "libpyside6.abi3.so.6.10"):
        path = lib_dir / library
        if path.exists():
            ctypes.CDLL(str(path), mode=ctypes.RTLD_GLOBAL)


def _import_qt() -> Any:
    try:
        from PySide6.QtCore import QThread, Qt, Signal
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import (
            QApplication,
            QCheckBox,
            QComboBox,
            QFormLayout,
            QGridLayout,
            QGroupBox,
            QHBoxLayout,
            QLabel,
            QLineEdit,
            QMainWindow,
            QMessageBox,
            QPlainTextEdit,
            QProgressBar,
            QPushButton,
            QTableWidget,
            QTableWidgetItem,
            QTabWidget,
            QTextBrowser,
            QVBoxLayout,
            QWidget,
        )
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "PySide6 is not installed. Install dependencies with: "
            "python3 -m pip install -r requirements.txt "
            "or sudo apt-get install python3-pyside6.qtwidgets python3-yaml"
        ) from exc
    return {
        "QApplication": QApplication,
        "QCheckBox": QCheckBox,
        "QComboBox": QComboBox,
        "QFormLayout": QFormLayout,
        "QGridLayout": QGridLayout,
        "QGroupBox": QGroupBox,
        "QHBoxLayout": QHBoxLayout,
        "QLabel": QLabel,
        "QLineEdit": QLineEdit,
        "QMainWindow": QMainWindow,
        "QMessageBox": QMessageBox,
        "QPlainTextEdit": QPlainTextEdit,
        "QProgressBar": QProgressBar,
        "QPushButton": QPushButton,
        "QTableWidget": QTableWidget,
        "QTableWidgetItem": QTableWidgetItem,
        "QTabWidget": QTabWidget,
        "QTextBrowser": QTextBrowser,
        "QThread": QThread,
        "QVBoxLayout": QVBoxLayout,
        "QWidget": QWidget,
        "QFont": QFont,
        "Qt": Qt,
        "Signal": Signal,
    }


class _MissingSignal:
    def connect(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def emit(self, *_args: Any, **_kwargs: Any) -> None:
        return None


class _MissingThread:
    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def _missing_qt() -> dict[str, Any]:
    return {
        "QMainWindow": _MissingThread,
        "QThread": _MissingThread,
        "Signal": lambda *_args, **_kwargs: _MissingSignal(),
    }


_bootstrap_local_pyside6()

try:
    qt = _import_qt()
    _QT_IMPORT_ERROR: RuntimeError | None = None
except RuntimeError as exc:
    qt = _missing_qt()
    _QT_IMPORT_ERROR = exc


class RunWorker(qt["QThread"]):
    update = qt["Signal"](object)
    failed = qt["Signal"](str)
    completed = qt["Signal"](object)

    def __init__(self, params: dict[str, Any]) -> None:
        super().__init__()
        self.params = params
        self.abort_event = threading.Event()

    def abort(self) -> None:
        self.abort_event.set()

    def run(self) -> None:
        try:
            runner = PrototypeRunner(
                config_path=self.params["config_path"],
                report_root_override=self.params["report_root"],
            )
            report = runner.run(
                profile_id=self.params["profile_id"],
                job_reference=self.params["job_reference"],
                technician_id=self.params["technician_id"],
                customer_data_present=self.params["customer_data_present"],
                notes=self.params["notes"],
                scenario=self.params["scenario"],
                progress_callback=self.update.emit,
                abort_event=self.abort_event,
            )
        except Exception as exc:  # GUI boundary: show exact failure to technician.
            self.failed.emit(str(exc))
            return
        self.completed.emit(report)


class MainWindow(qt["QMainWindow"]):
    def __init__(self, config_path: str | None = None) -> None:
        super().__init__()
        self.config_path = config_path
        self.settings, self.settings_path = load_settings(config_path)
        self.profiles = list_profiles(self.settings)
        self.worker: RunWorker | None = None
        self.latest_report = None
        self.setWindowTitle("Support Diagnostics Prototype V1")
        self.resize(1180, 760)
        self._build_ui()
        self._load_inventory()
        self._load_profile_table()

    def _build_ui(self) -> None:
        central = qt["QWidget"]()
        layout = qt["QVBoxLayout"](central)
        self.tabs = qt["QTabWidget"]()
        layout.addWidget(self.tabs)

        self._build_start_tab()
        self._build_inventory_tab()
        self._build_selection_tab()
        self._build_dashboard_tab()
        self._build_results_tab()
        self._build_report_tab()
        self._build_settings_tab()

        self.setCentralWidget(central)

    def _build_start_tab(self) -> None:
        tab = qt["QWidget"]()
        layout = qt["QVBoxLayout"](tab)
        form_box = qt["QGroupBox"]("New Test Run")
        form = qt["QFormLayout"](form_box)
        self.job_ref = qt["QLineEdit"]()
        self.tech_id = qt["QLineEdit"]()
        self.customer_data = qt["QCheckBox"]("Customer data may be present")
        self.profile_combo = qt["QComboBox"]()
        for profile in self.profiles:
            self.profile_combo.addItem(f"{profile['name']} ({profile['id']})", profile["id"])
        default_profile = self.settings.get("runner", {}).get("default_profile")
        for index, profile in enumerate(self.profiles):
            if profile["id"] == default_profile:
                self.profile_combo.setCurrentIndex(index)
                break
        self.profile_combo.currentIndexChanged.connect(self._load_profile_table)
        self.scenario_combo = qt["QComboBox"]()
        for scenario in ("default", "pass", "warning", "fail", "skipped", "inconclusive", "aborted", "all-statuses"):
            self.scenario_combo.addItem(scenario)
        self.report_root = qt["QLineEdit"](str(self.settings.get("paths", {}).get("report_root", "/support-results")))
        self.notes = qt["QPlainTextEdit"]()
        self.notes.setPlaceholderText("Technician notes")
        self.notes.setFixedHeight(90)

        form.addRow("Job/reference", self.job_ref)
        form.addRow("Technician ID", self.tech_id)
        form.addRow("Customer data", self.customer_data)
        form.addRow("Profile", self.profile_combo)
        form.addRow("Simulation scenario", self.scenario_combo)
        form.addRow("Report root", self.report_root)
        form.addRow("Notes", self.notes)

        button_row = qt["QHBoxLayout"]()
        self.start_button = qt["QPushButton"]("Start Simulated Run")
        self.abort_button = qt["QPushButton"]("Abort")
        self.refresh_inventory_button = qt["QPushButton"]("Refresh Inventory")
        self.abort_button.setEnabled(False)
        self.start_button.clicked.connect(self._start_run)
        self.abort_button.clicked.connect(self._abort_run)
        self.refresh_inventory_button.clicked.connect(self._load_inventory)
        button_row.addWidget(self.start_button)
        button_row.addWidget(self.abort_button)
        button_row.addWidget(self.refresh_inventory_button)
        button_row.addStretch(1)

        layout.addWidget(form_box)
        layout.addLayout(button_row)
        layout.addStretch(1)
        self.tabs.addTab(tab, "Start")

    def _build_inventory_tab(self) -> None:
        tab = qt["QWidget"]()
        layout = qt["QVBoxLayout"](tab)
        self.inventory_text = qt["QPlainTextEdit"]()
        self.inventory_text.setReadOnly(True)
        font = qt["QFont"]("monospace")
        font.setStyleHint(qt["QFont"].Monospace)
        self.inventory_text.setFont(font)
        layout.addWidget(self.inventory_text)
        self.tabs.addTab(tab, "Hardware Inventory")

    def _build_selection_tab(self) -> None:
        tab = qt["QWidget"]()
        layout = qt["QVBoxLayout"](tab)
        self.profile_table = qt["QTableWidget"](0, 5)
        self.profile_table.setHorizontalHeaderLabels(["Component", "Test ID", "Label", "Tool", "Storage mode"])
        self.profile_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.profile_table)
        self.tabs.addTab(tab, "Test Selection")

    def _build_dashboard_tab(self) -> None:
        tab = qt["QWidget"]()
        layout = qt["QVBoxLayout"](tab)
        stats = qt["QGridLayout"]()
        self.current_test = qt["QLabel"]("Idle")
        self.final_status = qt["QLabel"]("Not started")
        self.report_path_label = qt["QLabel"]("")
        self.progress = qt["QProgressBar"]()
        self.progress.setRange(0, 100)
        stats.addWidget(qt["QLabel"]("Current test"), 0, 0)
        stats.addWidget(self.current_test, 0, 1)
        stats.addWidget(qt["QLabel"]("Final status"), 1, 0)
        stats.addWidget(self.final_status, 1, 1)
        stats.addWidget(qt["QLabel"]("Report path"), 2, 0)
        stats.addWidget(self.report_path_label, 2, 1)
        layout.addLayout(stats)
        layout.addWidget(self.progress)
        self.event_log = qt["QPlainTextEdit"]()
        self.event_log.setReadOnly(True)
        layout.addWidget(self.event_log)
        self.tabs.addTab(tab, "Live Dashboard")

    def _build_results_tab(self) -> None:
        tab = qt["QWidget"]()
        layout = qt["QVBoxLayout"](tab)
        self.results_table = qt["QTableWidget"](0, 6)
        self.results_table.setHorizontalHeaderLabels(["Component", "Test ID", "Label", "Tool", "Status", "Max temp"])
        self.results_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.results_table)
        self.sensor_table = qt["QTableWidget"](0, 6)
        self.sensor_table.setHorizontalHeaderLabels(["Timestamp", "CPU temp", "GPU temp", "Storage temp", "CPU load", "RAM used"])
        self.sensor_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.sensor_table)
        self.tabs.addTab(tab, "Results")

    def _build_report_tab(self) -> None:
        tab = qt["QWidget"]()
        layout = qt["QVBoxLayout"](tab)
        self.report_view = qt["QTextBrowser"]()
        layout.addWidget(self.report_view)
        self.tabs.addTab(tab, "Report Viewer")

    def _build_settings_tab(self) -> None:
        tab = qt["QWidget"]()
        layout = qt["QVBoxLayout"](tab)
        self.settings_text = qt["QPlainTextEdit"]()
        self.settings_text.setReadOnly(True)
        text = yaml.safe_dump({key: value for key, value in self.settings.items() if not key.startswith("_")}, sort_keys=False)
        self.settings_text.setPlainText(f"Config path: {self.settings_path}\n\n{text}")
        layout.addWidget(self.settings_text)
        self.tabs.addTab(tab, "Settings")

    def _load_inventory(self) -> None:
        inventory = collect_inventory()
        self.inventory_text.setPlainText(json.dumps(inventory, indent=2, sort_keys=True))

    def _load_profile_table(self) -> None:
        if not hasattr(self, "profile_table"):
            return
        profile_id = self.profile_combo.currentData()
        profile, _ = load_profile(profile_id, self.settings)
        tests = profile.get("tests", [])
        self.profile_table.setRowCount(len(tests))
        for row, test in enumerate(tests):
            values = [
                test.get("component", ""),
                test.get("id", ""),
                test.get("label", ""),
                test.get("tool", ""),
                test.get("storage_mode", "n/a"),
            ]
            for column, value in enumerate(values):
                self.profile_table.setItem(row, column, qt["QTableWidgetItem"](str(value)))

    def _start_run(self) -> None:
        if self.settings.get("gui", {}).get("require_job_reference", True) and not self.job_ref.text().strip():
            qt["QMessageBox"].warning(self, "Missing field", "Enter a job/reference before starting a run.")
            return
        if self.settings.get("gui", {}).get("require_technician_id", True) and not self.tech_id.text().strip():
            qt["QMessageBox"].warning(self, "Missing field", "Enter a technician ID before starting a run.")
            return
        params = {
            "config_path": str(self.settings_path),
            "report_root": self.report_root.text().strip() or None,
            "profile_id": self.profile_combo.currentData(),
            "job_reference": self.job_ref.text().strip(),
            "technician_id": self.tech_id.text().strip(),
            "customer_data_present": self.customer_data.isChecked(),
            "notes": self.notes.toPlainText(),
            "scenario": self.scenario_combo.currentText(),
        }
        self.worker = RunWorker(params)
        self.worker.update.connect(self._handle_update)
        self.worker.failed.connect(self._handle_failure)
        self.worker.completed.connect(self._handle_complete)
        self.start_button.setEnabled(False)
        self.abort_button.setEnabled(True)
        self.progress.setValue(0)
        self.event_log.clear()
        self.results_table.setRowCount(0)
        self.sensor_table.setRowCount(0)
        self.final_status.setText("Running")
        self.current_test.setText("Starting")
        self.tabs.setCurrentIndex(3)
        self.worker.start()

    def _abort_run(self) -> None:
        if self.worker:
            self.worker.abort()
            self.abort_button.setEnabled(False)

    def _handle_update(self, payload: dict[str, Any]) -> None:
        if payload.get("type") == "event":
            event = payload["event"]
            self.event_log.appendPlainText(f"{event.timestamp} [{event.level}] {event.message}")
            if event.test_id:
                self.current_test.setText(event.test_id)
        elif payload.get("type") == "result":
            result = payload["result"]
            self._append_result(result)
            total = max(int(payload.get("total", 1)), 1)
            index = int(payload.get("index", 0))
            self.progress.setValue(int(index / total * 100))

    def _handle_failure(self, message: str) -> None:
        self.start_button.setEnabled(True)
        self.abort_button.setEnabled(False)
        self.final_status.setText("Error")
        qt["QMessageBox"].critical(self, "Run failed", message)

    def _handle_complete(self, report: Any) -> None:
        self.latest_report = report
        self.start_button.setEnabled(True)
        self.abort_button.setEnabled(False)
        self.current_test.setText("Complete")
        self.final_status.setText(report.final_status)
        self.report_path_label.setText(report.report_dir)
        self._load_sensors(report)
        html_path = Path(report.report_dir) / "report.html"
        if html_path.exists():
            self.report_view.setHtml(html_path.read_text(encoding="utf-8"))
        self.tabs.setCurrentIndex(5)

    def _append_result(self, result: Any) -> None:
        row = self.results_table.rowCount()
        self.results_table.insertRow(row)
        max_temp = result.metrics.get("max_temperature_c", "")
        values = [result.component, result.test_id, result.label, result.tool, result.status, max_temp]
        for column, value in enumerate(values):
            self.results_table.setItem(row, column, qt["QTableWidgetItem"](str(value)))

    def _load_sensors(self, report: Any) -> None:
        self.sensor_table.setRowCount(len(report.sensors))
        for row, sample in enumerate(report.sensors):
            values = [
                sample.timestamp,
                sample.cpu_temp_c,
                sample.gpu_temp_c,
                sample.storage_temp_c,
                sample.cpu_load_percent,
                sample.ram_used_percent,
            ]
            for column, value in enumerate(values):
                self.sensor_table.setItem(row, column, qt["QTableWidgetItem"](str(value)))


def main(argv: list[str] | None = None) -> int:
    if _QT_IMPORT_ERROR is not None:
        print(str(_QT_IMPORT_ERROR), file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(prog="support-diagnostics-gui")
    parser.add_argument("--config", help="Path to settings YAML.")
    parser.add_argument("--smoke-test", action="store_true", help="Instantiate the GUI and exit without entering the event loop.")
    args = parser.parse_args(argv)
    app = qt["QApplication"]([])
    try:
        window = MainWindow(args.config)
    except ConfigError as exc:
        qt["QMessageBox"].critical(None, "Configuration error", str(exc))
        return 2
    if args.smoke_test:
        print(window.windowTitle())
        return 0
    window.show()
    return app.exec()
