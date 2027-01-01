<!-- =============================================================================
HYDRA-UMC-OS - Platform layer for a CM5 node on Raspberry Pi OS
Copyright (C) JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
GPL-3.0-or-later - see LICENSE
============================================================================= -->

<p align="center">
  <img src="images/HYDRA_UMC_BANNER.svg" alt="HYDRA-UMC-OS banner" width="100%">
</p>

# 🖥️ HYDRA-UMC-OS

<p align="center">🇺🇸 <b>English</b> | <a href="README_spa.md">🇪🇸 Español</a> | <a href="README_fra.md">🇫🇷 Français</a> | <a href="README_ita.md">🇮🇹 Italiano</a> | <a href="README_deu.md">🇩🇪 Deutsch</a> | <a href="README_zho.md">🇨🇳 简体中文</a> | <a href="README_jpn.md">🇯🇵 日本語</a> | <a href="README_por.md">🇵🇹 Português</a></p>

### The reproducible platform layer of a HYDRA-UMC node on Raspberry Pi OS

<p align="center">
  <img src="https://img.shields.io/badge/License-GPL%203.0--or--later-blue.svg" alt="GPL 3.0 or later">
  <img src="https://img.shields.io/badge/Platform-Raspberry%20Pi%20OS%20%7C%20CM5-red.svg" alt="Platform">
  <img src="https://img.shields.io/badge/Services-systemd%20%7C%20udev-orange.svg" alt="Services">
  <img src="https://img.shields.io/badge/Stack-Debian%20%7C%20Python%20%7C%20Shell-blueviolet.svg" alt="Stack">
  <img src="https://img.shields.io/badge/Tests-270%20passing-2ea44f.svg" alt="Tests">
  <img src="https://img.shields.io/badge/Version-0.7.3-0f6cbd.svg" alt="Version">
  <img src="https://img.shields.io/badge/Maturity-functional-0F6CBD.svg" alt="Maturity">
</p>

---

