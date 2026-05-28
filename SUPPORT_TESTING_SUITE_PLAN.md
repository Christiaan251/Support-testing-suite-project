# Support PC Component Testing Suite - Full Product Plan

Planning date: 2026-05-27

## 1. Product Goal

Build an internal technician-only PC diagnostics suite that boots from a custom Ubuntu live USB first, and later boots over the network by PXE/iPXE after project approval.

The finished system should test individual PC components and the complete PC under combined load, collect enough evidence for support decisions, and produce repeatable reports that can be attached to repair, warranty, QA, or escalation records.

Primary goal:

- Give technicians a reliable way to answer: "Is this component or full PC stable enough to pass support validation?"

Secondary goals:

- Reduce guesswork during intermittent instability troubleshooting.
- Standardize quick, standard, and extended test profiles.
- Preserve raw evidence: hardware inventory, tool versions, sensor timelines, kernel logs, test output, and final technician notes.
- Keep destructive or high-risk actions opt-in.
- Allow future network booting and central report collection.

## 2. Current Direction

The planned product is:

- Ubuntu 26.04 LTS live bootable diagnostic environment for the first build.
- GUI-first for internal technicians.
- CLI/test-runner core underneath the GUI for automation and later PXE use.
- Modular test adapters that wrap best-in-class existing tools instead of rewriting every stress test from scratch.
- Local reports only for the first build; network-upload reports later.
- Not laptop-specific in the first product version, but still safe enough not to damage laptops if one is tested accidentally.
- No paid tools in the first build. The open-source day-one stack must prove value before any approval request for commercial tools.
- Cover all major current GPU vendors from the start: NVIDIA, AMD, and Intel.
- Treat NVMe SSDs, SATA SSDs, and HDDs as separate storage classes because their SMART/health data and test capabilities differ.
- No destructive storage test may run unless a technician explicitly enables it, confirms warnings, and the report marks it clearly.
- Reports do not need company branding in the first build. Branding can be added later.

### 2.1 Confirmed First-Build Decisions

Confirmed decisions:

- Base OS: Ubuntu 26.04 LTS.
- Build target: USB live environment first.
- Network boot: planned later, not part of the first proof build.
- Tools: open-source day-one stack only.
- Paid tools: excluded from the first build.
- Reports: local-only in the first build.
- GPU coverage: NVIDIA, AMD, and Intel.
- Driver coverage: include as many Ubuntu-supported in-kernel, Mesa, firmware, and userspace driver packages as practical.
- NVIDIA proprietary driver: useful, but still a packaging/license review item before bundling.
- Future network boot server: may host tested driver packages, firmware packages, and known-good tool bundles for easy access, but production use should still be versioned and controlled.
- Storage safety: destructive tests are hidden behind explicit technician approval and must be labeled in the results.
- Report branding: not required for the first build.

## 3. Key Answers From Planning

### 3.1 Can CPU cores be tested one by one?

Yes.

On Ubuntu/Linux we can pin CPU stress workers to specific logical CPUs using CPU affinity. `stress-ng` supports `--taskset`, and Linux also has `taskset`. The suite should use this to test:

- Each logical CPU thread individually.
- Each physical core group, including SMT/hyper-thread siblings.
- P-cores and E-cores separately on Intel hybrid CPUs where topology is available.
- All cores together after isolated tests pass.

Important limitation:

- A per-core software test proves that a logical CPU/core can execute a heavy workload without detected errors, crashes, thermal runaway, or machine-check errors during the test window.
- It does not electrically certify a CPU core in complete isolation. CPU cores share cache, memory controller, power delivery, firmware behavior, cooling, and motherboard paths.

Recommended CPU isolation approach:

1. Inventory topology with `lscpu`, `/sys/devices/system/cpu`, CPU flags, NUMA data, and SMT sibling maps.
2. Run a short pinned stress test on each logical CPU.
3. Run a physical-core test using all siblings for that core.
4. Run P-core/E-core group tests where applicable.
5. Run all-core CPU tests with multiple workloads.
6. Watch for tool-reported calculation errors, process crashes, kernel MCE/EDAC/rasdaemon events, thermal throttling, clock collapse, reboots, and freezes.

### 3.2 Is there a quick memtest and an in-depth memtest?

Yes. The finished suite should have both OS-level memory tests and bare-metal memory tests.

Memory test layers:

- Quick OS-level memory stress: runs inside Ubuntu using `stressapptest` and `stress-ng`. Good for catching obvious instability quickly while the GUI and sensors are active.
- Quick bare-metal memory pass: boot Memtest86+ for one pass. Good for testing outside the OS.
- Standard memory validation: 3-hour timebox using Memtest86+ where practical plus Linux memory stress.
- Extended memory validation: 12 to 24 hours with looping bare-metal memory testing and Linux memory-controller stress.
- Future paid option: PassMark MemTest86 Pro/Site can replace or supplement Memtest86+ after approval.

Fault timing expectations:

- There is no guaranteed time to show a memory fault.
- Consistent faults can appear in minutes or during the first pass.
- Intermittent faults can require several passes, heat soak, specific memory patterns, or many hours.
- A clean quick test reduces suspicion but does not prove memory is perfect.
- Any valid memory error should be treated as a fail unless it can be proven to be caused by unsupported firmware/tool behavior.

Research note:

- PassMark states that a single MemTest86 pass is generally enough for consistent errors, but longer testing is advised for intermittent errors. Their example times are about 15 minutes for one pass and about 120 minutes for four passes, but actual time varies by CPU, RAM speed, RAM size, settings, and threading.
- Memtest86+ runs indefinitely and increments a pass after all selected tests have run. Its own documentation says one pass usually catches all but obscure errors, while longer testing is advised for intermittent issues.

## 4. Product Scope

### 4.1 In Scope

- Custom Ubuntu live USB image.
- GUI diagnostic launcher and live dashboard.
- Hardware inventory.
- Sensor collection.
- CPU tests, including per-core testing.
- Memory tests, including quick and in-depth profiles.
- GPU tests.
- Storage health and performance tests.
- Cooling/fan observation.
- PSU/power stability inference through combined load.
- Motherboard/chipset/BIOS sanity checks.
- Network adapter sanity and optional throughput tests.
- Quick, standard, and extended test profiles.
- HTML and JSON reports.
- Raw log bundle.
- Future PXE/iPXE booting plan.

### 4.2 Out of Scope for First Build

- Customer-facing mode.
- Laptop-specific battery, charger, sleep, lid, webcam, and keyboard workflows.
- Fully automated warranty decisioning.
- Destructive full-drive write testing by default.
- Windows PE boot environment.
- Cloud dashboard, unless approved later.
- Repair instructions beyond diagnostic recommendations.

## 5. Users and Workflow

Primary user:

- Internal support technician.

Secondary users:

- QA technician.
- Repair technician.
- Escalation engineer.
- Support manager reviewing reports.

Typical workflow:

1. Technician boots the PC from the diagnostic USB.
2. The GUI starts automatically.
3. Technician enters or scans job/ticket/build reference.
4. The suite collects inventory and preflight safety data.
5. Technician chooses a component test or a full profile.
6. The suite runs tests with live telemetry and hard stop rules.
7. The suite generates a report and raw log bundle.
8. Technician records final notes and pass/fail decision.
9. Later version uploads report to a central support server.

## 6. Boot Strategy

### 6.1 Phase 1: Ubuntu Live USB

Use Ubuntu 26.04 LTS live image as the first-build base.

Initial recommendation:

- Use Ubuntu 26.04 LTS because it is the current LTS for this planning cycle and gives the best starting point for newer CPU, GPU, chipset, NVMe, and network hardware support.
- Keep a fallback image based on the previous LTS with HWE kernel if driver or commercial tool compatibility is better.

Image characteristics:

- UEFI-first boot.
- Secure Boot should remain supported where practical if the Ubuntu signed boot chain is preserved and unsigned kernel modules are avoided.
- Secure Boot is important, but not a first-build blocker.
- Legacy BIOS support is optional and not included by default unless the hardware fleet requires it.
- Read-only root filesystem.
- Optional writable results partition on the USB.
- Auto-login technician desktop.
- Auto-launch diagnostic GUI.
- Include a boot menu entry for the Ubuntu GUI environment.
- Include a boot menu entry for Memtest86+.
- Include a rescue shell entry for engineering/debug use.

Build approach:

- Start from official Ubuntu ISO.
- Customize the SquashFS filesystem.
- Add day-one open-source packages only.
- Add app autostart.
- Add GRUB menu entries.
- Repack with `xorriso`.
- Test in QEMU and on physical machines.
- Generate checksums and sign the final ISO artifact.

Secure Boot policy:

