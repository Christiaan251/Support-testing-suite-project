# Support Testing Suite Prototype V1

Local runnable prototype for the support PC diagnostics suite described in
`SUPPORT_TESTING_SUITE_PLAN.md`.

Prototype V1 intentionally does not build an ISO, does not use PXE, does not
upload reports, and does not run destructive storage tests. The default runner
still supports simulated diagnostic results, and the `real_smoke` profile can
run short non-destructive real adapters when the day-one tools are installed.

## What Is Included

- Python package with a CLI runner core.
- PySide6/Qt GUI entry point.
- YAML config files for settings and test profiles.
- Basic safe hardware inventory collection.
- Simulation-first test launcher with Pass, Warning, Fail, Skipped,
  Inconclusive, Aborted, and final Pass With Warnings coverage.
- Real adapter profile for `stress-ng`, `stressapptest`, `glmark2`, `vkmark`,
  `smartctl`, `nvme`, `fio`, and `sensors`.
- Heavier `real_validation` profile for all logical CPUs, high-RAM allocation,
  fullscreen GPU benchmarks, read-only raw-device SSD reads, scratch-file SSD
  writes, combined load, and cooling observation.
- Local report bundle output with JSON, HTML, event log, sensor timeline,
  inventory, raw logs, config snapshot, and checksums.
- Storage safety guard that rejects destructive storage tests in Prototype V1.

## Install Dependencies

```bash
python3 -m pip install -r requirements.txt
```

On Ubuntu, if `pip` is not installed, the required Qt modules can also be
installed from apt:

```bash
sudo apt-get install python3-pyside6.qtwidgets python3-yaml
```

For development without a system install, the local staging helper downloads
and extracts the PySide6 Debian packages into `.local-pyside6/`:

```bash
./bin/stage-local-pyside6
```

If you want editable command-line entry points:

```bash
python3 -m pip install -e .
```

Install the real diagnostic tools on Ubuntu:

```bash
./bin/install-real-tools
```

If you cannot install system packages, stage the tool packages locally:

```bash
./bin/stage-local-real-tools
```

The Python app automatically adds `.local-real-tools/usr/bin`,
`.local-real-tools/usr/sbin`, and the staged library paths when that directory
exists.

## Run The GUI

```bash
python3 -m support_testing_suite gui
```

Or, after editable install:

```bash
support-diagnostics-gui
```

There is also a local launcher script:

```bash
./bin/support-diagnostics-gui
```

`support-diagnostics-gui.desktop` points at that launcher with
`Terminal=false` for desktop-based launching.

For a headless smoke check:

```bash
QT_QPA_PLATFORM=offscreen ./bin/support-diagnostics-gui --smoke-test
```

The GUI starts in simulated mode and reads settings from
`configs/settings.yaml`.

## Run A Simulated CLI Test

The configured default report root is `/support-results`, matching the product
plan. For development on a workstation without permission to create that
folder, override the report root:

```bash
./bin/prepare-report-root
```

## Run Real Non-Destructive Smoke Tests

Check which real tools are installed:

```bash
python3 -m support_testing_suite list-tools
```

Fail the doctor check if any real-adapter tool is missing:

```bash
python3 -m support_testing_suite doctor --require-real-tools
```

Run the short real-adapter smoke profile:

```bash
python3 -m support_testing_suite run \
  --profile real_smoke \
  --job-ref REAL-SMOKE-001 \
  --technician tech01
```

Run the heavier validation profile for RMA-style testing:

```bash
python3 -m support_testing_suite run \
  --profile real_validation \
  --job-ref REAL-VALIDATION-001 \
  --technician tech01
```

For full SMART, NVMe, and read-only raw-device `fio` SSD coverage, run the
real profile with root/device access:

```bash
sudo -E python3 -m support_testing_suite run \
  --profile real_validation \
  --job-ref REAL-VALIDATION-001 \
  --technician tech01
```

The real profile is intentionally non-destructive:

- CPU: `stress-ng` all-core and per-logical-CPU tests.
- RAM: `stressapptest` and `stress-ng --vm`; validation uses percentage-based
  RAM targets instead of a tiny fixed allocation.
- GPU: `glmark2` and `vkmark` when available; validation uses fullscreen runs.
- Storage health: `smartctl` and `nvme` read-only health collection.
- Storage read load: `fio` read-only raw-device tests, which usually require
  `sudo` or block-device ACLs.
- Storage write load: `fio` scratch-file tests only. These write inside the
  report bundle, or inside a configured scratch directory, never directly to a
  raw block device.
- PSU/cooling inference: short combined CPU+memory load, plus concurrent GPU
  load when `glmark2` or `vkmark` is available, with sensor snapshots.

Or use a local override:

```bash
python3 -m support_testing_suite run \
  --profile quick_full_system \
  --job-ref DEMO-001 \
  --technician tech01 \
  --report-root ./support-results-dev
```

To exercise every result state in one run:

```bash
python3 -m support_testing_suite run \
  --profile status_showcase \
  --scenario all-statuses \
  --job-ref DEMO-STATES \
  --technician tech01 \
  --report-root ./support-results-dev
```

## Reports

Default report path:

```text
/support-results/<machine-id>/<YYYY-MM-DD>/<run-id>/
```

Each bundle contains:

- `report.html`
- `report.json`
- `sensors.jsonl`
- `events.jsonl`
- `hardware_inventory.json`
- `tool_versions.json`
- `kernel_log_excerpt.txt`
- `config/settings.yaml`
- `config/profile.yaml`
- `logs/*.stdout.log`
- `logs/*.stderr.log`
- `SHA256SUMS`

## Tests

```bash
python3 -m unittest discover -s tests
```

## Doctor Check

Check the local runtime and configured report root:

```bash
python3 -m support_testing_suite doctor
```

For development before `/support-results` has been prepared:

```bash
python3 -m support_testing_suite doctor --report-root ./support-results-dev
```
