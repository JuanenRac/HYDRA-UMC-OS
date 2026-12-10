#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - Is every installed service healthy? The judge of a two-slot trial
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Ask every installed service whether it is well and tell `ab_slots.py`: the new system is confirmed only when ALL of them are.

    ab_health.py check                 print the health of the services; changes nothing
    ab_health.py evaluate              what the unit hydra-umc-ab-health runs: judge the open trial, if there is one

The installed services are the `hydra-umc-*.service` units that are enabled, plus any of them that failed. A service is well when its unit is
active and has stayed so for `--stable-seconds` (a one-shot unit that ended with success counts too) and, when the registry (`ports.yaml`)
gives it a port and a health route, that route answers on this machine: a success, or 401/403 (it serves and protects the route). Everything
else is not well: a unit that cannot be asked, a route that does not answer, and a system where no service at all is enabled.

While something is not well the trial is left open until its time limit, and then it fails: the default boot entry was never changed, so the
next boot is the old slot. Nothing here reboots. It has not been run on a board.
"""
from __future__ import annotations

import argparse
import json
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # the unit runs python3 -I, which leaves the folder of the script out

import ab_slots

PATTERN = "hydra-umc-*.service"
OWN_UNIT = "hydra-umc-ab-health.service"
DEFAULT_STATE = "/var/lib/hydra-umc/ab-slots.json"
DEFAULT_BOOT_DIR = "/boot/firmware"
BOOT_PARTITION_FILE = "/proc/device-tree/chosen/bootloader/partition"
DEFAULT_STABLE_SECONDS = 30.0

Runner = Callable[[list[str]], str]
Probe = Callable[[str], "int | None"]


class HealthError(Exception):
    """The question could not be asked."""


def run_systemctl(arguments: list[str]) -> str:
    try:
        done = subprocess.run(["systemctl", *arguments], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        raise HealthError(f"systemctl cannot be run ({type(error).__name__})") from error
    if done.returncode != 0:
        raise HealthError(f"systemctl {arguments[0]} answered {done.returncode}")
    return done.stdout


def http_status(path_on_loopback: str) -> int | None:
    """The status of `127.0.0.1:<port><route>` over HTTP, or over HTTPS when HTTP gets no answer; None when neither does."""
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # loopback only: the certificate of a node names its address, not 127.0.0.1
    for scheme in ("http", "https"):
        try:
            with urllib.request.urlopen(f"{scheme}://127.0.0.1:{path_on_loopback}", timeout=3, context=context if scheme == "https" else None) as answer:
                return int(answer.status)
        except urllib.error.HTTPError as error:
            return int(error.code)
        except (OSError, ValueError):
            continue
    return None


def health_routes(ports_file: Path) -> dict[str, str]:
    """unit -> `port/route` for the services of the registry that have both."""
    routes: dict[str, str] = {}
    current: dict[str, str] = {}

    def close() -> None:
        unit, port, route = current.get("systemd_unit", ""), current.get("port", ""), current.get("health_path", "")
        if unit.endswith(".service") and port.isdigit() and route.startswith("/"):
            routes[unit] = f"{port}{route}"

    for line in ports_file.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text.startswith("- name:"):
            close()
            current = {}
        elif ":" in text and not text.startswith("#"):
            key, _, value = text.partition(":")
            current[key.strip()] = value.strip()
    close()
    return routes


def _units(runner: Runner, arguments: list[str]) -> set[str]:
    found = set()
    for line in runner(arguments).splitlines():
        words = line.replace("●", " ").split()
        if words and words[0].startswith("hydra-umc-") and words[0].endswith(".service") and "@" not in words[0]:
            found.add(words[0])
    return found - {OWN_UNIT}


def check_services(routes: dict[str, str], uptime: float | None, *, stable_seconds: float, runner: Runner, probe: Probe) -> dict[str, str]:
    """unit -> "ok", or why it is not well. Raises HealthError when the list of services cannot be had."""
    units = _units(runner, ["list-unit-files", "--type=service", "--state=enabled,enabled-runtime", "--no-legend", "--plain", PATTERN])
    units |= _units(runner, ["list-units", "--type=service", "--state=failed", "--no-legend", "--plain", PATTERN])
    report: dict[str, str] = {}
    for unit in sorted(units):
        try:
            shown = runner(["show", unit, "-p", "Type", "-p", "ActiveState", "-p", "Result", "-p", "ActiveEnterTimestampMonotonic"])
        except HealthError as error:
            report[unit] = str(error)
            continue
        facts = dict(line.split("=", 1) for line in shown.splitlines() if "=" in line)
        state = facts.get("ActiveState", "unknown")
        if facts.get("Type") == "oneshot" and state == "inactive" and facts.get("Result") == "success":
            report[unit] = "ok"
            continue
        if state != "active":
            report[unit] = f"the unit is {state}"
            continue
        since = facts.get("ActiveEnterTimestampMonotonic", "")
        if stable_seconds > 0 and (uptime is None or not since.isdigit() or uptime - int(since) / 1_000_000 < stable_seconds):
            report[unit] = "the unit has not been up long enough"
            continue
        route = routes.get(unit)
        if route is not None:
            status = probe(route)
            if status is None or not (200 <= status < 300 or status in (401, 403)):
                report[unit] = "the health route does not answer" if status is None else f"the health route answers {status}"
                continue
        report[unit] = "ok"
    return report


def all_well(report: dict[str, str]) -> bool:
    return bool(report) and all(value == "ok" for value in report.values())


def booted_slot(partition_file: Path, layout: ab_slots.SlotLayout = ab_slots.DEFAULT_LAYOUT) -> str:
    """The slot that is running, from the partition number the Raspberry Pi boot loader leaves in the device tree."""
    try:
        raw = partition_file.read_bytes()
    except OSError as error:
        raise HealthError(f"the slot that booted cannot be read ({type(error).__name__})") from error
    number = int.from_bytes(raw, "big") if len(raw) == 4 else -1
    for slot, partition in layout.boot_partition.items():
        if partition == number:
            return slot
    raise HealthError(f"the boot loader started partition {number}, which is neither slot")


def main(argv: list[str] | None = None, *, runner: Runner = run_systemctl, probe: Probe = http_status) -> int:
    parser = argparse.ArgumentParser(description="Judge a two-slot trial by the health of every installed service.")
    parser.add_argument("command", choices=("check", "evaluate"))
    parser.add_argument("--state", default=DEFAULT_STATE, help="the JSON state file of ab_slots.py")
    parser.add_argument("--dir", default=DEFAULT_BOOT_DIR, help="autoboot: the boot partition folder that holds autoboot.txt")
    parser.add_argument("--backend", choices=("sim", "autoboot"), default="autoboot")
    parser.add_argument("--booted", choices=ab_slots.SLOTS, help="the slot that is running (default: read from the boot loader)")
    parser.add_argument("--ports", default=str(HERE / "ports.yaml"), help="the service registry")
    parser.add_argument("--partition-file", default=BOOT_PARTITION_FILE)
    parser.add_argument("--stable-seconds", type=float, default=DEFAULT_STABLE_SECONDS, help="how long a unit must have been active")
    args = parser.parse_args(argv)
    uptime = ab_slots._uptime()
    try:
        routes = health_routes(Path(args.ports))
        report = check_services(routes, uptime, stable_seconds=args.stable_seconds, runner=runner, probe=probe)
        healthy = all_well(report)
    except (OSError, HealthError) as error:
        report, healthy = {"error": str(error)}, False
    if args.command == "check":
        print(json.dumps({"healthy": healthy, "services": report}, sort_keys=True))
        return 0 if healthy else 1
    try:
        backend: ab_slots.Backend
        if args.backend == "sim":
            backend = ab_slots.SimulatedBackend(Path(args.dir))
        else:
            def writer(slot: str, image: Path) -> None:
                raise ab_slots.SlotError("this tool writes no image")

            backend = ab_slots.AutobootBackend(Path(args.dir), writer)
        manager = ab_slots.SlotManager(Path(args.state), backend)
        if manager.load()["trial"] is None:
            print(json.dumps({"unchanged": True, "trial": None}))
            return 0
        booted = args.booted or booted_slot(Path(args.partition_file))
        result = manager.evaluate(now=time.time(), booted=booted, healthy=healthy, uptime=uptime)
    except (ab_slots.SlotError, HealthError) as error:
        print(f"AB_HEALTH=REFUSED {error}", file=sys.stderr)
        return 1
    print(json.dumps({"healthy": healthy, "services": report, "slots": result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