- Deem Secure Boot medium-high importance for the finished product because it preserves boot-chain trust, avoids asking technicians to change customer firmware settings, and reduces the risk of booting a tampered diagnostic image.
- Do not make Secure Boot mandatory for the first proof build because custom live images, third-party drivers, unsigned boot utilities, GPU tooling, and bare-metal memory tools can complicate the signed boot chain.
- First-build target: boot with Secure Boot enabled when using the stock Ubuntu-signed kernel and signed bootloader.
- First-build fallback: document disabling Secure Boot for diagnostics when a machine or driver path blocks booting.
- Finished-product target: maintain a signed UEFI boot path and document any boot menu entries that cannot run with Secure Boot enabled.

Legacy BIOS policy:

- UEFI-only boot will likely exclude many PCs from roughly pre-2012 and some early 2012-2014 systems that were shipped or configured in legacy-only mode.
- Most Windows 8-era and newer OEM PCs should have UEFI capability, but some may have Secure Boot disabled, CSM enabled, outdated keys, or firmware quirks.
- Recommendation: first build UEFI-only unless the company still services pre-2012 or legacy-only systems.
- If older systems matter, add a separate legacy BIOS build target later instead of complicating the first proof build.

### 6.2 Phase 2: Network Boot

After approval, add PXE/iPXE booting.

Recommended approach:

- Use iPXE for a flexible boot menu and HTTP downloads.
- Use a controlled PXE discovery method: dedicated support VLAN, ProxyDHCP, or network-admin-approved DHCP/IP helper configuration.
- Avoid global DHCP option changes on the production subnet unless network administration explicitly approves them.
- Use TFTP only for the first-stage boot where needed.
- Serve large assets over HTTP.
- Boot Ubuntu live through casper network boot parameters.
- Provide separate menu entries for:
  - Support Diagnostics GUI
  - MemTest86 Site Edition if purchased
  - Memtest86+
  - Rescue shell
  - Firmware update tools if approved

Network boot architecture options:

- Small lab option: `dnsmasq` + TFTP + HTTP + iPXE scripts.
- Managed fleet option: Canonical MAAS if the company wants machine inventory, commissioning workflows, DHCP integration, and later bare-metal provisioning.
- Hybrid option: Existing corporate DHCP with DHCP relay/options plus dedicated HTTP/iPXE server.

Network boot requirements:

- Dedicated support VLAN or isolated lab network is strongly recommended.
- Avoid interfering with production DHCP.
- Report upload endpoint should use HTTPS.
- PXE server should log MAC address, serial number where available, selected image, start time, and report upload status.
- Company-wide same-subnet access is a risk for PXE. PXE uses DHCP-style broadcast discovery, so a PXE responder or DHCP option mistake can affect any machine on that broadcast domain that tries to network boot.
- Do not place an unrestricted PXE service on the company-wide production subnet.
- Safer future options:
  - Dedicated support VLAN.
  - Isolated bench switch.
  - ProxyDHCP/iPXE responder limited to known MAC addresses.
  - Temporary PXE service enabled only during support windows.
  - Firewall and DHCP controls approved by network administration.
- The future boot server can host tested driver packages and diagnostic bundles over HTTP, but those packages should be versioned and tied to a diagnostic image release.

## 7. System Architecture

### 7.1 Recommended Software Shape

Use a layered design:

- GUI: technician-facing desktop app.
- Runner core: CLI-capable orchestrator used by GUI and future automation.
- Tool adapters: wrappers around diagnostic tools.
- Sensor service: continuous sampling and threshold enforcement.
- Report builder: JSON, HTML, optional PDF.
- Artifact store: local USB/results disk and later network upload.
- Config profiles: YAML/JSON test definitions.

Pragmatic implementation recommendation:

- Core runner: Python or Go.
- GUI: PySide6/Qt if using Python, or a web UI served locally if using Go.
- Reports: JSON first, HTML rendered from templates.
- Configuration: YAML for human-edited profiles.
- Raw logs: preserve exact stdout/stderr and tool output files.

Reasoning:

- The value is in orchestration, safety, logging, and repeatability.
- Existing tools already do the hard stress workloads better than a new custom stress engine.
- A CLI core makes PXE automation and future headless use easier.

### 7.2 Main Modules

Inventory module:

- Collect CPU, motherboard, BIOS/UEFI, RAM, GPU, storage, network, USB, OS, kernel, drivers, firmware, and device tree.
- Tools/APIs: `lscpu`, `lspci`, `lsusb`, `dmidecode`, `lshw`, `nvme`, `smartctl`, `/sys`, `/proc`, GPU vendor CLIs.

Sensor module:

- Collect temperatures, clocks, fan speeds, voltages where available, power, utilization, throttling flags, SMART/NVMe temperatures, and GPU telemetry.
- Tools/APIs: Linux hwmon, lm-sensors, `sensors`, `nvidia-smi`, NVIDIA DCGM, AMD SMI, Intel GPU tooling where available.

Runner module:

- Starts tests.
- Tracks process lifecycle.
- Enforces timeouts.
- Handles cancellation.
- Captures logs.
- Marks result status.
- Handles reboots into bare-metal memory tools where possible.

Safety watchdog:

- Runs independently from test adapters.
- Stops tests when thresholds are exceeded.
- Flags unresponsive sensors.
- Records kernel errors during the run.

Report module:

- Generates technician-readable report.
- Generates machine-readable JSON.
- Bundles raw logs and configs.
- Hashes final artifacts.

GUI module:

- Provides test selection, live progress, sensor charts, event timeline, warnings, report viewer, and export/upload actions.

## 8. Tooling Strategy

The suite should use the best tools available, grouped by licensing and purpose.

### 8.1 Decided Day-One Starting Stack

Decision:

- Start with an Ubuntu live environment and the open-source tooling below.
- This stack is intended to be usable from day one without management purchase approval, assuming internal use and normal open-source license compliance.
- Paid or commercially restricted tools must remain optional future integrations until approved.

Day-one boot and platform tools:

- Ubuntu live environment.
- iPXE later, during the network boot phase.

Day-one CPU and system stress tools:

- `stress-ng`.

Day-one memory tools:

- Memtest86+.
- `stressapptest`.

Day-one storage tools:

- `smartmontools` / `smartctl`.
- `nvme-cli`.
- `fio`.

Day-one sensors and inventory tools:

- lm-sensors.
- Linux hwmon/sysfs.
- `lscpu`.
- `lspci`.
- `lsusb`.
- `dmidecode`.
- `lshw`.

Day-one GPU sanity tools:

- `glmark2`.
- `vkmark`.

Day-one network tools:

- `iperf3`.
- `ethtool`.

Day-one implementation rule:

- The first build should make this stack work well before adding paid tools.
- Reports and the GUI should identify the exact tool used for each result so paid tools can be added later without changing the report model.

### 8.2 Core Open-Source / Freely Available Tools

CPU and system stress:

- `stress-ng`: broad Linux stress tool with CPU, memory, IO, filesystem, scheduler, and kernel stressors. Supports CPU affinity via `--taskset`.

Memory:

- Memtest86+: open-source bare-metal memory tester.
- `stressapptest`: Google-origin userspace memory and IO stress test that stresses memory traffic and checks data.
- `stress-ng` VM/memory stressors.

Storage:

- `smartmontools` / `smartctl`: SMART health for ATA/SATA/SCSI/SAS/NVMe where supported.
- `nvme-cli`: NVMe identify, SMART/health log, self-tests where supported.
- `fio`: flexible IO workload testing.
- Storage adapters must distinguish NVMe SSDs, SATA SSDs, and HDDs because the health fields, self-test support, thermal thresholds, and wear indicators differ.

Sensors and inventory:

- lm-sensors.
- Linux hwmon/sysfs.
- `dmidecode`, `lshw`, `lspci`, `lsusb`, `lscpu`.

GPU:

- `glmark2`: OpenGL sanity/benchmark.
- `vkmark`: Vulkan sanity/benchmark.
- NVIDIA `nvidia-smi` where NVIDIA proprietary driver is available.
- AMD SMI where supported.
- Intel GPUs through the Linux kernel `i915`/`xe` driver stack, Mesa, Vulkan/OpenGL tooling, and available Intel userspace telemetry packages where practical.

Network:

- `iperf3`.
- `ethtool`.
- `ping`, `mtr` or equivalent.

### 8.3 Tools Requiring License Review Or Management Approval

Prime95/mprime:

- Widely used CPU torture test with verifiable workloads.
- Useful candidate for CPU validation, but redistribution and internal commercial use terms should be reviewed before bundling.

y-cruncher:

- Strong CPU/RAM stability workload with component stress testing and Linux support.
- Treat as a future approval item for this project because commercial/business use needs license review or permission.

NVIDIA proprietary driver / `nvidia-smi`:

- Valuable for NVIDIA GPU telemetry and load visibility.
- Treat as a packaging/license review item before bundling in a redistributed custom ISO.

NVIDIA DCGM Diagnostics:

- Strong option for supported NVIDIA workstation/data-center GPUs.
- Treat as future approval/review because it depends on NVIDIA software terms and supported GPU classes.

