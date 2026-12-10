#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/verify_device_defaults.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Proves provisioning/device_defaults.py in temporary folders, with no root and nothing of the host touched: a new installation gets the observer
settings of the safety zones, the shared token of the spi_bridge and the settings of the update panel; a second run changes nothing; what the operator
set stays; no secret is ever printed. Also that the installers call it."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROVISIONING = ROOT / "provisioning"
spec = importlib.util.spec_from_file_location("hydra_umc_os_device_defaults", PROVISIONING / "device_defaults.py")
dd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dd)
BASH = shutil.which("bash")


def run(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = dd.main(list(argv))
    return code, out.getvalue()


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)


class SafetyZonesTests(Base):
    def go(self, *extra: str) -> tuple[int, str]:
        return run("safety-zones", "--safety-env", str(self.base / "new.env"), "--safety-legacy-env", str(self.base / "old.env"), *extra)

    def test_dry_run_writes_nothing(self) -> None:
        code, said = self.go()
        self.assertEqual(code, 0)
        self.assertIn("[dry-run]", said)
        self.assertFalse((self.base / "new.env").exists())

    def test_a_new_installation_gets_the_stateful_mode_and_a_token_that_is_not_printed(self) -> None:
        code, said = self.go("--apply")
        self.assertEqual(code, 0)
        found = dd.values(self.base / "new.env")
        self.assertEqual(found["SAFETY_ZONES_STATEFUL"], "1")
        self.assertEqual(len(found["SAFETY_ZONES_OBSERVER_TOKEN"]), 64)
        self.assertNotIn(found["SAFETY_ZONES_OBSERVER_TOKEN"], said)
        if os.name != "nt":
            self.assertEqual((self.base / "new.env").stat().st_mode & 0o777, 0o600)

    def test_a_second_run_changes_nothing(self) -> None:
        self.go("--apply")
        first = (self.base / "new.env").read_bytes()
        code, said = self.go("--apply")
        self.assertEqual(code, 0)
        self.assertIn("UNCHANGED", said)
        self.assertEqual((self.base / "new.env").read_bytes(), first)

    def test_what_the_operator_set_stays_even_when_it_switches_it_off(self) -> None:
        (self.base / "new.env").write_text("SAFETY_ZONES_TOKEN=mine\nSAFETY_ZONES_STATEFUL=0\nSAFETY_ZONES_OBSERVER_TOKEN=\n", encoding="utf-8")
        code, _ = self.go("--apply")
        self.assertEqual(code, 0)
        self.assertEqual((self.base / "new.env").read_text(encoding="utf-8"), "SAFETY_ZONES_TOKEN=mine\nSAFETY_ZONES_STATEFUL=0\nSAFETY_ZONES_OBSERVER_TOKEN=\n")

    def test_a_setting_of_the_earlier_file_is_not_overridden(self) -> None:
        (self.base / "old.env").write_text("SAFETY_ZONES_OBSERVER_TOKEN=the-token-of-before-0123456789\n", encoding="utf-8")
        self.go("--apply")
        found = dd.values(self.base / "new.env")
        self.assertNotIn("SAFETY_ZONES_OBSERVER_TOKEN", found)
        self.assertEqual(found["SAFETY_ZONES_STATEFUL"], "1")


