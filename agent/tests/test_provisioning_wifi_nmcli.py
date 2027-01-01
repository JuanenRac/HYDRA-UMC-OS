# =============================================================================
# HYDRA-UMC-OS - agent/tests/test_provisioning_wifi_nmcli.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The part of the Wi-Fi set-up (provisioning/wifi_provision.py) that talks to `nmcli`, with the command replaced by a recorder: the arguments of every call, how
its output is read, how a missing or slow command and a refusal are reported, the wait for the connection and the name of the set-up network."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "provisioning"))

import wifi_provision as wifi  # noqa: E402


def completed(stdout: str = "", stderr: str = "", code: int = 0):
    return mock.Mock(returncode=code, stdout=stdout, stderr=stderr)


class SecretsOnStdinTests(unittest.TestCase):
    def test_with_the_switch_the_password_is_not_an_argument_and_is_not_in_the_error(self) -> None:
        word = "sample-network-word"
        with mock.patch.object(wifi.subprocess, "run", return_value=subprocess.CompletedProcess([], 4, "", f"no: {word}")) as run:
            with self.assertRaises(wifi.NmcliError) as failed:
                wifi.RealNetworkManager(secrets_on_stdin=True).connect("wlan0", "Home", word)
        self.assertNotIn(word, run.call_args.args[0])
        self.assertIn("--ask", run.call_args.args[0])
        self.assertEqual(run.call_args.kwargs["input"], word + "\n")
        self.assertNotIn(word, str(failed.exception))


class RealNetworkManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = wifi.RealNetworkManager()

    def test_a_refused_command_carries_what_nmcli_said(self) -> None:
        with mock.patch.object(wifi.subprocess, "run", return_value=completed(stderr="Error: no device\n", code=10)):
            with self.assertRaises(wifi.NmcliError) as raised:
                self.manager.connect("wlan0", "home", "a-long-enough-key")
        self.assertIn("no device", str(raised.exception))
        with mock.patch.object(wifi.subprocess, "run", return_value=completed(stdout="only on stdout", code=1)):
            with self.assertRaises(wifi.NmcliError) as raised:
                self.manager.scan("wlan0")
        self.assertIn("only on stdout", str(raised.exception))

    def test_a_missing_or_slow_command_is_an_nmcli_error_too(self) -> None:
        for failure in (FileNotFoundError("nmcli"), subprocess.TimeoutExpired("nmcli", 5)):
            with mock.patch.object(wifi.subprocess, "run", side_effect=failure):
                with self.assertRaises(wifi.NmcliError):
                    self.manager.active_wifi_connection("wlan0")

    def test_the_active_connection_is_the_connected_wifi_device_asked_for(self) -> None:
        table = "eth0:ethernet:connected:Wired\nwlan1:wifi:connected:Other\nwlan0:wifi:disconnected:\nbad line\nwlan0:wifi:connected:HomeNet\n"
        with mock.patch.object(wifi.subprocess, "run", return_value=completed(stdout=table)) as run:
            self.assertEqual(self.manager.active_wifi_connection("wlan0"), "HomeNet")
        self.assertEqual(run.call_args.args[0], ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"])
        with mock.patch.object(wifi.subprocess, "run", return_value=completed(stdout="wlan0:wifi:connected:\n")):
            self.assertIsNone(self.manager.active_wifi_connection("wlan0"))
        with mock.patch.object(wifi.subprocess, "run", return_value=completed(stdout="wlan0:wifi:connecting:HomeNet\n")):
            self.assertIsNone(self.manager.active_wifi_connection("wlan0"))

    def test_the_hotspot_and_the_join_use_the_commands_of_nmcli(self) -> None:
        with mock.patch.object(wifi.subprocess, "run", return_value=completed()) as run:
            self.manager.start_hotspot("wlan0", "SETUP", "setup-password-1")
            self.manager.stop_hotspot("wlan0")
            self.manager.connect("wlan0", "HomeNet", "home-password-1")
        commands = [call.args[0][1:] for call in run.call_args_list]
        self.assertEqual(commands[0], ["device", "wifi", "hotspot", "ifname", "wlan0", "ssid", "SETUP", "password", "setup-password-1"])
        self.assertEqual(commands[1], ["connection", "down", "Hotspot"])
        self.assertEqual(commands[2], ["connection", "delete", "Hotspot"])
        self.assertEqual(commands[3], ["device", "wifi", "connect", "HomeNet", "password", "home-password-1", "ifname", "wlan0"])

    def test_a_scan_lists_each_network_once_in_the_order_seen(self) -> None:
        listing = "HomeNet\n\n  Guest  \nHomeNet\nGuest\nOffice\n"
        with mock.patch.object(wifi.subprocess, "run", side_effect=[completed(), completed(stdout=listing)]):
            self.assertEqual(self.manager.scan("wlan0"), ["HomeNet", "Guest", "Office"])


class UnitOrderTests(unittest.TestCase):
    def test_the_wifi_set_up_does_not_hold_back_the_network_target(self) -> None:
        unit = (Path(__file__).resolve().parents[2] / "systemd" / "hydra-umc-wifi-provision.service").read_text(encoding="utf-8")
        ordered = [line.split("=", 1)[1].split() for line in unit.splitlines() if line.startswith("Before=")]
        self.assertNotIn("network-online.target", [target for targets in ordered for target in targets])


class SecretAndLanguageTests(unittest.TestCase):
    PASSWORD = "Sw0rdfish-home-key"

    def setUp(self) -> None:
        self.manager = wifi.RealNetworkManager()

    def test_no_failure_text_holds_the_password(self) -> None:
        answers = (completed(stderr=f"Error: 802-11-wireless-security.psk: '{self.PASSWORD}' is not valid\n", code=1),
                   subprocess.TimeoutExpired(["nmcli", "password", self.PASSWORD], 30), FileNotFoundError("nmcli"))
        for answer in answers:
            kwargs = {"side_effect": answer} if isinstance(answer, BaseException) else {"return_value": answer}
            with mock.patch.object(wifi.subprocess, "run", **kwargs):
                result = wifi.attempt_join(self.manager, "wlan0", "HomeNet", self.PASSWORD, "SETUP", "setup-password-1")
                with self.assertRaises(wifi.NmcliError) as raised:
                    self.manager.start_hotspot("wlan0", "SETUP", self.PASSWORD)
            self.assertFalse(result.ok)
            self.assertNotIn(self.PASSWORD, result.reason)
            self.assertNotIn(self.PASSWORD, str(raised.exception))

    def test_nmcli_is_asked_in_english_whatever_the_language_of_the_system(self) -> None:
        with mock.patch.object(wifi.subprocess, "run", return_value=completed(stdout="wlan0:wifi:connected (externally):Home\n")) as run:
            self.assertEqual(self.manager.active_wifi_connection("wlan0"), "Home")
        self.assertEqual(run.call_args.kwargs["env"]["LC_ALL"], "C")

    def test_a_setup_network_left_open_is_not_a_connection_and_is_removed(self) -> None:
        with mock.patch.object(wifi.subprocess, "run", return_value=completed(stdout="wlan0:wifi:connected:Hotspot\n")) as run:
            self.assertIsNone(self.manager.active_wifi_connection("wlan0"))
            self.assertTrue(wifi.ensure_hotspot_if_disconnected(self.manager, "wlan0", "SETUP", "setup-password-1"))
        commands = [call.args[0][1:3] for call in run.call_args_list]
        self.assertIn(["connection", "delete"], commands)
        self.assertLess(commands.index(["connection", "delete"]), commands.index(["device", "wifi"]) if ["device", "wifi"] in commands else len(commands))


class WaitTests(unittest.TestCase):
    class Runner:
        def __init__(self, answers) -> None:
            self.answers = list(answers)
            self.asked = 0

        def active_wifi_connection(self, ifname: str):
            self.asked += 1
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    def test_the_wait_ends_as_soon_as_the_connection_is_there(self) -> None:
        runner = self.Runner([None, wifi.NmcliError("starting"), "HomeNet"])
        slept: list[float] = []
        ticks = iter(range(0, 1000))
        self.assertTrue(wifi.wait_for_association(runner, "wlan0", 60, sleep=slept.append, clock=lambda: next(ticks) * 1.0, poll_s=2.0))
        self.assertEqual((runner.asked, slept), (3, [2.0, 2.0]))

    def test_the_wait_gives_up_when_the_time_is_over(self) -> None:
        runner = self.Runner([None] * 20)
        ticks = iter(range(0, 1000))
        self.assertFalse(wifi.wait_for_association(runner, "wlan0", 3, sleep=lambda _s: None, clock=lambda: next(ticks) * 1.0))
        self.assertLess(runner.asked, 20)

    def test_the_wait_from_the_environment_is_a_number_from_zero_to_six_hundred(self) -> None:
        default = wifi.DEFAULT_ASSOCIATE_WAIT_SECONDS
        cases = {"15": 15.0, "0": 0.0, "600": 600.0, "601": default, "-1": default, "soon": default, "": default}
        for raw, expected in cases.items():
            with mock.patch.dict(os.environ, {"HYDRA_UMC_WIFI_ASSOCIATE_WAIT_S": raw}):
                self.assertEqual(wifi._associate_wait_from_environment(), expected, raw)
        with mock.patch.dict(os.environ, clear=False):
            os.environ.pop("HYDRA_UMC_WIFI_ASSOCIATE_WAIT_S", None)
            self.assertEqual(wifi._associate_wait_from_environment(), default)


class SetupNameTests(unittest.TestCase):
    def test_the_name_of_the_setup_network_can_stay_the_fixed_one(self) -> None:
        with mock.patch.dict(os.environ, {"HYDRA_UMC_DEVICE_SUFFIX": "off"}):
            self.assertEqual(wifi.device_default_ap_ssid(), wifi.DEFAULT_AP_SSID)

    def test_a_name_that_cannot_be_made_falls_back_to_the_fixed_one(self) -> None:
        with mock.patch.object(wifi.importlib.util, "spec_from_file_location", return_value=None):
            self.assertEqual(wifi.device_default_ap_ssid(), wifi.DEFAULT_AP_SSID)
        with mock.patch.object(wifi.importlib.util, "spec_from_file_location", side_effect=OSError("gone")):
            self.assertEqual(wifi.device_default_ap_ssid(), wifi.DEFAULT_AP_SSID)

    def test_the_name_starts_with_the_fixed_part(self) -> None:
        self.assertTrue(wifi.device_default_ap_ssid().startswith(wifi.DEFAULT_AP_SSID))


if __name__ == "__main__":
    unittest.main()