AMD SMI/ROCm tooling:

- Useful for supported AMD GPUs.
- Some AMD tooling is open-source, but packaging, hardware support, and redistribution should be checked during implementation.

### 8.4 Commercial / Licensed Tools Worth Approving

OCCT for Linux:

- Strong candidate for the main GUI/manual stress engine if licensing permits.
- Linux version is officially available.
- Covers CPU, GPU, memory, power/PSU-style stress, monitoring, and reports.
- Should be evaluated for redistribution inside a custom live ISO and for business license terms.

PassMark MemTest86 Pro or Site Edition:

- Strong candidate for professional memory validation.
- UEFI support, reports, automation, configuration, and PXE support depending on edition.
- Site Edition is especially relevant for future PXE/network boot workflows.

Optional vendor diagnostics:

- NVIDIA DCGM Diagnostics for supported NVIDIA GPUs, especially workstation/data-center cards.
- AMD SMI/ROCm tooling for supported AMD GPUs.
- Manufacturer-specific SSD tools if Linux-compatible and redistribution is allowed.

### 8.5 Tool Selection Principle

Do not rely on a single stress tool as the source of truth.

Use multiple workloads because different faults appear under different conditions:

- Small FFT / CPU-heavy workloads expose CPU/cache/cooling issues.
- Memory traffic workloads expose RAM, IMC, cache coherency, and motherboard path issues.
- GPU workloads expose graphics, VRAM, driver, PCIe, and power issues.
- Combined CPU+GPU workloads expose PSU, VRM, case airflow, and total-system instability.
- Storage workloads expose media, controller, firmware, thermal, and cabling issues.

## 9. Test Profiles

### 9.1 Result Statuses

Every test returns one of:

- Pass
- Warning
- Fail
- Skipped
- Inconclusive
- Aborted

Status meaning:

- Pass: test completed with no detected issue and required telemetry was available.
- Warning: test completed but found risk, degraded behavior, missing sensor data, high temperature, throttling, or borderline performance.
- Fail: test detected an error, crash, hardware event, unsafe condition, or requirement breach.
- Skipped: test was not applicable or tool/hardware was unavailable.
- Inconclusive: test ran but evidence was insufficient.
- Aborted: technician or watchdog stopped the test.

### 9.2 Quick Profile

Purpose:

- Fast triage.
- Confirm basic detection and catch obvious faults.

Expected duration:

- Depends on selected components.
- Full quick profile target: 20 to 60 minutes.

Included:

- Inventory and sensors.
- Idle baseline: 3 to 5 minutes.
- CPU per-logical-CPU smoke test: 30 to 60 seconds each, with a maximum cap on high-core-count systems.
- CPU all-core stress: 5 to 10 minutes.
- Memory OS quick test: 10 to 20 minutes or configured percentage/time.
- Storage SMART/NVMe health.
- Storage short self-test if supported and practical.
- GPU render sanity: 5 to 10 minutes.
- Basic network adapter/link test.
- Cooling ramp and cooldown observation.

Use when:

- Front-counter triage.
- Quick post-repair check.
- Before deciding whether standard testing is needed.

### 9.3 Standard Profile

Purpose:

- Main support validation profile.
- User requested duration: 3 hours.

Expected duration:

- 3 hours target.

Recommended schedule:

1. Preflight and baseline: 10 minutes.
2. CPU isolated/per-core sweep: 20 to 45 minutes, adaptive cap based on core count.
3. CPU all-core mixed workload: 30 to 45 minutes.
4. Memory OS stress: 45 to 60 minutes.
5. GPU/VRAM stress: 30 to 45 minutes.
6. Storage health plus safe IO: 15 to 30 minutes.
7. Combined CPU+GPU+memory load: 30 to 45 minutes.
8. Cooldown and event-log review: 10 minutes.

Notes:

- On machines with many CPU cores, per-core testing must be capped so the profile still fits 3 hours.
- If the technician selects memory-only standard mode, use the full 3 hours for memory.
- If a fail occurs, stop by default and enter isolation workflow.

### 9.4 Extended Profile

Purpose:

- Intermittent issue reproduction.
- Burn-in.
- New-build validation.
- RMA confidence testing.

Expected duration:

- 12 to 24 hours.

Recommended schedule:

- Baseline: 10 minutes.
- Memory-heavy phase: 2 to 4 hours.
- CPU-heavy phase: 2 to 4 hours.
- GPU-heavy phase: 2 to 4 hours.
- Combined load phase: 4 to 8 hours.
- Alternating cycles for the remaining time.
- Periodic cooldown intervals to reveal heat-cycle faults.
- Final cooldown and log review: 10 to 20 minutes.

Optional:

- Bare-metal Memtest86+ overnight loop.
- PassMark MemTest86 Pro cache-disabled test only when explicitly chosen, because it can take more than 24 hours on modern high-memory systems.

## 10. Component Test Plans

### 10.1 CPU Test Plan

Inventory:

- CPU model.
- Socket count.
- Physical cores.
- Logical CPUs.
- P-core/E-core topology if available.
- Cache sizes.
- Microcode.
- CPU flags/instruction sets.
- Governor and frequency policy.
- Turbo/boost state.
- NUMA topology.

Quick tests:

- Per-logical-CPU pinned smoke test.
- All-core stress-ng CPU method mix.

Standard tests:

- Per-core sweep with pinned stress.
- All-core stress-ng.
- Thermal and clock stability check.
- Future optional, after license review: mprime/Prime95 or y-cruncher component stress tests.

Extended tests:

- Alternating `stress-ng` workloads.
- Future optional, after license review: alternate mprime/Prime95 and y-cruncher with `stress-ng`.
- Include AVX and non-AVX profiles where applicable.
- Include cooldown intervals.

CPU pass criteria:

- No calculation errors.
- No process crash.
- No kernel MCE/EDAC fatal error.
- No reboot/freeze.
- No thermal shutdown.
- No sustained severe throttling beyond configured policy.
- Clocks do not collapse abnormally compared with CPU class and cooling.

CPU warning criteria:

- Thermal throttling observed but no crash.
- Sensor coverage incomplete.
- Performance far below similar hardware baseline.
- Core-specific instability suspected but not reproduced.
- Firmware/microcode unusually old.

### 10.2 RAM / Memory Test Plan

Inventory:

- Total memory.
- DIMM count and slots.
- Speed.
- Channels.
- JEDEC/XMP/EXPO where available.
- ECC support and ECC enabled state where available.
- SPD details where accessible.

Quick tests:

- SPD/inventory consistency check.
- Linux memory stress with `stressapptest` for 10 to 20 minutes.
- `stress-ng` VM verify workload.
- Optional one-pass Memtest86+ if technician selected memory-only quick test and time allows.

Standard tests:

- 3-hour memory-focused option:
  - Memtest86+ for as much of the 3-hour window as possible, or
  - Linux memory stress with `stressapptest` and `stress-ng` when GUI telemetry is needed.
- Default full-system standard profile:
  - 45 to 60 minutes Linux memory stress plus combined load phase.

Extended tests:

- 12 to 24 hour Memtest86+ loop.
- Alternate with `stressapptest` and `stress-ng` to stress IMC and memory traffic under OS.
- Future optional, after license review: add y-cruncher memory-heavy workloads.
- Heat-soak phase with GPU active can be used to raise case/RAM temperature when reproducing intermittent faults.

Memory fail criteria:

- Any valid memory error.
- ECC uncorrectable error.
- Repeated ECC correctable errors beyond policy.
- stressapptest data mismatch.
- Memtest86+ error.
- Future optional, after license review: y-cruncher error under stock settings.
- Crash/reboot during memory phase.

Memory warning criteria:

- XMP/EXPO enabled on an unstable or unsupported configuration.
- DIMMs not in recommended slots.
- Single-channel when dual-channel expected.
- SPD unreadable.
- RAM temperature high where sensors are available.

Isolation workflow:

1. If memory fails, record test, address, failing pattern, CPU core if reported, and timestamp.
2. Retest with XMP/EXPO disabled.
3. Test one DIMM at a time.
4. Test known-good DIMM in suspected slot.
5. Identify whether fault follows DIMM, slot, CPU memory controller, or motherboard.

### 10.3 GPU Test Plan

Inventory:

- GPU model.
- Vendor.
- Driver.
- PCIe link speed/width.
- VRAM size.
- Display outputs detected.
- Vulkan/OpenGL capability.
- Power limits where available.
- GPU sensors available.

Vendor coverage:

- NVIDIA:
  - Detect PCI ID, kernel driver, OpenGL/Vulkan renderer, and proprietary driver availability.
  - Use `nvidia-smi` only when the NVIDIA proprietary driver is available and licensing/packaging is approved for the image.
  - Record NVIDIA Xid/kernel errors when present.