class SpiTokenTests(Base):
    def go(self, *extra: str) -> tuple[int, str]:
        return run("spi-bridge", "--spi-env", str(self.base / "spi-bridge.env"), "--server-env", str(self.base / "server.env"), *extra)

    def token(self, name: str) -> str:
        return dd.values(self.base / name)["HYDRA_UMC_SPI_BRIDGE_TOKEN"]

    def test_one_token_in_both_files_and_never_printed(self) -> None:
        (self.base / "server.env").write_text("JWT_SECRET=x\n#HYDRA_UMC_SPI_BRIDGE_URL=http://127.0.0.1:8765\n", encoding="utf-8")
        code, said = self.go("--apply")
        self.assertEqual(code, 0)
        self.assertEqual(self.token("server.env"), self.token("spi-bridge.env"))
        self.assertEqual(len(self.token("server.env")), 64)
        self.assertNotIn(self.token("server.env"), said)
        self.assertIn("JWT_SECRET=x", (self.base / "server.env").read_text(encoding="utf-8"))

    def test_a_second_run_changes_nothing(self) -> None:
        (self.base / "server.env").write_text("A=1\n", encoding="utf-8")
        self.go("--apply")
        before = [(self.base / n).read_bytes() for n in ("server.env", "spi-bridge.env")]
        code, said = self.go("--apply")
        self.assertEqual(code, 0)
        self.assertIn("UNCHANGED", said)
        self.assertEqual([(self.base / n).read_bytes() for n in ("server.env", "spi-bridge.env")], before)

    def test_the_token_the_server_already_has_is_the_one_used(self) -> None:
        (self.base / "server.env").write_text("HYDRA_UMC_SPI_BRIDGE_TOKEN=chosen-by-the-operator-123\n", encoding="utf-8")
        self.go("--apply")
        self.assertEqual(self.token("spi-bridge.env"), "chosen-by-the-operator-123")

    def test_without_a_server_the_bridge_keeps_its_token_and_the_server_gets_it_later(self) -> None:
        self.go("--apply")
        self.assertFalse((self.base / "server.env").exists())
        first = self.token("spi-bridge.env")
        (self.base / "server.env").write_text("A=1\n", encoding="utf-8")
        self.go("--apply")
        self.assertEqual(self.token("server.env"), first)

    def test_two_different_tokens_are_reported_and_left(self) -> None:
        (self.base / "server.env").write_text("HYDRA_UMC_SPI_BRIDGE_TOKEN=aaaaaaaaaaaaaaaaaaaa\n", encoding="utf-8")
        (self.base / "spi-bridge.env").write_text("HYDRA_UMC_SPI_BRIDGE_TOKEN=bbbbbbbbbbbbbbbbbbbb\n", encoding="utf-8")
        code, said = self.go("--apply")
        self.assertEqual(code, 0)
        self.assertIn("different tokens", said)
        self.assertNotIn("aaaaaaaa", said)
        self.assertEqual(self.token("server.env"), "aaaaaaaaaaaaaaaaaaaa")

    def test_a_token_file_of_the_server_is_respected(self) -> None:
        (self.base / "server.env").write_text("HYDRA_UMC_SPI_BRIDGE_TOKEN_FILE=/somewhere/token\n", encoding="utf-8")
        self.go("--apply")
        self.assertEqual(dd.values(self.base / "spi-bridge.env"), {"HYDRA_UMC_SPI_BRIDGE_TOKEN_FILE": "/somewhere/token"})


class UpdatePanelTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.helper = self.base / "helper.json"
        self.data = self.base / "data"
        self.data.mkdir()

    def go(self, *extra: str) -> tuple[int, str]:
        return run("update-panel", "--helper-config", str(self.helper), "--server-data", str(self.data), *extra)

    def server_config(self) -> dict:
        return json.loads((self.data / "server-config.json").read_text(encoding="utf-8"))

    def test_the_helper_asks_the_one_time_code_and_allows_the_file(self) -> None:
        (self.data / "users.json").write_text("{}", encoding="utf-8")
        code, _ = self.go("--apply")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.helper.read_text(encoding="utf-8")), {"enabled": True, "requireTotp": True, "allowBundle": True})
        self.assertEqual(self.server_config(), {"maintenance": {"enabled": True}, "fleetUpdate": {"helper": True}, "bundleUpload": {"enabled": True}})

    def test_a_server_that_never_started_gets_no_configuration_file(self) -> None:
        code, said = self.go("--apply")
        self.assertEqual(code, 0)
        self.assertIn("UPDATE_PANEL=WAIT", said)
        self.assertFalse((self.data / "server-config.json").exists())
        self.assertTrue(self.helper.is_file())

    def test_what_was_set_before_stays(self) -> None:
        self.helper.write_text('{"enabled": false, "requireTotp": true}', encoding="utf-8")
        (self.data / "server-config.json").write_text('{"tls": {"enabled": false}, "maintenance": {"enabled": false, "keep": 2}}', encoding="utf-8")
        code, said = self.go("--apply")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.helper.read_text(encoding="utf-8")), {"enabled": False, "requireTotp": True, "allowBundle": True})
        config = self.server_config()
        self.assertEqual(config["maintenance"], {"enabled": False, "keep": 2})
        self.assertEqual(config["tls"], {"enabled": False})
        self.assertIn("keeps maintenance.enabled", said)
        self.assertIn("keeps enabled = false", said)

    def test_a_file_that_cannot_be_understood_is_not_rewritten(self) -> None:
        self.helper.write_text("{ not json", encoding="utf-8")
        code, _ = self.go("--apply")
        self.assertEqual(code, 2)
        self.assertEqual(self.helper.read_text(encoding="utf-8"), "{ not json")

    def test_dry_run_writes_nothing(self) -> None:
        (self.data / "users.json").write_text("{}", encoding="utf-8")
        self.go()
        self.assertFalse(self.helper.exists())
        self.assertFalse((self.data / "server-config.json").exists())


