#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - provisioning/device_defaults.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The settings a new installation gets without anybody typing them. Run by the installers; safe to run again.

    device_defaults.py safety-zones   [--apply]   the observer of the safety zones: stateful mode on, and a token of its own
    device_defaults.py spi-bridge     [--apply]   the token of the spi_bridge, made on this machine and shared with HYDRA-UMC-SERVER
    device_defaults.py update-panel   [--apply]   the root helper behind the panel "update from a file": on, with the one-time code
    device_defaults.py grasp-camera --robot ID=URL --held-label NAME [--apply]
                                                  the camera that tells HYDRA-UMC-ORCHESTRATOR whether a part is held

The last one cannot be guessed (which camera watches which robot, and the classes of the model), so it only runs when it is told.

Rules, the same for all of them:

* **A line or a setting that is already there is never changed**, whatever its value (an empty value is the operator's way of leaving it off).
* **A secret is made here** (`secrets.token_hex(32)`), written to a file other accounts cannot read, and **never printed**.
* Dry run unless `--apply`. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_secrets as gs  # noqa: E402 - the sibling module, found next to this file

OBSERVER_KEY = "SAFETY_ZONES_OBSERVER_TOKEN"
STATEFUL_KEY = "SAFETY_ZONES_STATEFUL"
SPI_KEY = "HYDRA_UMC_SPI_BRIDGE_TOKEN"
SPI_FILE_KEY = SPI_KEY + "_FILE"
SAFETY_ENV = Path("/etc/hydra-umc-safety-zones/safety-zones.env")
SAFETY_LEGACY_ENV = Path("/etc/hydra-umc/safety-zones.env")
SPI_ENV = Path("/etc/hydra-umc/spi-bridge.env")
SERVER_ENV = Path("/etc/hydra-umc/server.env")
HELPER_CONFIG = Path("/etc/hydra-umc/helper.json")
SERVER_DATA = Path("/opt/hydra-umc/server/data")
# what the panel needs: the helper (root) and the server (its own configuration)
HELPER_SETTINGS: dict[str, Any] = {"enabled": True, "requireTotp": True, "allowBundle": True}
SERVER_SETTINGS = (("maintenance", "enabled"), ("fleetUpdate", "helper"), ("bundleUpload", "enabled"))
ORCHESTRATOR_CONFIG = Path("/etc/hydra-umc/orchestrator.json")
ORCHESTRATOR_ENV = Path("/etc/hydra-umc/orchestrator.env")
CONFIG_KEY = "ORCHESTRATOR_CONFIG"
# a server that has any of these has already started once
SERVER_HAS_RUN = ("server-config.json", "settings.json", "users.json")


def values(path: Path) -> dict[str, str]:
    """KEY -> value of the active lines of an env file; empty when there is no file."""
    if not path.is_file():
        return {}
    return {key: value for _, key, value in gs.parse(path.read_text(encoding="utf-8"))}


def usable(value: str | None) -> bool:
    return bool(value) and not gs.is_placeholder(value or "")


def append_lines(path: Path, lines: list[tuple[str, str]], header: str) -> None:
    """Adds `KEY=VALUE` lines (replacing a line of the same key that still holds an example value). A file that exists keeps its owner and mode;
    a new one is readable by its owner only."""
    before = os.stat(path) if path.is_file() else None
    text = path.read_text(encoding="utf-8") if before else header
    rows = text.split("\n")
    present = {key: index for index, key, _ in gs.parse(text)}
    new: list[str] = []
    for key, value in lines:
        if key in present:
            rows[present[key]] = f"{key}={value}"
        else:
            new.append(f"{key}={value}")
    text = "\n".join(rows)
    if new:
        base = text.rstrip("\n")
        text = (base + "\n" if base else "") + "\n".join(new) + "\n"
    gs.write_private(path, text)
    if before is not None:
        os.chmod(path, before.st_mode & 0o7777)
        if hasattr(os, "chown"):
            try:
                os.chown(path, before.st_uid, before.st_gid)
            except PermissionError:
                pass


def safety_zones(env_file: Path, legacy: Path, apply: bool) -> int:
    """The service reads the two settings from its environment file, which its unit already names (`--stateful` and `--observer-token` are the same
    two settings on a command line, where every account of the machine could read the token)."""
    current, earlier = values(env_file), values(legacy)
    wanted: list[tuple[str, str]] = []

    def configured(key: str) -> bool:
        for found in (current, earlier):
            if key in found and not gs.is_placeholder(found[key]):
                return True
        return False

    if not configured(STATEFUL_KEY):
        wanted.append((STATEFUL_KEY, "1"))
    if not configured(OBSERVER_KEY):
        wanted.append((OBSERVER_KEY, secrets.token_hex(32)))
    if not wanted:
        print(f"SAFETY_OBSERVER=UNCHANGED {env_file}: already configured")
        return 0
    names = ", ".join(key for key, _ in wanted)
    if not apply:
        print(f"[dry-run] SAFETY_OBSERVER would add to {env_file}: {names}")
        return 0
    append_lines(env_file, wanted, "# Settings of HYDRA-UMC-SAFETY-ZONES (read by systemd as root). The observer sends its heartbeats with SAFETY_ZONES_OBSERVER_TOKEN.\n")
    print(f"SAFETY_OBSERVER=CONFIGURED {env_file}: {names} (values not shown)")
    return 0


def spi_bridge(spi_env: Path, server_env: Path, apply: bool) -> int:
    """One token, in two files: the one the spi_bridge reads and the settings file of the server (when the server is installed)."""
    bridge, server = values(spi_env), values(server_env)
    server_has_line = SPI_FILE_KEY in server or (SPI_KEY in server and not gs.is_placeholder(server[SPI_KEY]))
    bridge_has_line = SPI_FILE_KEY in bridge or (SPI_KEY in bridge and not gs.is_placeholder(bridge[SPI_KEY]))
    if usable(bridge.get(SPI_KEY)) and usable(server.get(SPI_KEY)) and bridge[SPI_KEY] != server[SPI_KEY]:
        print(f"SPI_TOKEN=WARNING {spi_env} and {server_env} hold different tokens: neither was changed; the server cannot flash until they match", file=sys.stderr)
        return 0
    if bridge_has_line:
        chosen = (SPI_FILE_KEY, bridge[SPI_FILE_KEY]) if SPI_FILE_KEY in bridge and not usable(bridge.get(SPI_KEY)) else (SPI_KEY, bridge.get(SPI_KEY, ""))
    elif server_has_line:
        chosen = (SPI_FILE_KEY, server[SPI_FILE_KEY]) if SPI_FILE_KEY in server and not usable(server.get(SPI_KEY)) else (SPI_KEY, server.get(SPI_KEY, ""))
    else:
        chosen = (SPI_KEY, secrets.token_hex(32))
    todo: list[Path] = []
    if not bridge_has_line:
        todo.append(spi_env)
    if server_env.is_file() and not server_has_line:
        todo.append(server_env)
    if not todo:
        print(f"SPI_TOKEN=UNCHANGED {spi_env}: already configured")
        return 0
    where = ", ".join(str(path) for path in todo)
    if not apply:
        print(f"[dry-run] SPI_TOKEN would write {chosen[0]} to: {where}")
        return 0
    for path in todo:
        append_lines(path, [chosen], "# Token of the spi_bridge of this machine, made when it was installed. HYDRA-UMC-SERVER holds the same one.\n")
    print(f"SPI_TOKEN=CONFIGURED {where} (value not shown)")
    return 0


def _write_json(path: Path, data: dict[str, Any], mode: int, owner_of: Path | None = None) -> None:
    before = os.stat(path) if path.is_file() else None
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    with open(temporary, "x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(data, indent=2) + "\n")
    os.chmod(temporary, before.st_mode & 0o7777 if before else mode)
    owner = before or (os.stat(owner_of) if owner_of is not None else None)
    if owner is not None and hasattr(os, "chown"):
        try:
            os.chown(temporary, owner.st_uid, owner.st_gid)
        except PermissionError:
            pass
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any] | None:
    """The object of the file, {} when there is no file, None when it cannot be understood (and must not be rewritten)."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def update_panel(helper_config: Path, server_data: Path, apply: bool) -> int:
    """The root helper with the one-time code and the uploaded files allowed, and the three switches of the server."""
    if helper_config.is_symlink():
        print(f"UPDATE_PANEL=REFUSED {helper_config} is a link", file=sys.stderr)
        return 2
    helper = _read_json(helper_config)
    if helper is None:
        print(f"UPDATE_PANEL=REFUSED {helper_config} is not a JSON object: it was left as it is", file=sys.stderr)
        return 2
    missing = {key: value for key, value in HELPER_SETTINGS.items() if key not in helper}
    merged = {**helper, **missing}
    if missing:
        if apply:
            _write_json(helper_config, merged, 0o644)
        print(f"{'' if apply else '[dry-run] '}UPDATE_PANEL=HELPER {helper_config}: added {', '.join(sorted(missing))}")
    else:
        print(f"UPDATE_PANEL=UNCHANGED {helper_config}")
    for key, wanted in HELPER_SETTINGS.items():
        if merged.get(key) != wanted:
            print(f"UPDATE_PANEL=NOTE {helper_config} keeps {key} = {json.dumps(merged.get(key))} (set before; the panel expects {json.dumps(wanted)})")

    config_file = server_data / "server-config.json"
    if not any((server_data / name).exists() for name in SERVER_HAS_RUN):
        # a configuration written before the first start would make the server think it is not new
        print(f"UPDATE_PANEL=WAIT HYDRA-UMC-SERVER has not started yet ({server_data}): start it once and run this again to switch the panel on", file=sys.stderr)
        return 0
    config = _read_json(config_file)
    if config is None or config_file.is_symlink():
        print(f"UPDATE_PANEL=REFUSED {config_file} cannot be read as a JSON object: it was left as it is", file=sys.stderr)
        return 2
    added: list[str] = []
    for section, key in SERVER_SETTINGS:
        block = config.get(section)
        if block is None:
            block = config[section] = {}
        if isinstance(block, dict) and key not in block:
            block[key] = True
            added.append(f"{section}.{key}")
        elif not isinstance(block, dict) or block[key] is not True:
            print(f"UPDATE_PANEL=NOTE {config_file} keeps {section}.{key} as it was set before")
    if not added:
        print(f"UPDATE_PANEL=UNCHANGED {config_file}")
        return 0
    if apply:
        _write_json(config_file, config, 0o640, owner_of=server_data)
    print(f"{'' if apply else '[dry-run] '}UPDATE_PANEL=SERVER {config_file}: switched on {', '.join(added)}")
    return 0


def grasp_camera(config_file: Path, env_file: Path, robots: list[str], held: str, empty: list[str], min_confidence: float, max_age_ms: int, apply: bool) -> int:
    """The block `grasp_verification.camera` of the orchestrator, and the line of its environment file that names the configuration."""
    cameras: dict[str, str] = {}
    for spec in robots:
        robot, separator, url = spec.partition("=")
        if not separator or not robot or not url.startswith(("http://", "https://")):
            print(f"GRASP_CAMERA=REFUSED --robot is ID=http://address, not {spec!r}", file=sys.stderr)
            return 2
        cameras[robot] = url
    if not cameras or not held:
        print("GRASP_CAMERA=REFUSED --robot ID=URL and --held-label are needed", file=sys.stderr)
        return 2
    if not 0.5 <= min_confidence <= 1 or not 1 <= max_age_ms <= 60_000 or held in empty:
        print("GRASP_CAMERA=REFUSED --min-confidence is 0.5 to 1, --max-age-ms 1 to 60000, and no --empty-label is the held one", file=sys.stderr)
        return 2
    named = values(env_file).get(CONFIG_KEY, "")
    if named:
        config_file = Path(named)
    config = _read_json(config_file)
    if config is None or config_file.is_symlink():
        print(f"GRASP_CAMERA=REFUSED {config_file} cannot be read as a JSON object: it was left as it is", file=sys.stderr)
        return 2
    if "grasp_verification" in config:
        print(f"GRASP_CAMERA=UNCHANGED {config_file} already has grasp_verification")
    else:
        camera: dict[str, Any] = {"robots": cameras, "held_label": held, "empty_labels": empty, "min_confidence": min_confidence}
        config["grasp_verification"] = {"enabled": True, "max_age_ms": max_age_ms, "camera": camera}
        if apply:
            _write_json(config_file, config, 0o644)
        print(f"{'' if apply else '[dry-run] '}GRASP_CAMERA=CONFIGURED {config_file}: {', '.join(sorted(cameras))}")
    if not named:
        if apply:
            append_lines(env_file, [(CONFIG_KEY, config_file.as_posix())], "# Settings of HYDRA-UMC-ORCHESTRATOR (read by systemd as root).\n")
        print(f"{'' if apply else '[dry-run] '}GRASP_CAMERA=ENV {env_file}: {CONFIG_KEY}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["safety-zones", "spi-bridge", "update-panel", "grasp-camera"])
    parser.add_argument("--robot", action="append", default=[], metavar="ID=URL", help="grasp-camera: the vision node that watches a robot; repeat for each robot")
    parser.add_argument("--held-label", default="", help="grasp-camera: the class the model gives to a part held by the gripper")
    parser.add_argument("--empty-label", action="append", default=[], help="grasp-camera: the class of an empty gripper; repeat for several")
    parser.add_argument("--min-confidence", type=float, default=0.8)
    parser.add_argument("--max-age-ms", type=int, default=1000)
    parser.add_argument("--orchestrator-config", type=Path, default=ORCHESTRATOR_CONFIG)
    parser.add_argument("--orchestrator-env", type=Path, default=ORCHESTRATOR_ENV)
    parser.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    parser.add_argument("--safety-env", type=Path, default=SAFETY_ENV)
    parser.add_argument("--safety-legacy-env", type=Path, default=SAFETY_LEGACY_ENV)
    parser.add_argument("--spi-env", type=Path, default=SPI_ENV)
    parser.add_argument("--server-env", type=Path, default=SERVER_ENV)
    parser.add_argument("--helper-config", type=Path, default=HELPER_CONFIG)
    parser.add_argument("--server-data", type=Path, default=SERVER_DATA)
    args = parser.parse_args(argv)
    if args.what == "safety-zones":
        return safety_zones(args.safety_env, args.safety_legacy_env, args.apply)
    if args.what == "spi-bridge":
        return spi_bridge(args.spi_env, args.server_env, args.apply)
    if args.what == "grasp-camera":
        return grasp_camera(args.orchestrator_config, args.orchestrator_env, args.robot, args.held_label, args.empty_label, args.min_confidence, args.max_age_ms, args.apply)
    return update_panel(args.helper_config, args.server_data, args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