- AMD:
  - Detect PCI ID, kernel driver, Mesa renderer, Vulkan/OpenGL capability, and AMD SMI/ROCm telemetry where available.
  - Record GPU reset, ring timeout, amdgpu, and PCIe errors from kernel logs.
- Intel:
  - Detect integrated and discrete Intel GPUs, including Intel Arc.
  - Use Linux kernel `i915`/`xe`, Mesa, Vulkan/OpenGL renderer strings, and available Intel telemetry packages where practical.
  - Record GPU hangs, resets, and driver errors from kernel logs.

Quick tests:

- GPU detection.
- Driver loaded check.
- Basic OpenGL/Vulkan render sanity.
- Short GPU load.
- Basic VRAM allocation test where available.

Standard tests:

- OCCT GPU/VRAM if licensed.
- `glmark2`/`vkmark` for open-source graphics sanity.
- NVIDIA DCGM diagnostics for supported NVIDIA GPUs.
- Vendor telemetry logging.
- PCIe error log check.

Extended tests:

- Long GPU stress.
- VRAM stress.
- Combined CPU+GPU load.
- Multiple display-output checks if support process requires it.

GPU fail criteria:

- Driver reset.
- Xid or equivalent GPU error.
- Render test crash.
- VRAM error.
- Artifacting confirmed by visual or automated method.
- Thermal shutdown.
- PCIe link errors under load.

GPU warning criteria:

- Unexpected PCIe lane width/speed.
- High temperature or hotspot.
- Missing GPU telemetry.
- Driver fallback or software rendering.
- Performance significantly below hardware class.

### 10.4 Storage Test Plan

Inventory:

- Drive model.
- Serial number.
- Firmware.
- Capacity.
- Interface.
- Link speed.
- NVMe namespace info.
- SMART/NVMe health.
- Temperature.
- Power-on hours.
- Error counters.
- Percentage used/endurance where reported.

Storage classes:

- NVMe SSD:
  - Use `nvme-cli` and `smartctl`.
  - Read NVMe Identify Controller data.
  - Read SMART/Health Information log.
  - Capture Critical Warning, Composite Temperature, Available Spare, Percentage Used, Media and Data Integrity Errors, Error Information Log Entries, Warning Composite Temperature Threshold, and Critical Composite Temperature Threshold where available.
  - Use NVMe device-reported WCTEMP/CCTEMP thresholds instead of assuming one universal NVMe temperature.
- SATA SSD:
  - Use `smartctl`.
  - Capture SMART overall health, temperature, wear/endurance attributes where exposed, CRC/link errors, reallocation-related attributes, power-on hours, and self-test results.
  - Expect vendor-specific wear attributes. Do not compare raw values across vendors without an adapter mapping.
- HDD:
  - Use `smartctl`.
  - Capture SMART overall health, temperature, reallocated sectors, current pending sectors, offline uncorrectable sectors, UDMA CRC errors, seek/read error indicators, power-on hours, and self-test results.
  - Treat pending or uncorrectable sectors as high risk even if the drive has not yet failed SMART overall health.
- USB-attached storage:
  - Attempt SAT/NVMe pass-through.
  - Mark telemetry as incomplete when a USB bridge hides SMART/NVMe details.

Safe default tests:

- SMART/NVMe health read.
- SMART short self-test where supported.
- NVMe self-test where supported.
- Read-only performance sample.
- File-based fio test only on approved scratch area, not on customer data partitions by default.

Optional destructive tests:

- Full write/read verification.
- Secure erase/sanitize validation.
- Surface write test.

These must require explicit technician confirmation and should be restricted to blank/new/test drives or approved RMA workflows.

Destructive storage-test requirements:

- Hidden from the normal quick/standard/extended profiles.
- Requires admin/technician confirmation.
- Shows a clear warning that data may be overwritten or destroyed.
- Requires drive selection by model, serial, and device path.
- Requires a final confirmation immediately before execution.
- Marks the report with `destructive_storage_test: true`.
- Records which drive was targeted and which technician approved it.

Storage fail criteria:

- SMART overall health fail.
- NVMe critical warning.
- Media/data integrity errors.
- Reallocated/pending/uncorrectable sectors beyond policy.
- Self-test fail.
- IO error during read/write test.
- Severe thermal shutdown/throttle.

Storage warning criteria:

- High temperature.
- Firmware outdated for known issue.
- Performance below class.
- High endurance usage.
- USB bridge hides SMART/NVMe detail.

### 10.5 Motherboard / BIOS / Firmware Test Plan

Inventory:

- Board manufacturer/model.
- BIOS/UEFI version/date.
- Secure Boot state.
- TPM state.
- PCIe device tree.
- PCIe negotiated speeds/widths.
- USB controllers.
- SATA/NVMe controllers.
- Audio/network devices.
- Unknown devices.

Tests:

- Device enumeration.
- PCIe link sanity.
- Kernel hardware error log review.
- AER/PCIe error review.
- USB port sample test if the process defines a port checklist.
- Firmware age and known-issue check once support knowledge base exists.

Fail criteria:

- Critical device missing.
- PCIe device drops under load.
- Repeated AER fatal errors.
- Firmware blocks required boot/test path.

Warning criteria:

- Unknown device.
- Link speed lower than expected.
- Old BIOS with known instability issue.
- Secure Boot prevents approved diagnostic tools.

### 10.6 Cooling Test Plan

Inventory:

- Available CPU/GPU/board temperature sensors.
- Fan RPM sensors.
- Pump sensor if available.
- Fan controller visibility.

Tests:

- Idle baseline.
- Temperature ramp under CPU load.
- Temperature ramp under GPU load.
- Combined-load thermal behavior.
- Cooldown time after load stops.

Fail criteria:

- Thermal shutdown.
- Temperature exceeds stop threshold.
- Fan/pump reports zero RPM under load when expected.
- Temperature keeps rising without stabilizing.

Warning criteria:

- Thermal throttling.
- High idle temperature.
- Slow cooldown.
- Missing fan telemetry.

### 10.7 PSU / Power Stability Test Plan

Software cannot fully certify a PSU. The suite can infer power problems by combined load behavior.

Tests:

- CPU+GPU combined stress.
- CPU+GPU+memory combined stress.
- Monitor sudden shutdowns/reboots.
- Monitor kernel hardware errors.
- Monitor voltage sensors if available, but treat motherboard voltage readings as advisory.
- OCCT power test if licensed.

Fail criteria:

- Shutdown/reboot under combined load.
- Repeated GPU driver resets under power load.
- MCE/PCIe errors correlated with load.
- Voltage telemetry beyond configured policy if reliable.

Warning criteria:

- PSU suspicion without reproducible failure.
- Missing voltage telemetry.
- Load passes but only with severe throttling.

### 10.8 Network Test Plan

Inventory:

- NIC model.
- Driver.
- Link speed.
- Duplex.
- MAC address.
- Firmware where available.

Tests:

- Link check.
- DHCP/static network check.
- Gateway ping if network is available.
- DNS check if allowed.
- `iperf3` to local support endpoint.
- Packet loss and jitter sample.

Fail criteria:

- NIC not detected.
- Cannot link on known-good cable/port.
- Packet loss on local endpoint.
- Throughput far below negotiated speed under known-good network.

Warning criteria:

- Driver fallback.
- Unknown firmware.
- No test endpoint available.

## 11. Safety Rules

The suite must stop or warn based on configurable thresholds.

Default hard stops should include:

- CPU temperature exceeds configured maximum.
- GPU core or hotspot temperature exceeds configured maximum.
- NVMe/SSD temperature exceeds configured write-stop maximum.
- Fan/pump failure indication under load.
- SMART/NVMe critical warning appears.
- ECC uncorrectable error.
- Kernel MCE fatal event.
- GPU Xid or equivalent critical event.
- System becomes unresponsive.
- Technician cancels test.

Default warnings should include:

- CPU thermal throttling.
- GPU throttling.
- High but not critical temperatures.
- Missing sensors for a tested component.
- High drive wear/endurance usage.
- Unusually low performance compared with expected class.
- Old BIOS/firmware where a known issue exists.

Safety principles:

- Default profiles should be conservative.
- Extreme stress must be opt-in.
- Destructive storage tests must be opt-in.
- Do not write to customer drives unless the technician explicitly selects a write test.
- Preserve a clear event trail for any watchdog stop.

### 11.1 First-Pass Temperature Reference

Temperature limits must be model-aware. The values below are starting policy defaults, not a replacement for reading the exact CPU/GPU/drive specification or device-reported threshold.

CPU:

- Intel desktop CPU:
  - Vendor reference: Intel says maximum junction temperature varies by product and is usually 100°C to 110°C. The exact value should be read from Intel ARK or technical documentation.
  - V1 warning: 10°C below detected Tjmax, or 90°C if unknown.
  - V1 hard stop: detected Tjmax, or 100°C if unknown.
