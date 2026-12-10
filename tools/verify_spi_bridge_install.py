#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - installers of the spi_bridge and of the safety observer
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Without root: the installer of the spi_bridge does nothing without --apply and never enables the unit; its unit reads the token file the installer
writes and listens on loopback; the safety zones hook installs the observer unit next to the service (run in a temporary folder with a stand-in systemctl)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "provisioning" / "install_spi_bridge.sh"
HOOK = ROOT / "provisioning" / "build_hooks" / "safety-zones.sh"
UNIT = ROOT.parent / "HYDRA-UMC" / "src" / "cm5_host" / "spi_bridge" / "systemd" / "hydra-umc-spi-bridge.service"
BASH = shutil.which("bash")


def posix(path: Path) -> str:
    return re.sub(r"^([A-Za-z]):", lambda match: "/" + match.group(1).lower(), path.as_posix()) if os.name == "nt" else path.as_posix()


class SpiBridgeInstaller(unittest.TestCase):
    def setUp(self) -> None:
        self.text = INSTALLER.read_text(encoding="utf-8")

    @unittest.skipUnless(BASH, "needs bash")
    def test_without_apply_it_only_says_so(self) -> None:
        done = subprocess.run([BASH, "-c", 'bash "$0"', posix(INSTALLER)], capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Dry-run", done.stdout)

    def test_it_makes_the_token_and_never_enables_the_unit(self) -> None:
        self.assertIn('device_defaults.py" spi-bridge --apply', self.text)
        commands = [line.strip() for line in self.text.splitlines() if line.strip().startswith("systemctl ")]
        self.assertEqual(commands, ["systemctl daemon-reload", 'systemctl try-restart "$UNIT"'])

    @unittest.skipUnless(UNIT.is_file(), "HYDRA-UMC is not next to this repository")
    def test_the_unit_reads_the_token_file_stays_on_loopback_and_passes_the_heartbeat_of_the_zones(self) -> None:
        unit = UNIT.read_text(encoding="utf-8")
        self.assertIn("\nEnvironmentFile=/etc/hydra-umc/spi-bridge.env\n", unit)
        start = next(line for line in unit.splitlines() if line.startswith("ExecStart="))
        self.assertIn("--host 127.0.0.1", start)
        self.assertIn("--zones-state-url http://127.0.0.1:8108", start)
        self.assertNotIn("--allow-writes-without-token", start)
        self.assertNotIn("--zones-allow-caller-observation", start)


@unittest.skipUnless(BASH, "needs bash")
class ObserverUnit(unittest.TestCase):
    def run_hook(self, with_unit: bool) -> tuple[subprocess.CompletedProcess[str], Path]:
        base = Path(tempfile.mkdtemp(prefix="observer-hook-"))
        self.addCleanup(shutil.rmtree, base, True)
        source, units = base / "source", base / "units"
        (source / "systemd").mkdir(parents=True)
        units.mkdir()
        if with_unit:
            (source / "systemd" / "hydra-umc-safety-observer.service").write_text("[Service]\n", encoding="utf-8")
        function = HOOK.read_text(encoding="utf-8")
        function = function[function.index("hook_after_install() {"):]
        script = base / "run.sh"
        script.write_text(
            "set -euo pipefail\nsystemctl() { :; }\n"
            f'SOURCE="{posix(source)}"\nSZ_CONFIG_DIR=/etc/hydra-umc-safety-zones\nexport HYDRA_UMC_UNIT_DIR="{posix(units)}"\n' + function + "hook_after_install\n",
            encoding="utf-8", newline="\n")
        return subprocess.run([BASH, "-c", 'bash "$0"', posix(script)], capture_output=True, text=True, check=False), units

    def test_the_observer_unit_is_installed_and_the_service_wants_it(self) -> None:
        done, units = self.run_hook(True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((units / "hydra-umc-safety-observer.service").is_file())
        drop_in = (units / "hydra-umc-safety-zones.service.d" / "20-observer.conf").read_text(encoding="utf-8")
        self.assertIn("Wants=hydra-umc-safety-observer.service", drop_in)

    def test_a_source_without_it_says_the_cell_stays_inhibited(self) -> None:
        done, units = self.run_hook(False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("INHIBITED", done.stderr)
        self.assertEqual(list(units.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
