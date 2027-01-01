#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/run_verifiers.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The one list of the checks of this repository. The CI of a pull request and the local build test (tools/extra_build_steps.py) both run it, and it
refuses to start when a tools/verify_*.py is neither in the list nor among the exceptions, each with its reason."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SDK = ROOT.parent / "HYDRA-UMC-SDK"

VERIFIERS = (
    "agent_deployment_contract", "unit_hardening", "recovery_scope", "npm_installer", "preflight_negative", "preflight_idempotent", "rollback",
    "ab_slots", "wifi_provision", "trust_dir", "generate_secrets", "service_identity", "result_keys", "gateway_env", "gateway_installer",
    "kiosk_installer", "apt_packages", "package_component", "deploy_release", "package_install", "update_bundle", "fleet_update",
    "component_links", "deploy_tree", "sdk_provision", "sdk_contracts", "safety_zones_install", "device_defaults", "spi_bridge_install",
    "install_plan", "profiles", "platform_profile", "installer_generation", "secrets_panel", "updater_sudoers", "mqtt_tls", "firewall",
    "optional_journals", "go_toolchain", "rust_toolchain", "service_registry", "backup_settings", "os_guard_and_docs", "bump_version",
    "device_identity", "deb_package", "github_api",
)
# verifier -> the sibling checkout without which it cannot run
NEEDS_SIBLING = {"voice_gateway_deployment_contract": "HYDRA-UMC-VOICE-UI", "sdk_contracts": "HYDRA-UMC-SDK"}
EXCEPTIONS = {
    "polkit_rules": "needs root and polkit on a machine that can be changed (workflow Polkit rules)",
    "sudoers_rule": "needs root and sudo on a machine that can be changed (workflow Polkit rules)",
}
EXTRA = (("tools/platform_profile.py", "--check"), ("tools/make_updater_sudoers.py", "--check"))


def missing_from_the_lists(tools: Path) -> list[str]:
    known = set(VERIFIERS) | set(NEEDS_SIBLING) | set(EXCEPTIONS)
    return sorted(path.stem.removeprefix("verify_") for path in tools.glob("verify_*.py") if path.stem.removeprefix("verify_") not in known)


def commands() -> list[tuple[str, ...]]:
    names = [*VERIFIERS, *(name for name in NEEDS_SIBLING if name not in VERIFIERS)]
    found = []
    for name in names:
        sibling = NEEDS_SIBLING.get(name)
        if sibling and not (ROOT.parent / sibling).is_dir():
            print(f"VERIFIER=SKIPPED {name}: the sibling {sibling} checkout is not present")
            continue
        found.append((f"tools/verify_{name}.py",))
    # CI checks the self-contained BASE plan. A full local preflight also validates a sibling SDK checkout before a real CM5 is changed.
    return [*found, *EXTRA, ("provisioning/preflight_cm5.py", "--skip-sdk")]


def ci_runs_this_list(workflow: Path) -> bool:
    """The CI of a pull request has to run this file, and not a list of its own."""
    return "python tools/run_verifiers.py" in workflow.read_text(encoding="utf-8")


def main() -> int:
    if not ci_runs_this_list(ROOT / ".github" / "workflows" / "ci.yml"):
        print("VERIFIERS=FAIL .github/workflows/ci.yml does not run tools/run_verifiers.py", file=sys.stderr)
        return 1
    unlisted = missing_from_the_lists(ROOT / "tools")
    if unlisted:
        print(f"VERIFIERS=FAIL not listed in tools/run_verifiers.py: {', '.join(unlisted)}", file=sys.stderr)
        return 1
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join(part for part in (str(ROOT / "agent" / "src"), environment.get("PYTHONPATH", "")) if part)
    failed = []
    for command in commands():
        print("+", " ".join(command), flush=True)
        if subprocess.run((sys.executable, *command), cwd=ROOT, env=environment, check=False).returncode != 0:
            failed.append(" ".join(command))
    if failed:
        print("VERIFIERS=FAIL " + "; ".join(failed), file=sys.stderr)
        return 1
    print("VERIFIERS=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