- AMD Ryzen non-X3D desktop CPU:
  - Vendor reference: AMD Ryzen desktop specifications commonly list Operating Temperature / Tjmax as 95°C for modern Ryzen non-X3D parts, but the exact model must be checked.
  - V1 warning: 90°C.
  - V1 hard stop: 95°C unless the detected model says otherwise.
- AMD Ryzen X3D desktop CPU:
  - Vendor reference: some X3D models have lower limits, for example Ryzen 7 7800X3D is listed at 89°C Tjmax by AMD.
  - V1 warning: 84°C.
  - V1 hard stop: 89°C unless the detected model says otherwise.

GPU:

- NVIDIA GeForce:
  - Vendor reference: NVIDIA says the maximum operating temperature varies by GPU and should be checked on the product page. RTX 4090 Founders Edition lists Maximum GPU Temperature as 90°C.
  - V1 warning: 83°C to 85°C core temperature.
  - V1 hard stop: 90°C core temperature unless the detected model says otherwise.
  - If hotspot or memory temperature is exposed, record it separately and use model/vendor thresholds where available.
- AMD Radeon:
  - Vendor reference: AMD Radeon cards expose GPU temperature and junction/hotspot temperature. Public AMD guidance and support discussions commonly reference up to 110°C junction/hotspot for modern Radeon families, but card/vendor behavior can vary.
  - V1 warning: 85°C core or 100°C hotspot/junction.
  - V1 hard stop: 95°C core or 110°C hotspot/junction unless the detected model says otherwise.
- Intel Arc / Intel graphics:
  - Vendor reference: public consumer Arc pages do not consistently publish a single universal max temperature. Intel data-center GPU material references 100°C maximum Tjunction, but that should not be blindly applied to all consumer Arc cards.
  - V1 warning: 85°C GPU temperature.
  - V1 hard stop: 95°C GPU temperature unless the detected model or telemetry exposes a better threshold.
  - Treat Intel GPU thresholds as provisional until validated on real Arc and integrated Intel systems.

Memory:

- DDR4:
  - Vendor reference: Kingston DDR4 gaming modules list 0°C to 85°C operating temperature. Some DDR4 DRAM specifications define normal operation to 85°C and extended operation to 95°C with refresh changes.
  - V1 warning: 75°C if DIMM temperature sensors are available.
  - V1 hard stop: 85°C unless the module vendor says otherwise.
- DDR5:
  - Vendor reference: Corsair states DDR5 operating temperature is 0°C to 95°C. Kingston DDR5 gaming modules commonly list 0°C to 85°C.
  - V1 warning: 75°C to 80°C if DIMM temperature sensors are available.
  - V1 hard stop: 85°C by default, or 95°C only when the specific module/vendor supports it and the system remains stable.

Storage:

- NVMe SSD:
  - Vendor reference: NVMe drives expose Warning Composite Temperature Threshold and Critical Composite Temperature Threshold through Identify Controller data where supported. Samsung 990 PRO lists 0°C to 70°C operating temperature.
  - V1 warning: device WCTEMP if available, otherwise 70°C.
  - V1 hard stop: device CCTEMP if available, otherwise 85°C.
- SATA SSD:
  - Vendor reference: Samsung 870 EVO lists 0°C to 70°C operating temperature. Many consumer SATA SSDs are similar, but check the model.
  - V1 warning: 65°C.
  - V1 hard stop: 70°C unless the device reports a lower threshold.
- HDD:
  - Vendor reference: WD Blue and Seagate BarraCuda documentation list 0°C to 60°C operating temperature for common desktop HDDs.
  - V1 warning: 50°C to 55°C.
  - V1 hard stop: 60°C.

Motherboard, chipset, VRM, and PSU:

- Motherboard chipset:
  - Model-specific. V1 warning at 85°C and hard stop at 95°C unless board documentation provides a threshold.
- VRM/MOS:
  - Model-specific and often not reliably labeled. V1 warning at 95°C and hard stop at 105°C only when the sensor label is trusted.
- PSU:
  - Do not attempt to certify PSU temperature through software unless a digital PSU exposes reliable telemetry. Use shutdowns, reboots, voltage warnings, and combined-load instability as evidence instead.

Temperature-reporting rule:

- The report must show the actual measured maximum, the threshold source, and whether the threshold came from the device, a model-specific database, or the V1 default table.

## 12. GUI Requirements

Main GUI screens:

- Start / job info.
- Hardware inventory.
- Test selection.
- Live run dashboard.
- Sensor charts.
- Event timeline.
- Results summary.
- Report viewer.
- Export/upload.
- Settings/admin.

Test selection:

- Quick full system.
- Standard full system - 3 hours.
- Extended full system - 12 hours.
- Extended full system - 24 hours.
- Component-only tests:
  - CPU
  - CPU per-core
  - Memory quick
  - Memory in-depth
  - GPU
  - Storage
  - Cooling
  - Network
  - Combined load

Live dashboard:

- Current test.
- Elapsed and remaining time.
- Pass/warning/fail counters.
- CPU temp, clocks, load, throttling.
- GPU temp, clocks, load, throttling.
- RAM usage and errors.
- Drive temp/health.
- Fan RPM where available.
- Event log tail.
- Stop button.

Technician controls:

- Pause where safe.
- Abort.
- Mark visual artifact observed.
- Add note.
- Export report.
- Upload report.
- Reboot to memory test.

Admin controls:

- Thresholds.
- Tool paths.
- Test profile definitions.
- License keys/config where allowed.
- Network upload endpoint.
- Report branding.

## 13. Reports and Evidence

Every completed run should produce:

- `report.html`
- `report.json`
- `sensors.csv` or `sensors.jsonl`
- `events.jsonl`
- Raw tool logs.
- Hardware inventory JSON.
- Test profile/config used.
- Tool versions.
- Kernel log excerpt for test window.
- Report bundle checksum.

Report should include:

- Job/ticket/build reference.
- Technician name/ID.
- Machine serial number where available.
- Motherboard/CPU/RAM/GPU/storage details.
- BIOS/UEFI version.
- Test profile.
- Start/end time.
- Pass/warning/fail summary.
- Per-component results.
- Thermal graphs.
- Event timeline.
- Failure evidence.
- Recommendation:
  - Pass
  - Retest required
  - Component isolation required
  - Replace suspected component
  - Escalate

Storage location:

- USB results partition initially.
- Later: local network report collector.

Suggested path:

```text
/support-results/<machine-serial-or-mac>/<YYYY-MM-DD>/<run-id>/
```

## 14. Data Model Sketch

Each test result should have:

```json
{
  "run_id": "2026-05-27T09-30-00Z-example",
  "component": "cpu",
  "test_id": "cpu.per_core.logical_7",
  "tool": "stress-ng",
  "tool_version": "captured at runtime",
  "profile": "standard",
  "status": "Pass",
  "started_at": "2026-05-27T09:30:00Z",
  "ended_at": "2026-05-27T09:33:00Z",
  "duration_seconds": 180,
  "metrics": {
    "max_temperature_c": 82.1,
    "max_throttle_observed": false
  },
  "events": [],
  "artifacts": [
    "logs/cpu.per_core.logical_7.stdout.log"
  ]
}
```

Each test module should be definable by a manifest:

```yaml
id: cpu.per_core
component: cpu
requires_root: false
destructive: false
supports_quick: true
supports_standard: true
supports_extended: false
default_timeout_seconds: 60
tool:
  name: stress-ng
  command_template: "stress-ng --cpu 1 --taskset {cpu_id} --cpu-method matrixprod --verify --metrics-brief --timeout {timeout}s"
pass_fail:
  fail_on_exit_codes: [1, 2, 3]
  fail_on_kernel_mce: true
  warn_on_thermal_throttle: true
```

## 15. What Still Needs To Be Planned Before Building

This plan is close enough to guide the product direction. The decisions below lock the first build direction and identify the remaining operational items that still need agreement before technicians rely on the suite.

### 15.1 Version 1 Scope Lock

Prototype V1 includes:

- Local runnable application on the current Ubuntu 26.04 workstation before any ISO/live USB work starts.
- Python + PySide6/Qt GUI.
- CLI/test-runner core underneath the GUI.
- Settings in config files, not an admin dashboard.
- Open-source day-one stack only.
- Local report output only.
- Reports stored under `/support-results/<machine-id>/<date>/<run-id>/` by default.
- Desktop/workstation PCs only.
- No laptop-specific workflow.
- No destructive storage execution in Prototype V1.
- NVIDIA, AMD, and Intel GPU detection/render sanity support where available.

Prototype V1 excludes:

- ISO/live USB creation.
- PXE/network boot.
- Paid tools.
- Customer-facing mode.
- Windows diagnostics.
- Automated report upload.
- Repair instructions.
- Firmware flashing.
- Full production-line automation.
- Destructive storage testing.
- Admin/settings dashboard.

Later bootable V1 includes:

