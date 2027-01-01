#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/extra_build_steps.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The steps of this repository beyond the shared build test: the agent tests and the deployment checks."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def fail(message: str) -> None:
    print(f"BUILD_TEST=FAIL {message}", file=sys.stderr)
    raise SystemExit(1)


def run(*command: str, cwd: Path = ROOT, env: dict[str, str] | None = None) -> None:
    print("+", " ".join(command))
    try:
        subprocess.run(command, cwd=cwd, env=env, check=True)
    except FileNotFoundError:
        fail(f"required command not found: {command[0]}")
    except subprocess.CalledProcessError as exc:
        fail(f"command failed with exit code {exc.returncode}: {' '.join(command)}")


def run_agent_checks() -> None:
    environment = dict(os.environ)
    agent_source = str(ROOT / "agent" / "src")
    existing_python_path = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = agent_source if not existing_python_path else os.pathsep.join((agent_source, existing_python_path))
    run(sys.executable, "-m", "unittest", "discover", "-s", "agent/tests", "-v", env=environment)
    run(sys.executable, "tools/run_verifiers.py", env=environment)


def main() -> int:
    if (ROOT / "agent" / "tests").is_dir():
        run_agent_checks()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