class GraspCameraTests(Base):
    def go(self, *extra: str) -> tuple[int, str]:
        return run("grasp-camera", "--orchestrator-config", str(self.base / "orchestrator.json"), "--orchestrator-env", str(self.base / "orchestrator.env"), *extra)

    def test_the_camera_is_written_once_and_the_environment_names_the_file(self) -> None:
        code, _ = self.go("--robot", "arm-1=http://127.0.0.1:8094", "--held-label", "part_held", "--empty-label", "gripper_empty", "--apply")
        self.assertEqual(code, 0)
        block = json.loads((self.base / "orchestrator.json").read_text(encoding="utf-8"))["grasp_verification"]
        self.assertEqual(block, {"enabled": True, "max_age_ms": 1000, "camera": {"robots": {"arm-1": "http://127.0.0.1:8094"}, "held_label": "part_held",
                                                                                "empty_labels": ["gripper_empty"], "min_confidence": 0.8}})
        self.assertEqual(dd.values(self.base / "orchestrator.env")["ORCHESTRATOR_CONFIG"], (self.base / "orchestrator.json").as_posix())
        before = (self.base / "orchestrator.json").read_bytes()
        code, said = self.go("--robot", "arm-9=http://other", "--held-label", "x", "--apply")
        self.assertEqual(code, 0)
        self.assertIn("UNCHANGED", said)
        self.assertEqual((self.base / "orchestrator.json").read_bytes(), before)

    def test_what_cannot_be_guessed_is_asked_for(self) -> None:
        for arguments in ((), ("--held-label", "x"), ("--robot", "arm-1=camera", "--held-label", "x"), ("--robot", "arm-1=http://c"),
                          ("--robot", "arm-1=http://c", "--held-label", "x", "--min-confidence", "0.1")):
            code, _ = self.go(*arguments, "--apply")
            self.assertEqual(code, 2, arguments)
        self.assertFalse((self.base / "orchestrator.json").exists())


class InstallerTests(unittest.TestCase):
    def read(self, name: str) -> str:
        return (PROVISIONING / name).read_text(encoding="utf-8")

    def test_the_installers_call_it(self) -> None:
        self.assertIn('device_defaults.py" spi-bridge --apply', self.read("build_hooks/server.sh"))
        self.assertIn("device_defaults.py\" safety-zones --apply", self.read("build_hooks/safety-zones.sh"))
        helper = self.read("install_root_helper.sh")
        self.assertIn('device_defaults.py" update-panel --apply', helper)
        self.assertIn("totp-enroll", helper)
        self.assertIn("-t 1", helper)

    @unittest.skipUnless(BASH, "bash is not installed")
    def test_the_hook_configures_a_first_installation_and_leaves_an_existing_one(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            package = base / "source" / "src" / "hydra_umc_safety_zones"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("", encoding="utf-8")
            (package / "main.py").write_text("", encoding="utf-8")  # prepare-config and check-access answer 0
            for name, installed in (("fresh", False), ("existing", True)):
                target = base / name / "target"
                target.mkdir(parents=True)
                if installed:
                    (target / "hydra-umc.project.json").write_text("{}", encoding="utf-8")
                config = base / name / "config"
                environment = dict(os.environ)
                environment.update(
                    HYDRA_UMC_SAFETY_ZONES_CONFIG_DIR=config.as_posix(),
                    HYDRA_UMC_SAFETY_ZONES_LEGACY_FILE=(base / name / "zones.json").as_posix(),
                    HYDRA_UMC_PYTHON=Path(__import__("sys").executable).as_posix(),
                    PYTHONDONTWRITEBYTECODE="1",
                )
                environment.pop("HYDRA_UMC_SAFETY_OBSERVER", None)
                body = f'set -euo pipefail\nSOURCE="{(base / "source").as_posix()}"\nTARGET="{target.as_posix()}"\nSVC_USER=hydra-umc-safety-zones\nsource "{(PROVISIONING / "build_hooks" / "safety-zones.sh").as_posix()}"\n'
                result = subprocess.run([str(BASH), "-c", body], capture_output=True, text=True, env=environment, check=False, timeout=120)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((config / "safety-zones.env").exists(), not installed, result.stdout)


if __name__ == "__main__":
    unittest.main()