- Ubuntu 26.04 LTS live USB.
- UEFI-only boot.
- Secure Boot documented as a limitation where it blocks booting.
- No PXE yet, but architecture must support PXE later.

### 15.2 Supported Hardware Matrix

Define the first supported hardware range:

- CPU vendors: Intel and AMD.
- GPU vendors: NVIDIA, AMD, and Intel detection, inventory, basic render sanity, and telemetry where Linux exposes it.
- Storage: NVMe SSD, SATA SSD, HDD, and USB-attached drives with limited telemetry.
- RAM: DDR4 and DDR5 desktop systems.
- Boot: UEFI first.
- Secure Boot: supported where practical, but not a first-build blocker.
- Legacy BIOS: excluded by default from the first build unless the company still services pre-2012 or legacy-only machines.

The hardware matrix should include known-good and known-bad machines for validation.

### 15.3 Exact Test Profiles

Lock the exact timings and behavior for:

- Quick full system.
- CPU-only quick.
- CPU per-core quick.
- Memory quick.
- Storage health quick.
- GPU quick.
- Standard full system - 3 hours.
- Extended full system - 12 hours.
- Extended full system - 24 hours.
- Memory-only in-depth.

Resolved behavior decisions:

- Stop immediately on hard safety failures.
- Continue collecting evidence on non-critical warnings.
- A machine can pass with warnings, but the final status must be `Pass With Warnings`, not plain `Pass`.
- Technician notes are mandatory for `Warning`, `Fail`, `Inconclusive`, and any future destructive test result.

Remaining open timing question:

- Should quick tests have a maximum time cap on high-core-count CPUs?

### 15.4 Threshold Policy

Define company thresholds for warnings and hard stops.

Thresholds needed:

- CPU temperature warning and stop.
- GPU temperature warning and stop.
- GPU hotspot warning and stop where available.
- NVMe/SSD temperature warning and stop.
- Fan or pump failure behavior.
- CPU throttling policy.
- GPU throttling policy.
- SMART/NVMe critical warning handling.
- ECC correctable and uncorrectable error handling.
- Kernel MCE/EDAC error handling.
- Maximum acceptable storage wear/endurance.

These should be configurable, but V1 needs sensible defaults.

### 15.5 Storage Safety Policy

Storage testing is the highest data-risk area.

Decisions:

- Default storage tests are read-only plus SMART/NVMe health.
- Write tests only run inside an approved scratch path.
- Prototype V1 excludes destructive storage execution entirely.
- Later destructive tests require a separate explicit confirmation.
- Later destructive tests are hidden unless admin mode is enabled.
- Customer data partitions are never mounted read-write by default.
- Reports should include drive serial/model/health but avoid listing customer file names.
- Destructive tests must be marked clearly in the report summary and machine-readable JSON.
- The report must record the approving technician, drive serial, and exact destructive operation selected.

### 15.6 Report and Evidence Policy

Decide what evidence is required for a valid support result:

- HTML report.
- JSON report.
- Raw tool logs.
- Sensor timeline.
- Hardware inventory.
- Kernel log excerpt for the test window.
- Technician notes.
- Final recommendation.

Decisions:

- Local report output only for Prototype V1.
- Default folder naming: `/support-results/<machine-id>/<date>/<run-id>/`.
- No company branding required for V1.

Still decide:

- Retention period.
- Who can access report bundles.
- Whether serial numbers, MAC addresses, and drive IDs are allowed in reports.

### 15.7 GUI Workflow Details

Decisions:

- Python + PySide6/Qt GUI for Prototype V1.
- Settings are stored in config files for V1.
- Admin dashboard can be added later after approval.

Still define the exact technician workflow:

- Required job fields.
- Optional fields.
- Whether technician login/ID is required.
- Test selection layout.
- Warning dialogs.
- Stop/abort behavior.
- How visual GPU artifact observations are recorded.
- Whether a report can be finalized without notes.
- What the final pass/fail screen must show.

### 15.8 ISO Build and Release Policy

ISO work is not part of Prototype V1. Before the live USB phase, decide how diagnostic images are produced and controlled:

- Base Ubuntu LTS version is Ubuntu 26.04 LTS.
- Package list and pinned versions.
- USB partition layout.
- Results partition format.
- ISO version naming.
- Release notes.
- Checksums.
- Signing policy.
- Rollback policy.
- How old images are retired.

### 15.9 Validation Plan

Before technicians rely on the suite, validate it against:

- Known-good system.
- Known-bad RAM.
- Known-bad drive.
- Known thermal problem.
- Known unstable XMP/EXPO profile.
- Known weak PSU or power instability case if safely available.
- Low-end integrated GPU system.
- NVIDIA GPU system.
- AMD GPU system.
- Intel GPU system.
- SATA and NVMe storage.

Acceptance should include:

- The suite catches known faults.
- The suite does not falsely fail known-good systems under normal conditions.
- Reports contain enough evidence for support leads.
- Technicians can run the workflow without terminal commands.

Prototype validation decision:

- Validation hardware will be arranged with support after the local prototype exists.
- During early development, simulate missing devices, unavailable tools, and failing command outputs so the GUI/report logic can be tested before all physical hardware is available.

### 15.10 Future PXE Planning

PXE does not need to be built first, but the following should be discussed before network booting starts:

- Dedicated support VLAN.
- DHCP ownership and whether corporate DHCP can be touched.
- TFTP/iPXE first-stage server.
- HTTP server for large boot assets.
- HTTP-served driver/tool repository with versioned known-good packages.
- Report upload endpoint.
- Authentication for uploads.
- Whether MAAS is useful or too heavy.
- How to avoid interfering with production networks.
- Whether PassMark MemTest86 Site Edition is approved for PXE memory testing.

PXE same-subnet decision:

- Company-wide access to the same subnet is an issue if the PXE server is unrestricted.
- PXE discovery relies on broadcast-style DHCP/PXE traffic inside the broadcast domain.
- A misconfigured PXE or DHCP service could answer machines outside the support bench workflow.
- The future PXE build should use a dedicated support VLAN or a tightly restricted ProxyDHCP/iPXE service with MAC allowlists and network-admin approval.

### 15.11 Ownership and Maintenance

Decide who owns:

- Test profile changes.
- Threshold changes.
- ISO releases.
- Tool updates.
- Report template changes.
- Technician training.
- Failure triage documentation.
- License compliance.
- Future paid-tool approval.

## 16. Finished Product Technician Runbook

This section describes how a technician should run the finished suite once it has been built.

### 16.1 Prepare The Test

1. Confirm the PC is connected to stable AC power.
2. Connect monitor, keyboard, mouse, and network cable if network testing or report upload is needed.
3. Insert the approved Support Diagnostics USB.
4. Have the job/ticket/build reference ready.
5. If customer data is present, confirm that default tests are non-destructive.
6. Do not start destructive storage tests unless the drive is approved for wipe/write validation.

### 16.2 Boot The Diagnostic Environment

1. Power on the PC.
2. Open the motherboard boot menu.
3. Select the Support Diagnostics USB in UEFI mode.
4. Choose `Support Diagnostics GUI` from the boot menu.
5. Wait for Ubuntu live environment to load and auto-start the diagnostic GUI.
6. If the GUI does not start, use the rescue shell only for engineering/debug escalation.

### 16.3 Start A New Test Run

1. Select `New Test Run`.
2. Enter the job/ticket/build reference.
3. Enter or confirm technician ID.
4. Confirm whether the system contains customer data.
5. Confirm that storage tests will remain non-destructive unless explicitly changed.
6. Let the suite collect inventory and sensor availability.
7. Review the preflight screen before starting tests.

Preflight should show:

- CPU model and core/thread count.
- RAM capacity, slots, and speed.
- GPU model.
- Storage devices and SMART/NVMe status.
- Motherboard and BIOS/UEFI version.
- Available sensors.
- Any critical warnings.

If preflight shows a critical storage, thermal, or sensor issue, record it before deciding whether to continue.

### 16.4 Run A Quick Full-System Test

Use this for triage or a short post-repair check.

1. Select `Quick Full System`.
2. Confirm selected components.
3. Start the test.
4. Watch the live dashboard for temperature, throttling, hardware errors, and tool failures.
5. If a fail occurs, let the suite stop or enter the suggested isolation workflow.
6. When complete, review pass/warning/fail status.
7. Add technician notes.
8. Export the report bundle.

Expected use:

- Fast health check.
- Obvious RAM/storage/GPU/thermal issue detection.
- Deciding whether to run the standard 3-hour profile.

### 16.5 Run A CPU Per-Core Test

Use this when CPU instability is suspected.

1. Select `Component Tests`.
2. Select `CPU`.
3. Select `Per-Core Test`.
4. Choose quick, standard, or custom duration.
5. Start the test.
6. The suite pins stress workers to each logical CPU or physical core group.
7. Watch for a specific core/thread failing repeatedly.
8. If one core fails, rerun the same test once to confirm.
9. If failure repeats, run all-core CPU stress and record both results.
10. Export the report bundle.