> **Safety and security status:** this ecosystem is not a certified safety system. There is no hardware E-STOP path, no firmware-enforced limits or interlocks; motion commands have moved real machines only on a 3D printer and a pick and place machine (not on a CNC or a laser), and no stop here is a safety function; firmware images are checked with CRC-32 and an Ed25519 signature, and a release build refuses the published development keys (the URTC bootloaders behind the relay no longer take a shared key: the main board verifies an Ed25519 record against a table of public keys, and an expansion board installs an image only when the main board has confirmed that exact image to it); TLS and mutual TLS are optional and off by default; no custom board has been populated or tested yet. Read the [security baseline](https://github.com/JuanenRac/HYDRA-UMC-DOCS/blob/main/docs/SECURITY_BASELINE.md) and the [threat model](https://github.com/JuanenRac/HYDRA-UMC-DOCS/blob/main/docs/THREAT_MODEL.md) before relying on any statement here for the safety of a person.

> **Bench record:** the maintainer has tried this project on his bench with real hardware; the details of the setup are not published. It is not a validation of the custom board of this design, which has not been populated yet, and not a certification.

---

## 📋 At a glance

| | |
|---|---|
| Version | `0.7.3` |
| Maturity | Functional |
| Tests | 270 (`python -m unittest discover -s agent/tests`) |
| Stack | Raspberry Pi OS ARM64 / Debian/apt / systemd / udev / NetworkManager |
| Target | The Raspberry Pi CM5 of a HYDRA-UMC cell |
| On real hardware | Run on a bench setup: the honesty check of this README says which parts ran on real hardware |

**Jump to:** [Overview](#-overview) · [Architecture](#-architecture) · [Quick start](#-quick-start) · [Testing](#-testing) · [Repository Structure](#-repository-structure) · [Related Projects](#-related-projects)

## 🚦 Project status

Each line is one part of this repository and the light says how far it is today. It is written from what the repository can show (tests, builds, runs), not from what is planned.

🟢 Done and verified · 🟡 Works, with known limits · 🟠 Partly done or not verified yet · 🔴 Not done or not working

| Area | State | What it means here |
|---|---|---|
| Software | 🟡 | Works for its main purpose; the honesty check of this README lists what is still missing |
| Tests | 🟢 | 270 automated tests, run on every change |
| Real hardware | 🟡 | Run on a bench setup: the honesty check of this README says which parts ran on real hardware |
| Integration | 🟡 | Its messages and routes are checked against the shared contracts of the SDK; it has not run together with the real equipment |
| Security | 🟠 | Some protections exist (a token, limits on what it accepts) but they are not all covered by tests; nobody outside the project has reviewed them |
| Deployment | 🟠 | The published .deb package is used for real by the maintainer; an image built with HYDRA-UMC-OS-REBUILDER has not been used |
| Operation | 🟠 | It writes logs; it has no metrics or health endpoint yet |
| Documentation | 🟢 | README in eight languages, checked against the manifest on every change |

## 🎯 Overview

HYDRA-UMC-OS is the installable platform layer for a HYDRA-UMC CM5 node.
It is built on Raspberry Pi OS ARM64; it does not replace Linux, the
Raspberry Pi kernel, systemd, NetworkManager, libcamera, or vendor SDKs.

Its responsibility is to provide a reproducible HYDRA-UMC device profile:
configuration, service lifecycle, local identity, diagnostics, visual
branding, and coordinated updates for HYDRA-UMC components.

**Honesty check - what actually runs today:** the read-only device agent (`agent/src/hydra_umc_os/agent.py`: `DeviceDescriptor`/`HealthReport`, temperature/storage/network checks, config-profile loading) is real and tested (270 unit tests, `agent/tests/test_agent.py`, `python -m unittest discover`). `provisioning/preflight_cm5.py` is verified idempotent and side-effect-free by a real test that runs it twice and diffs the output (`tools/verify_preflight_idempotent.py`) plus 5 real negative-path checks (`tools/verify_preflight_negative.py`); `provisioning/rollback.py`'s backup/restore mechanism is verified by 10 real checks including a genuinely partial-failure scenario (`tools/verify_rollback.py`); `provisioning/wifi_provision.py`'s AP-mode fallback state machine is verified by 46 real checks against a fake NetworkManager, including one real end-to-end HTTP round-trip over an actual loopback socket (`tools/verify_wifi_provision.py`) - none of the three needs root or a physical CM5 to verify. What none of this has been run against: real CM5 hardware. `image-builder/` is documentation only (a reproducibility-notes README, no image-assembly code yet); `packages/debian/` holds the maintainer scripts and the copyright file of the `hydra-umc-platform-base` package, which `tools/build_deb.py` builds into a real `.deb` (plain Python, no dpkg needed, the same bytes every time) and `tools/verify_deb_package.py` reads back; it has not been installed on a real CM5. See `CHANGELOG.md` for exactly what has shipped so far, and `docs/CM5_SOFTWARE_READINESS.md` for the precise line between what is verified here and what still needs physical hardware.

**One local screen at a time:** the setting `HYDRA_LOCAL_SCREEN` (`hdmi` by default, `dsi` or `none`; saved with `provisioning/install_kiosk.sh --screen <value>` in `/etc/hydra-umc/local-screen.conf`) decides who owns `tty1`: the HDMI kiosk of this repository, the app of HYDRA-UMC-DSI or nobody, so the two kiosks never claim the console together. See `docs/CM5_PROVISIONING.md`. Tested against stubs; it has not run on a real CM5.

## 🧩 Role in HYDRA-UMC

**HYDRA-UMC-OS** is the platform layer of a CM5 node: configuration, service lifecycle, local identity, diagnostics, branding and coordinated updates on top of Raspberry Pi OS, with a read-only device agent. It replaces neither Linux, nor systemd, nor the vendor SDKs; the image is built by `HYDRA-UMC-OS-REBUILDER`. This image is the one of the CM5 pilot bench; the target platform of HYDRA-UMC is an NVIDIA Jetson Orin NX 16 GB (JetPack or Debian), whose image is not defined yet and has not been built or tested.

## 🏛️ Architecture

<p align="center">
  <img src="images/architecture.svg" alt="HYDRA-UMC-OS architecture" width="100%">
</p>

## 🖼️ Screenshots

Captured on a test bench with made-up sample data and no real installation behind them.

<p align="center">
  <img src="images/screenshots/splash.png" alt="Kiosk start screen" width="100%">
</p>

<p align="center"><em>`splash.html`, the page the kiosk shows while the server starts, drawn in a browser with its animated picture beside it, as the installer leaves it.</em></p>

## 🚀 Quick start

The agent tests need Python 3.11 or newer and nothing else; the image itself is built by `HYDRA-UMC-OS-REBUILDER`.

```bash
PYTHONPATH=agent/src python3 -m unittest discover -s agent/tests
./build-test.sh  # non-mutating build check (build-test.bat on Windows)
```

## 🧪 Testing

270 automated tests run with `python -m unittest discover -s agent/tests`. They need no hardware and nothing outside this machine.

The CI runs `HYDRA_UMC_CI=1 python tools/ci_validate.py`, which checks the manifest, the documents, the eight READMEs and the pictures.

## 🏗️ Build & Release

Use the non-versioning build check before a release build:

| Action | Windows | Linux / macOS |
|---|---|---|
| Build check (no version or CHANGELOG change) | `build-test.bat` | `./build-test.sh` |
| Run / development (when provided) | `run*.bat` or `dev*.bat` | `./run*.sh` or `./dev*.sh` |

## 📂 Repository Structure

<p align="center">
  <img src="images/repository-structure.svg" alt="Repository structure of HYDRA-UMC-OS" width="100%">
</p>

<details>
<summary>Text version of the tree</summary>

```text
HYDRA-UMC-OS/
├── docs/                      Architecture, installation, service and update specifications.
├── image-builder/             Official Raspberry Pi OS image-assembly boundary and reproducibility notes.
├── packages/                  Maintainer scripts and copyright of the `hydra-umc-platform-base` Debian package (built by `tools/build_deb.py`).
├── agent/                     Read-only Python device descriptor and health agent with unit tests.
├── systemd/                   Hardened `hydra-umc-agent.service` and `hydra-umc-wifi-provision.service` lifecycle units.
├── config/                    Default schemas and non-secret configuration.
├── provisioning/              Installers of the CM5 (one per service, generated from the table of installers, with a build hook for what has to be compiled or fetched), first boot, diagnostics, recovery, backup and restore of the settings, firewall, TLS for MQTT, kiosk and splash screen, polkit rules and the checks of an installation.
├── tools/                     Package and release tooling (`build_deb.py`, `package_component.py`), the `verify_*.py` checks of the provisioning scripts and the shared CI checks.
├── .github/                   CI workflow and issue templates
├── images/                    README banner and screenshots
├── CHANGELOG.md               what changed in each version
├── build-test.sh              non-mutating build check
├── build.sh                   builds and checks; never changes the version
├── bump_manifest_version.py   syncs the manifest version
├── bump_version.py            explicit version bump
├── hydra-umc.project.json     manifest: version, maturity, family
├── run.sh                     starts the program
└── test.sh                    runs the tests
```

</details>

## 🗺️ Roadmap & Known limits

**Known limits today**

**Known limits today**

### Status

The base agent, its validated non-secret configuration, a hardened systemd
unit, and host-side tests are implemented. The agent is deliberately
read-only: production image assembly and CM5 hardware validation remain
separate release gates.

The installation preflight (`provisioning/preflight_cm5.py`) is proven
idempotent and side-effect-free by a real test - two consecutive runs
produce byte-identical output and touch zero files under this
repository - and a real, host-independent backup/rollback mechanism
(`provisioning/rollback.py`) protects the one system file
`install_local_agent.sh` unconditionally overwrites on every run. Both
are verified without root or a CM5 - see `tools/verify_preflight_idempotent.py`
and `tools/verify_rollback.py`.

**WiFi first-contact provisioning is real too** (`provisioning/wifi_provision.py`
/ `hydra-umc-wifi-provision.service`): a real NetworkManager AP-mode
fallback for a headless CM5 with no known network yet - brings up a real
hotspot (`nmcli device wifi hotspot`) an operator's phone/laptop can join
to submit the real target SSID/password through a small local HTTP form,
tears the AP down and joins the real network on success, restores it on
failure so the device is never stranded. The state machine is fully
unit-tested against a fake NetworkManager, including a real end-to-end
HTTP round-trip over a real loopback socket - see
`tools/verify_wifi_provision.py`. Installed by `install_cm5_base.sh` but
deliberately not auto-enabled, since it should only run on a device that really needs it: its access point password and a one-time setup code are generated for each device on its first start and read once from the journal - see `provisioning/CM5_DEPLOYMENT_SEQUENCE.md` section 3.

**Installers are generated from the manifests.** The `install_*.sh` of the programs are written by `provisioning/generate_installers.py` from the table `provisioning/install_plan.json` (itself read from the manifests and the service registry), so that the shared steps (guards, service user, program folder, unit files, project manifest, the deployment contract) cannot drift from one program to another. What a program needs beyond that (compiling, fetching a toolchain, creating its settings file) lives in `provisioning/build_hooks/<name>.sh`, which the generated script sources; `tools/verify_installer_generation.py` fails when a program that needs a hook has none or when an installer differs from what the generator writes. To change an installer, change the table or its hook and run `python provisioning/generate_installers.py --replace`; a program with too little in the table keeps its own script.

**Secrets are generated per device, never taken from a template.** `install_server.sh` and `install_voice_ui.sh` create their env files from the example when they are missing and replace every example value (`JWT_SECRET`, the bootstrap administrator password, the voice relay token) with a random one of this device (`provisioning/generate_secrets.py`; what the operator already chose is left alone, and the administrator password goes to a file only root can read, `/etc/hydra-umc/credentials/server-admin.txt`, whose path is printed instead of the value unless the setting `print_once` is on, which is off by default), and then refuse to go on if an example value or a short secret is left; `preflight_cm5.py` refuses a `/etc/hydra-umc/*.env` that still carries one. `install_industrial_gateway.sh` writes the secrets of the stack to `/etc/hydra-umc/gateway.env` (root only, outside the user's checkout, read by compose with `--env-file`; a `.env` left in the checkout by an earlier version is moved there) (`provisioning/gateway_env.py`: the gateway secret, and one MQTT credential and ACL rule per machine bridge; the bridge passwords go to `/etc/hydra-umc/credentials/gateway-bridges.txt`, root only, and no password is printed unless the setting `print_once` is on, which is off by default). The Wi-Fi setup network no longer has a password in the source code: each device generates its own password and a one-time setup code on its first start (kept in a file only root can read, whose path the journal shows; read it with `sudo cat` to write it on the label), the form asks for the code (locked for a minute after five wrong ones), the setup network stays open only 30 minutes after each start, and the form refuses oversized requests. Verified by `tools/verify_generate_secrets.py`, `tools/verify_gateway_env.py` and `tools/verify_wifi_provision.py`. The host name and the name of the setup network also end with six characters taken from the device (the Raspberry Pi serial number, else the MAC address), so two devices flashed from the same image no longer share a name (`provisioning/device_identity.py`, checked by `tools/verify_device_identity.py`); `HYDRA_UMC_DEVICE_SUFFIX=off` keeps the fixed names and a name you choose yourself is never changed.

**Signing keys, handed out by the installer.** The key with which the Voice UI signs the result of a confirmation (`HYDRA_UMC_VOICE_UI_RESULT_KEY`) is generated once for the device by `install_server.sh` or `install_voice_ui.sh`, whichever runs first, and written to both `/etc/hydra-umc/server.env` and `/etc/hydra-umc/voice-ui.env` (a file from an older template gets the line added), together with `HYDRA_UMC_VOICE_CONFIRM_REQUIRE_SIGNATURE=1` for the server and `HYDRA_UMC_VOICE_UI_REQUIRE_SUBJECT=1` for the Voice UI (`generate_secrets.py --ensure`; a line the operator already has, with any value, is never changed). `install_local_technician.sh` makes the key that signs the result of each tool in `/etc/hydra-umc-local-technician/result.key` (`provisioning/make_result_key.py`: 64 random hexadecimal characters, mode 0600 from the first byte, root only, never printed, never replaced once it exists, never followed through a symbolic link) and points the settings file at it; `--no-signing` (or `HYDRA_UMC_LOCAL_TECHNICIAN_SIGNING=off`) leaves the line out. No key is ever in the image or the repository, and two devices never share one. Verified by `tools/verify_result_keys.py`.

**Audit journals, on by default.** `install_local_technician.sh` switches on the technician's append-only, hash-chained audit journal and `install_node_healing.sh` the watchdog's journal (both rotated at 5 MiB, 5 files kept): what the technician was asked to do and what the watchdog decided about a node is the evidence that matters after a failure, so the installers write the setting active in a documented settings file (`/etc/hydra-umc-local-technician/local-technician.env`, `/etc/hydra-umc-node-healing/journal.env`). `--no-audit` / `--no-journal` (or `HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT=off`, `HYDRA_UMC_NODE_HEALING_JOURNAL=off`) leaves a journal off and comments an active line out, never deleting what was recorded; an existing settings file is otherwise never overwritten. `tools/verify_optional_journals.py` checks the options and the names statically; nothing has been installed from them on a real CM5 yet.

**A pinned Go for the Go services.** The job dispatcher, the node watchdog and the telemetry collector are built on the device, and their `go.mod` asks for a newer Go than the `golang-go` of the Debian archive, which could not build them. Their installers now source `provisioning/go_toolchain.sh`: one upstream release from go.dev, checked against its pinned SHA-256 before it is unpacked into `/usr/local/go-<version>` (the system Go is left alone). `tools/verify_go_toolchain.py` runs the helper with a stand-in download (a good archive, a corrupted one, an already installed one) and compares the pin with the `go.mod` of the sibling projects; nothing has been installed from it on a real CM5 yet.

**The Rust compiler is checked before a build.** The Rust programs are built on the device with the `cargo` of the Debian archive. Their hooks source `provisioning/rust_toolchain.sh`, which compares `rust-version` of the program with `rustc --version` and, when the compiler is too old, stops before building and says both versions. `tools/verify_rust_toolchain.py` checks it with a stand-in compiler; it has not run on a real CM5 yet.

**One service registry.** The port, the health route and the systemd unit of every service come from `provisioning/ports.yaml` (a copy of the SDK's `contracts/ports.yaml`, generated from the project manifests). Each installer of a service ends by saying where to look once it runs, and `verify_cm5_runtime.sh --with-services` probes the health route of every running service (read-only; what is not running is skipped). `tools/verify_service_registry.py` checks the helper, the installers and the runtime check against stubs; nothing has been installed from it on a real CM5 yet.

### First milestone

Complete, per the Status section above (real code, real tests, not yet
verified against physical CM5 hardware):

1. ✅ Build a Raspberry Pi OS ARM64 profile for CM5 (`install_cm5_base.sh`
   and the rest of `provisioning/`).
2. ✅ Install `hydra-umc-platform-base` and `hydra-umc-agent`.
3. ✅ Detect CM5 interfaces and report a `DeviceDescriptor` and `HealthReport`.
4. ✅ Start only enabled services through systemd.
5. ✅ Display READY, DEGRADED, or FAULT locally.

## 🌍 Languages

This README and the documents of the repository exist in eight languages: English, Spanish, German, French, Italian, Japanese, Chinese and Portuguese (Portugal). They are written together and checked in the CI so that the eight files have the same sections and the same links. This repository has no screen or message catalogue of its own, so there are no interface strings to translate.

## 🔗 Related Projects

This project is part of the HYDRA-UMC robotics ecosystem by the same author (JuanenRac / Electro Hobby 3D). Worth knowing about, since a request might actually be about one of these rather than this repository.

**Child Projects**
- **[HYDRA-UMC-SDK](https://github.com/JuanenRac/HYDRA-UMC-SDK)** — the shared JSON-Schema contract and software job-gate boundary every bridge validates its commands against (not a certified safety function); versioned contracts, thin clients, and conformance fixtures used by this OS's own device agent.
- **[HYDRA-UMC-OS-REBUILDER](https://github.com/JuanenRac/HYDRA-UMC-OS-REBUILDER)** — Windows/Linux desktop tool that builds a ready-to-flash image of this OS for the CM5, pre-loaded with the ecosystem's most current versions and Raspberry-Pi-Imager-style first-boot configuration.

**Directly Related**
- **[HYDRA-UMC](https://github.com/JuanenRac/HYDRA-UMC)** — the robot-arm motherboard design: NVIDIA Jetson Orin NX host + dual-core STM32H757 (the CM5 stays as the pilot bench), meant to orchestrate up to 8 tool arms over CAN-OTA/SPI-OTA (firmware at an early stage; no populated board yet); the CM5/MCU hardware and firmware platform this OS layer configures and supervises.
- **[HYDRA-UMC-SERVER](https://github.com/JuanenRac/HYDRA-UMC-SERVER)** — the real headless backend (REST/WebSocket) every control client actually talks to; the authenticated service boundary for this node's managed integrations.
- **[URTC](https://github.com/JuanenRac/URTC)** — firmware for the physical Universal Robot Tool Controller PCB, 25+ tool profiles over CAN bus; an independent tool-controller platform integrated through explicit, versioned adapters.
- **[HYDRA-UMC-UPDATER](https://github.com/JuanenRac/HYDRA-UMC-UPDATER)** — administrative desktop tool that discovers, clones and updates every repo in this ecosystem; its artifact registry, compatibility metadata, and coordinated update workflow.
- **[HYDRA-UMC-CONNECTOR-HUB](https://github.com/JuanenRac/HYDRA-UMC-CONNECTOR-HUB)** — declarative adapter-manifest registry and validator for external-machine connectors; extends the SDK's own contract idea to external machines without replacing the industrial-gateway projects.
- **[HYDRA-UMC-OPS-AGENT](https://github.com/JuanenRac/HYDRA-UMC-OPS-AGENT)** — maintenance-incident coordinator: a low-privilege edge role collects a sanitized inventory/health snapshot, a control-plane role renders it read-only and asks an AI provider to suggest a diagnosis - never applies a patch or deploys anything.
- **[HYDRA-UMC-DEV-SERVER](https://github.com/JuanenRac/HYDRA-UMC-DEV-SERVER)** — reproducible development host (Raspberry Pi 5 / CM5) that stores the ecosystem's source and runs bounded build/test tasks under a durable queue; a dedicated dev role, explicitly not an operational CM5.

**Also Part of the Ecosystem**

*Core Backend & Clients*
- **[HYDRA-UMC-STUDIO](https://github.com/JuanenRac/HYDRA-UMC-STUDIO)** — web control dashboard with real-time multi-robot 3D visualization.
- **[HYDRA-UMC-SUITE](https://github.com/JuanenRac/HYDRA-UMC-SUITE)** — desktop (PySide6) swarm command center for multiple servers at once, packaged as a standalone executable.
- **[HYDRA-UMC-ANDROID-CONTROL](https://github.com/JuanenRac/HYDRA-UMC-ANDROID-CONTROL)** — native Android control app with biometric login and a paired Wear OS companion.
- **[HYDRA-UMC-IOS-CONTROL](https://github.com/JuanenRac/HYDRA-UMC-IOS-CONTROL)** — iOS/iPadOS control app (SwiftUI) with real-time WebSocket sync.
- **[HYDRA-UMC-DSI](https://github.com/JuanenRac/HYDRA-UMC-DSI)** — native touch UI for the onboard 7" DSI touchscreen, embedded on the CM5 itself.
- **[HYDRA-UMC-EDITOR-URDF](https://github.com/JuanenRac/HYDRA-UMC-EDITOR-URDF)** — desktop graphical URDF creator/editor that pushes finished models into STUDIO's own catalog.
- **[HYDRA-UMC-EDITOR-STL](https://github.com/JuanenRac/HYDRA-UMC-EDITOR-STL)** — desktop STL model editor, transforming/replacing/removing/adding real parts in the same model catalog HYDRA-UMC-EDITOR-URDF also edits.
- **[HYDRA-UMC-BRIDGE-AMR](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-AMR)** — coordination boundary for AGV/AMR fleets via a VDA 5050 MQTT publisher (tested against an emulated fleet only).
- **[HYDRA-UMC-BRIDGE-CNC](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-CNC)** — high-level CNC-cell coordinator with GRBL status/control-byte access (tested against an emulator only).
- **[HYDRA-UMC-BRIDGE-DROIDS](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-DROIDS)** — coordination boundary for legged/humanoid droids, with a Boston Dynamics Spot command sender (tested against an emulator only).
- **[HYDRA-UMC-BRIDGE-LASER](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-LASER)** — laser-cell coordinator reading 3 key/enclosure/interlock GPIO signals (tested against a fake chip only; it cannot arm or fire a laser).
- **[HYDRA-UMC-BRIDGE-OPENPNP](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-OPENPNP)** — safe high-level board-flow coordinator for OpenPnP pick-and-place.
- **[HYDRA-UMC-BRIDGE-PRINTER3D](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-PRINTER3D)** — safe coordination boundary for Moonraker/Klipper 3D printers, with real gated job commands.
- **[HYDRA-UMC-BRIDGE-ROS2](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-ROS2)** — coordinator with a lazily imported rclpy ROS 2 transport (not yet run against a ROS 2 installation).
- **[HYDRA-UMC-BRIDGE-UAV](https://github.com/JuanenRac/HYDRA-UMC-BRIDGE-UAV)** — coordination boundary for camera-equipped UAVs, with a MAVLink command sender (tested against an emulator only).

*URTC Tool Platform*
- **[URTC-FLASHER](https://github.com/JuanenRac/URTC-FLASHER)** — desktop GUI flashing tool for URTC boards, CAN-OTA plus full-chip SWD/JTAG.
- **[URTC-TESTER](https://github.com/JuanenRac/URTC-TESTER)** — desktop live CAN-bus diagnostic tool for URTC boards, one panel per tool profile.
- **[URTC-WEB-STUDIO](https://github.com/JuanenRac/URTC-WEB-STUDIO)** — browser-based alternative to URTC-TESTER via the Web Serial API, no local install needed.
- **[URTC-GATEWAY](https://github.com/JuanenRac/URTC-GATEWAY)** — gateway in front of the URTC CAN bus: an allowed list of identifiers, a rate limit and a session key; software tested on a computer, not yet on a real bus.

*Vision AI Node (Hailo-8)*
- **[HYDRA-UMC-VISION-NODE](https://github.com/JuanenRac/HYDRA-UMC-VISION-NODE)** — integration hub for the Hailo-8 vision pipeline, with a real per-stage hardware-readiness check.
- **[HYDRA-UMC-DETECTION-HEF](https://github.com/JuanenRac/HYDRA-UMC-DETECTION-HEF)** — real compiled-model registry with Hailo-architecture/checksum safe-load verification.
- **[HYDRA-UMC-VISION-STREAMER](https://github.com/JuanenRac/HYDRA-UMC-VISION-STREAMER)** — real GStreamer pipeline + MediaMTX config generator with a real HailoRT integration boundary.
- **[HYDRA-UMC-VISUAL-SERVOING-API](https://github.com/JuanenRac/HYDRA-UMC-VISUAL-SERVOING-API)** — Position-Based Visual Servoing correction law with authorisation gated on the zone state; no camera pose estimation yet.
- **[HYDRA-UMC-SAFETY-ZONES](https://github.com/JuanenRac/HYDRA-UMC-SAFETY-ZONES)** — v0 zone-breach, calibration-freshness and E-STOP-request logic that takes object positions from a file; no detector feeds it and no physical E-STOP is wired to it yet.

*Cognitive AI Node (Hailo-10)*
- **[HYDRA-UMC-COGNITIVE-NODE](https://github.com/JuanenRac/HYDRA-UMC-COGNITIVE-NODE)** — integration hub for the Hailo-10 cognitive pipeline (LLM/VLA/voice orchestration).
- **[HYDRA-UMC-VLA-ENGINE](https://github.com/JuanenRac/HYDRA-UMC-VLA-ENGINE)** — real action-token encoding/decoding and trajectory generation for a Vision-Language-Action model.
- **[HYDRA-UMC-VOICE-UI](https://github.com/JuanenRac/HYDRA-UMC-VOICE-UI)** — real voice front-end (VAD + intent parser) with a bounded, confirmation-gated Watch relay.
- **[HYDRA-UMC-SEMANTIC-PLANNER](https://github.com/JuanenRac/HYDRA-UMC-SEMANTIC-PLANNER)** — real rule-based task decomposition and semantic error recovery over MCU error codes.
- **[HYDRA-UMC-DOCS-QA](https://github.com/JuanenRac/HYDRA-UMC-DOCS-QA)** — real stdlib-only TF-IDF document search over this ecosystem's own Markdown docs.
- **[HYDRA-UMC-LOCAL-TECHNICIAN](https://github.com/JuanenRac/HYDRA-UMC-LOCAL-TECHNICIAN)** — local, policy-gated AI maintenance technician for the ecosystem itself - observes, diagnoses and proposes fixes; the two highest risk levels are deliberately not implemented yet.

*Orchestration & Swarm*
- **[HYDRA-UMC-ORCHESTRATOR](https://github.com/JuanenRac/HYDRA-UMC-ORCHESTRATOR)** — integration hub with a real gRPC/Protobuf health-report contract and mission state machine.
- **[HYDRA-UMC-JOB-DISPATCHER](https://github.com/JuanenRac/HYDRA-UMC-JOB-DISPATCHER)** — real priority-based job queue with deduplication, over a real HTTP API.
- **[HYDRA-UMC-NODE-HEALING](https://github.com/JuanenRac/HYDRA-UMC-NODE-HEALING)** — real gRPC-based fleet health watchdog with retry/backoff and identity-mismatch detection.
- **[HYDRA-UMC-PATH-PLANNER-3D](https://github.com/JuanenRac/HYDRA-UMC-PATH-PLANNER-3D)** — real RRT-based 3D path planner with real obstacle/workspace collision validation.
- **[HYDRA-UMC-SWARM-SYNC](https://github.com/JuanenRac/HYDRA-UMC-SWARM-SYNC)** — real CRDT LWW-Element-Map state sync, property-tested for multi-cell convergence.

*Digital Twin & Simulation*
- **[HYDRA-UMC-TWIN](https://github.com/JuanenRac/HYDRA-UMC-TWIN)** — integration hub for the digital-twin engine, with a real version-compatibility sync contract.
- **[HYDRA-UMC-HIL-BRIDGE](https://github.com/JuanenRac/HYDRA-UMC-HIL-BRIDGE)** — hardware-in-the-loop router with a software collision interlock between simulation and real hardware (tested without real hardware).
- **[HYDRA-UMC-PHYSICS-REPLICA](https://github.com/JuanenRac/HYDRA-UMC-PHYSICS-REPLICA)** — real forward kinematics and joint-limit validation over a real URDF subset.
- **[HYDRA-UMC-SYNTHETIC-DATA-GEN](https://github.com/JuanenRac/HYDRA-UMC-SYNTHETIC-DATA-GEN)** — real procedural 2D scene generator with YOLO/COCO annotation export.

*Data & Analytics*
- **[HYDRA-UMC-DATALAKE](https://github.com/JuanenRac/HYDRA-UMC-DATALAKE)** — real sqlite3-backed time-series store with a real ingest/query HTTP API.
- **[HYDRA-UMC-ANOMALY-DETECTOR](https://github.com/JuanenRac/HYDRA-UMC-ANOMALY-DETECTOR)** — real FFT + statistical baseline anomaly detector with drift monitoring.
- **[HYDRA-UMC-PRODUCTION-REPORTS](https://github.com/JuanenRac/HYDRA-UMC-PRODUCTION-REPORTS)** — real OEE/availability calculation over DATALAKE history, with reproducible CSV export.
- **[HYDRA-UMC-TELEMETRY-COLLECTOR](https://github.com/JuanenRac/HYDRA-UMC-TELEMETRY-COLLECTOR)** — real CAN/WebSocket ingestion pipeline into DATALAKE, with sequence deduplication.

*Industrial Gateway*
- **[HYDRA-UMC-GATEWAY-INDUSTRIAL](https://github.com/JuanenRac/HYDRA-UMC-GATEWAY-INDUSTRIAL)** — integration hub relaying to industrial protocols, with a real command allowlist/backpressure layer.
- **[HYDRA-UMC-OPCUA-SERVER](https://github.com/JuanenRac/HYDRA-UMC-OPCUA-SERVER)** — real OPC-UA address space, verified with a real binary-protocol client session.
- **[HYDRA-UMC-MQTT-BROKER](https://github.com/JuanenRac/HYDRA-UMC-MQTT-BROKER)** — real MQTT broker with optional per-client authentication and topic ACLs.
- **[HYDRA-UMC-MTCONNECT-ADAPTER](https://github.com/JuanenRac/HYDRA-UMC-MTCONNECT-ADAPTER)** — real MTConnect `/probe` and `/current` XML endpoints with degraded-mode output.

*Complementary Tools & Ecosystem Operations*
- **[HYDRA-UMC-DASHBOARD-AI](https://github.com/JuanenRac/HYDRA-UMC-DASHBOARD-AI)** — Smart Summaries and Anomaly Highlighting panels over DATALAKE/ANOMALY-DETECTOR, with an honest statistical fallback.
- **[HYDRA-UMC-TOOL-CLI](https://github.com/JuanenRac/HYDRA-UMC-TOOL-CLI)** — fleet CLI with a real, stable exit-code contract, a genuine live client of HYDRA-UMC-SERVER's own API.
- **[HYDRA-UMC-WATCH](https://github.com/JuanenRac/HYDRA-UMC-WATCH)** — WearOS companion app with haptic alert patterns and a paired-phone voice relay (not yet run on a physical watch).
- **[URTC-SMART-RACK](https://github.com/JuanenRac/URTC-SMART-RACK)** — firmware for a board-mounting rack with real tool-ID decoding and Smart Idle pre-heating logic.
- **[URTC-VISION-TOOL](https://github.com/JuanenRac/URTC-VISION-TOOL)** — firmware plus a real Python vision companion for a thermal/RGB inspection tool head.

## 📚 Documentation

Where to read more:

* **[`docs/AGENT_REFERENCE.md`](docs/AGENT_REFERENCE.md)** — real command/output reference for `hydra-umc-agent`, the read-only diagnostics CLI.
* **[`docs/INSTALLATION.md`](docs/INSTALLATION.md)** — installation design: target platform and intended installation sequence.
* **[`docs/CM5_PROVISIONING.md`](docs/CM5_PROVISIONING.md)** — the full guide for turning Raspberry Pi OS Lite into HYDRA-UMC-OS.
* **[`docs/CM5_WINDOWS_HOST_FLASHING.md`](docs/CM5_WINDOWS_HOST_FLASHING.md)** — the verified procedure for flashing a CM5 from a Windows host.
* **[`docs/CM5_FIRST_BOOT_CHECKLIST.md`](docs/CM5_FIRST_BOOT_CHECKLIST.md)** — a BASE-platform checklist for a CM5's first boot.
* **[`docs/CM5_PACKAGE_MANIFEST.md`](docs/CM5_PACKAGE_MANIFEST.md)** — the real package list per deployment phase.
* **[`docs/CM5_ECOSYSTEM_DEPLOYMENT.md`](docs/CM5_ECOSYSTEM_DEPLOYMENT.md)** — the phased, independently-rollback-able rollout plan for the rest of the ecosystem onto a CM5.
* **[`docs/CM5_SOFTWARE_READINESS.md`](docs/CM5_SOFTWARE_READINESS.md)** — what has been verified without physical CM5 hardware, and where that verification stops.
* **[`docs/SERVICE_MODEL.md`](docs/SERVICE_MODEL.md)** — how HYDRA-UMC services run: dedicated users, config paths, dependency/readiness ordering.
* **[`docs/DEPLOY_CONTRACT.md`](docs/DEPLOY_CONTRACT.md)** — the deployment contract of the installers: keep the program in use, restart the unit if it runs, check its health and put the old program back if it does not hold; the `hydra-umc-os deploy` command.
* **[`docs/UPDATE_MODEL.md`](docs/UPDATE_MODEL.md)** — the separate update channels for the OS, HYDRA-UMC packages, Hailo runtimes, and MCU/URTC firmware.
* **[`docs/SDK_INTEGRATION_BOUNDARY.md`](docs/SDK_INTEGRATION_BOUNDARY.md)** — how this repo consumes HYDRA-UMC-SDK's published contract without vendoring it.
* **[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)** — development rules: native-Raspberry-Pi-OS-interfaces-first, the required test order.
* **[`docs/HEADER_CONVENTION.md`](docs/HEADER_CONVENTION.md)** — the copyright/license header convention for new source and doc files.
* **[`provisioning/ssh_hardening.md`](provisioning/ssh_hardening.md)** — the real SSH-hardening steps for a CM5 (verify key login before disabling password auth).
* [Security baseline of the ecosystem](https://github.com/JuanenRac/HYDRA-UMC-DOCS/blob/main/docs/SECURITY_BASELINE.md)
* [Threat model of the ecosystem](https://github.com/JuanenRac/HYDRA-UMC-DOCS/blob/main/docs/THREAT_MODEL.md)
* [Changelog of this repository](CHANGELOG.md)
* [License of this repository](LICENSE.md)

## 🤝 Contributing & Community

* Before a pull request run `HYDRA_UMC_CI=1 py -3 tools/ci_validate.py` (or `HYDRA_UMC_CI=1 python3 tools/ci_validate.py`): it must print `CI_VALIDATION=PASS`. Do not run `build.sh` or `build.bat` for this check; building is not a check.
* The eight READMEs are written from one source in HYDRA-UMC-DOCS; do not edit them by hand. Change the source and write them again with `tools/make_readmes.py`.
* Do not state in a README what has not run: say "simulated" or "not tried on hardware" where that is the truth.
* See [CONTRIBUTING.md](CONTRIBUTING.md), the [code of conduct](CODE_OF_CONDUCT.md), [SECURITY.md](SECURITY.md) and [SUPPORT.md](SUPPORT.md).

## 👤 AUTHOR

**JuanenRac (Electro Hobby 3D)** · electrohobby3d@gmail.com

## 📜 LICENSE

GPL-3.0-or-later - [LICENSE](LICENSE).