Interpretation:

- Repeated failure on the same logical CPU/core group is strong evidence of CPU, firmware, cooling, motherboard, or power instability.
- It is not absolute proof that the silicon core alone is bad.
- Follow-up isolation may include BIOS defaults, disabling XMP/EXPO, checking cooling, and testing with known-good PSU/motherboard where practical.

### 16.6 Run A Memory Quick Test

Use this for quick RAM triage inside the GUI.

1. Select `Component Tests`.
2. Select `Memory Quick`.
3. Start the Linux memory stress test.
4. The suite runs `stressapptest` and `stress-ng` memory verification workloads.
5. Watch for data mismatch, kernel error, crash, or reboot.
6. If the test fails, mark memory as suspect and move to memory isolation.
7. Export the report bundle.

Memory quick results:

- Pass: no memory issue was found during the quick window.
- Warning: telemetry is incomplete, memory configuration is questionable, or XMP/EXPO may be risky.
- Fail: memory error, data mismatch, crash, reboot, or ECC fault.

### 16.7 Run An In-Depth Memory Test

Use this for suspected RAM faults, intermittent instability, or RMA confidence.

1. Select `Component Tests`.
2. Select `Memory In-Depth`.
3. Choose the target duration:
   - One pass for quick bare-metal validation.
   - 3 hours for standard memory validation.
   - 12 to 24 hours for extended validation.
4. Reboot into Memtest86+ when prompted.
5. Let the selected pass/time complete.
6. If Memtest86+ reports any error, stop and record the failure.
7. Reboot back into the Support Diagnostics GUI.
8. Attach or record the Memtest86+ result in the final report.

If memory fails:

1. Retest with BIOS defaults and XMP/EXPO disabled.
2. Test one DIMM at a time.
3. Test DIMMs in different slots.
4. Check whether the fault follows the DIMM, slot, CPU memory controller, or motherboard.

### 16.8 Run A Storage Health Test

Use this for drive health and safe performance validation.

1. Select `Component Tests`.
2. Select `Storage`.
3. Confirm default non-destructive mode.
4. Run SMART/NVMe health collection.
5. Run supported short self-tests.
6. Run read-only or scratch-path `fio` workload if selected.
7. Review health, temperature, error counters, and performance warnings.
8. Export the report bundle.

Do not run destructive storage tests unless:

- The drive is blank or approved for wipe testing.
- The technician has selected admin/destructive mode.
- The GUI shows a clear final confirmation.

### 16.9 Run A GPU Test

Use this for display, driver, rendering, thermal, or instability issues.

1. Select `Component Tests`.
2. Select `GPU`.
3. Run OpenGL sanity with `glmark2`.
4. Run Vulkan sanity with `vkmark` where supported.
5. Watch the display for visual artifacts.
6. Mark `Artifact observed` if seen.
7. Review temperature, load, driver errors, and crash status.
8. Export the report bundle.

If GPU fails:

- Check PCIe seating and power cables.
- Retest after cooling down.
- Check whether failure occurs only under combined CPU+GPU load.
- Use known-good GPU/PSU isolation where practical.

### 16.10 Run The Standard 3-Hour Full-System Test

Use this as the main support validation profile.

1. Select `Standard Full System - 3 Hours`.
2. Confirm the PC has adequate ventilation.
3. Confirm storage tests are non-destructive.
4. Start the test.
5. Leave the live dashboard visible.
6. The suite runs baseline, CPU, memory, GPU, storage, combined load, and cooldown phases.
7. If a hard fail occurs, follow the suite recommendation:
   - Stop and isolate, or
   - Continue evidence collection if policy allows.
8. Review the final report.
9. Add technician notes and recommendation.
10. Export the report bundle.

Use this result for:

- Post-repair validation.
- New-build QA.
- No-fault-found evidence.
- Escalation documentation.

### 16.11 Run The Extended 12-24 Hour Test

Use this for intermittent issues or burn-in.

1. Select `Extended Full System`.
2. Choose `12 Hours` or `24 Hours`.
3. Confirm the PC is in a safe unattended test area.
4. Confirm airflow is not blocked.
5. Confirm the report destination has enough space.
6. Start the test.
7. Let the suite run memory-heavy, CPU-heavy, GPU-heavy, combined-load, and cooldown cycles.
8. If the system crashes or reboots, boot back into the USB and recover the partial report if available.
9. At completion, review the final report and event timeline.
10. Add technician notes and export the report bundle.

### 16.12 Interpret The Final Result

Use these meanings consistently:

- Pass: selected tests completed and no issue was detected.
- Warning: test completed, but risk or incomplete evidence exists.
- Fail: a test found a hardware/software stability issue or hit a hard stop.
- Skipped: the test was not applicable or the tool/hardware was unavailable.
- Inconclusive: the suite could not gather enough evidence.
- Aborted: technician or watchdog stopped the test.

Support recommendation should be one of:

- Pass.
- Retest required.
- Component isolation required.
- Replace suspected component.
- Escalate.

### 16.13 Export And Attach The Report

1. Select `Finalize Report`.
2. Confirm technician notes are complete.
3. Export the report bundle.
4. Confirm the bundle contains:
   - HTML report.
   - JSON report.
   - Sensor timeline.
   - Event log.
   - Hardware inventory.
   - Raw tool logs.
5. Attach the report bundle to the job/ticket.
6. Label the machine with the final support status.
7. Shut down or reboot as required by the workflow.

Default local report path:

```text
/support-results/<machine-serial-or-mac>/<YYYY-MM-DD>/<run-id>/
```

### 16.14 Future PXE Run Flow

After network boot is approved and built:

1. Connect the PC to the support VLAN.
2. Open the boot menu.
3. Select network/PXE boot.
4. Choose `Support Diagnostics GUI` from the iPXE menu.
5. Run the same GUI workflow as the USB version.
6. Export locally and upload to the report server if configured.

## 17. Build Phases

### Phase 0: Approval Planning

Deliverables:

- This plan.
- Tool shortlist.
- License decision list.
- Build risks.
- Estimated timeline.

### Phase 1: Local Runnable Prototype

Deliverables:

- Local runnable Ubuntu 26.04 application.
- Python + PySide6/Qt GUI shell.
- Config-file based settings.
- Basic hardware inventory view.
- Basic test launcher stubs.
- Local report folder output.
- Simulated test-result mode for hardware that is not available yet.

Acceptance:

- Runs on the current Ubuntu workstation without ISO/live USB work.
- Opens the GUI without terminal-only operation.
- Creates a new run with job/reference fields.
- Saves a report bundle under `/support-results/<machine-id>/<date>/<run-id>/`.
- Can show pass, pass-with-warnings, fail, skipped, inconclusive, and aborted states.

### Phase 2: Runner Core

Deliverables:

- CLI runner.
- Profile config files.
- Tool adapters.
- Sensor logger.
- Basic JSON/HTML report.

Acceptance:

- Runs quick profile from CLI.
- Produces repeatable artifacts.
- Handles pass/warning/fail/skipped/inconclusive.

### Phase 3: Real Day-One Tool Adapters

Deliverables:

- Inventory adapters for `lscpu`, `lspci`, `lsusb`, `dmidecode`, `lshw`.
- Sensor adapter for lm-sensors/hwmon.
- CPU adapter for `stress-ng`.
- Memory adapters for `stressapptest` and `stress-ng`.
- Storage adapters for `smartctl`, `nvme-cli`, and safe `fio` usage.
- GPU sanity adapters for `glmark2` and `vkmark`.
- Network adapters for `iperf3` and `ethtool`.

Acceptance:

- Detects CPU/RAM/GPU/storage/network on the development machine.
- Runs at least one safe real test per available component class.
- Handles unavailable tools and unsupported hardware without crashing.

### Phase 4: GUI MVP

Deliverables:

- Technician GUI.
- Test selection.
- Live telemetry.
- Results summary.
- Export report.

Acceptance:

- Technician can run quick and component tests without terminal use.

### Phase 5: Standard and Extended Profiles

Deliverables:

- 3-hour standard profile.
- 12-hour and 24-hour extended profiles.
- Watchdog thresholds.
- Combined load mode.

Acceptance:

- Standard profile completes within 3 hours on representative hardware.
- Extended profile can run unattended and preserve logs after failure/reboot where possible.

### Phase 6: Live USB Prototype

Deliverables:

- Ubuntu 26.04 live USB with the local app and day-one tool stack.
- Auto-login technician desktop.
- Auto-launch diagnostic GUI.
- Writable local results location.

Acceptance:

- Boots on representative UEFI PCs.
- Detects CPU/RAM/GPU/storage.
- Runs quick profile.
- Saves reports locally.
- Secure Boot limitation is documented.

### Phase 7: ISO Build Pipeline

Deliverables:

- Repeatable ISO build process.
- Versioned diagnostic image.
- Checksums.
- Release notes.

Acceptance:

- New ISO can be built from source/config without manual image hacking.
- ISO boots in UEFI mode.
- Secure Boot behavior documented.

### Phase 8: Internal Pilot

Deliverables:

- Test on known-good and known-bad systems.
- Tune thresholds.
- Validate reports against technician needs.
- Capture failure examples.

Acceptance:

- Technicians can use it without engineering help.
- Reports are accepted by support leads.

### Phase 9: Network Boot

Deliverables:

- iPXE/PXE boot server.
- HTTP-served diagnostic image.
- Network boot menu.
- Report upload endpoint.
- Optional MemTest86 Site Edition PXE integration if licensed.

Acceptance:

- Test PC boots diagnostics over network on support VLAN.
- Reports upload automatically.
- PXE does not interfere with production DHCP.

## 18. Remaining Decisions Before Technician Rollout

These are not blockers for starting the local runnable prototype, but they should be decided before technician rollout or bootable ISO use:

- Exact V1 warning and hard-stop thresholds after reviewing the first-pass temperature reference.
- Quick-test maximum time cap for high-core-count CPUs.
- Whether NVIDIA proprietary drivers can be bundled in the custom ISO or should be installed/loaded only after license review.
- What ticket/job system should the report reference?
- What data privacy policy applies to hardware serials and customer drive metadata?
- Which support-lab machines will be used as known-good and known-bad validation targets?
- Who owns ISO release approval, threshold changes, and diagnostic-profile changes?

## 19. Risks and Mitigations

Risk: Linux driver support may differ from Windows behavior.

- Mitigation: Treat Linux diagnostics as hardware/stability evidence, not a perfect replacement for Windows driver reproduction. Add Windows-specific workflow later if needed.

Risk: Commercial tools may not allow redistribution in a custom ISO.

- Mitigation: Confirm licenses early. Keep open-source fallback profiles.

Risk: Sensor coverage is inconsistent across motherboards.

- Mitigation: Mark missing telemetry as warning/inconclusive where needed. Use vendor tools when available.

Risk: Stress tests can expose marginal hardware by crashing or shutting down the machine.

- Mitigation: Use conservative defaults, hard stop rules, and technician warnings.

Risk: Storage tests can damage data if used incorrectly.

- Mitigation: Default to read-only and SMART tests. Require explicit confirmation for write/destructive tests.

Risk: PXE can disrupt networks if DHCP is misconfigured.

- Mitigation: Use isolated support VLAN first. Do not run unrestricted PXE on the company-wide subnet. Prefer ProxyDHCP/iPXE with MAC allowlists or a dedicated support VLAN. Document DHCP behavior and test in lab only.

Risk: No single test proves full stability.

- Mitigation: Use layered quick, standard, and extended profiles with clear report language.

## 20. Best-Practice Diagnostic Philosophy

- Fail fast on clear hardware errors.
- Stop on unsafe temperatures.
- Prefer evidence over assumptions.
- Preserve raw logs.
- Use multiple stress styles.
- Separate component isolation from full-system strain testing.
- Treat "no fault found" as a test result with scope and duration, not a guarantee.
- Keep tests repeatable through versioned profiles.

## 21. Reference Sources Used During Planning

Ubuntu live boot and ISO customization:

- Ubuntu 26.04 LTS release notes: https://documentation.ubuntu.com/release-notes/26.04/
- Ubuntu 26.04 LTS release page: https://releases.ubuntu.com/26.04/
- Ubuntu LiveCDCustomization: https://help.ubuntu.com/community/LiveCDCustomization
- Ubuntu casper manpage: https://manpages.ubuntu.com/manpages/noble/man7/casper.7.html
- Ubuntu Secure Boot documentation: https://documentation.ubuntu.com/security/docs/security-features/platform-protections/secure-boot/
- Ubuntu UEFI Secure Boot wiki: https://wiki.ubuntu.com/UEFI/SecureBoot

Network boot:

- iPXE documentation: https://ipxe.org/docs
- dnsmasq documentation, including PXE/proxy-DHCP support: https://dnsmasq.org/doc.html
- Microsoft PXE/DHCP guidance: https://techcommunity.microsoft.com/blog/configurationmanagerblog/you-want-to-pxe-boot-dont-use-dhcp-options-/275562
- Ubuntu server netboot documentation: https://ubuntu.com/server/docs/how-to/installation/how-to-netboot-the-server-installer-on-amd64/index.html
- MAAS networking documentation: https://canonical.com/maas/docs/about-maas-networking
- Microsoft Secure Boot and UEFI documentation: https://learn.microsoft.com/en-au/windows-hardware/drivers/bringup/secure-boot

CPU/system stress:

- stress-ng Ubuntu reference: https://wiki.ubuntu.com/Kernel/Reference/stress-ng
- stress-ng Ubuntu manpage: https://manpages.ubuntu.com/manpages/noble/en/man1/stress-ng.1.html
- GIMPS Prime95/mprime download and stress testing notes: https://www.mersenne.org/download/
- y-cruncher version history and Linux support: https://test.numberworld.org/y-cruncher/version_history.html

Memory:

- PassMark MemTest86 execution time: https://www.memtest86.com/tech_execution-time.html
- PassMark MemTest86 technical information: https://www.memtest86.com/technical.htm
- PassMark MemTest86 user guide: https://www.memtest86.com/downloads/MemTest86_User_Guide_UEFI.pdf
- Memtest86+ readme: https://memtest.org/readme
- stressapptest official repository: https://github.com/stressapptest/stressapptest

Storage:

- fio documentation: https://fio.readthedocs.io/en/master/fio_doc.html
- smartmontools official repository: https://github.com/smartmontools/smartmontools
- nvme-cli official repository: https://github.com/linux-nvme/nvme-cli
- Intel NVMe SMART attribute explanation: https://www.intel.com/content/www/us/en/support/articles/000056596/memory-and-storage/client-ssds.html
- Samsung 990 PRO operating temperature reference: https://semiconductor.samsung.com/us/consumer-storage/internal-ssd/990-pro/
- Samsung 870 EVO operating temperature reference: https://semiconductor.samsung.com/consumer-storage/internal-ssd/870evo/
- Western Digital WD Blue HDD operating temperature reference: https://documents.westerndigital.com/content/dam/doc-library/en_us/assets/public/western-digital/product/internal-drives/wd-blue-hdd/data-sheet-wd-blue-desktop-idk.pdf
- Seagate BarraCuda HDD operating temperature reference: https://www.seagate.com/content/dam/seagate/migrated-assets/www-content/product-content/barracuda-fam/barracuda-new/en-us/docs/100804656f.pdf

Sensors:

- lm-sensors official repository: https://github.com/lm-sensors/lm-sensors

GPU:

- OCCT Linux official release: https://www.ocbase.com/news/occt-linux-official-release
- OCCT Linux/Steam announcement: https://www.ocbase.com/news/occt-linux-release
- NVIDIA GPU maximum operating temperature guidance: https://nvidia.custhelp.com/app/answers/detail/a_id/2752/~/nvidia-gpu-maximum-operating-temperature-and-overheating
- NVIDIA GeForce RTX 4090 product page: https://www.nvidia.com/en-us/geforce/graphics-cards/40-series/rtx-4090/
- AMD Radeon 110°C junction temperature discussion and support context: https://community.amd.com/t5/graphics/is-my-gpu-in-fine-temperature/td-p/525847
- Intel Arc overheating support page: https://www.intel.com/content/www/us/en/support/articles/000094044/graphics.html
- NVIDIA DCGM Diagnostics: https://docs.nvidia.com/datacenter/dcgm/latest/user-guide/dcgm-diagnostics.html
- AMD SMI documentation: https://rocmdocs.amd.com/projects/amdsmi/en/latest/index.html
- glmark2 official repository: https://github.com/glmark2/glmark2
- vkmark official repository: https://github.com/vkmark/vkmark

CPU and memory temperature references:

- Intel processor temperature guidance: https://www.intel.com/content/www/us/en/support/articles/000005597/processors.html
- Intel maximum operating temperature lookup guidance: https://www.intel.com/content/www/us/en/support/articles/000094759/processors.html
- AMD Ryzen 9 7950X product temperature reference: https://www.amd.com/en/products/processors/desktops/ryzen/7000-series/amd-ryzen-9-7950x.html
- AMD processor specifications database: https://www.amd.com/en/products/specifications/processors.html
- Corsair DDR5 temperature FAQ: https://help.corsair.com/hc/en-us/articles/34383413781777-RAM-FAQ
- Kingston DDR5 operating temperature example: https://www.kingston.com/en/memory/gaming/fury-renegade-ddr5
- Kingston DDR4 operating temperature example: https://www.kingston.com/memory/gaming/kingston-fury-beast-ddr4-memory
