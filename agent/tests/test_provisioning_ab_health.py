# =============================================================================
# HYDRA-UMC-OS - agent/tests/test_provisioning_ab_health.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The judge of a two-slot trial (provisioning/ab_health.py) with a pretend service manager and a pretend health probe: which services are asked, what makes a
unit well or not, the route registry, the slot that booted and the two commands. Nothing here starts a service, opens a socket or needs root."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "provisioning"))

import ab_health  # noqa: E402
import ab_slots  # noqa: E402

LISTING = "hydra-umc-server.service enabled\nhydra-umc-twin.service enabled\nhydra-umc-ab-health.service enabled\nhydra-umc-wifi@x.service enabled\nother.service enabled\n"
FAILED = "● hydra-umc-broken.service loaded failed failed Broken\n"


def shown(kind: str = "simple", state: str = "active", result: str = "success", since: str = "1000000") -> str:
    return f"Type={kind}\nActiveState={state}\nResult={result}\nActiveEnterTimestampMonotonic={since}\n"


def runner_with(units: dict[str, str]):
    def run(arguments: list[str]) -> str:
        if arguments[0] == "list-unit-files":
            return LISTING
        if arguments[0] == "list-units":
            return FAILED
        if arguments[0] == "show":
            if units.get(arguments[1]) == "unaskable":
                raise ab_health.HealthError("systemctl show answered 1")
            return units[arguments[1]]
        raise AssertionError(arguments)

    return run


def report_for(units: dict[str, str], routes: dict[str, str], status, uptime: float | None = 1000.0, stable: float = 30.0) -> dict[str, str]:
    return ab_health.check_services(routes, uptime, stable_seconds=stable, runner=runner_with(units), probe=lambda route: status)


ALL_OK = {"hydra-umc-server.service": shown(), "hydra-umc-twin.service": shown(), "hydra-umc-broken.service": shown()}


class CheckServicesTests(unittest.TestCase):
    def test_the_units_asked_are_the_enabled_and_the_failed_ones_without_its_own_unit_or_templates(self) -> None:
        report = report_for(ALL_OK, {}, 200)
        self.assertEqual(sorted(report), ["hydra-umc-broken.service", "hydra-umc-server.service", "hydra-umc-twin.service"])
        self.assertTrue(ab_health.all_well(report))

    def test_a_unit_that_is_not_active_is_not_well(self) -> None:
        units = dict(ALL_OK, **{"hydra-umc-twin.service": shown(state="failed")})
        report = report_for(units, {}, 200)
        self.assertEqual(report["hydra-umc-twin.service"], "the unit is failed")
        self.assertFalse(ab_health.all_well(report))

    def test_a_one_shot_unit_that_ended_with_success_is_well_and_one_that_failed_is_not(self) -> None:
        units = dict(ALL_OK, **{"hydra-umc-twin.service": shown(kind="oneshot", state="inactive")})
        self.assertEqual(report_for(units, {}, 200)["hydra-umc-twin.service"], "ok")
        units = dict(ALL_OK, **{"hydra-umc-twin.service": shown(kind="oneshot", state="inactive", result="exit-code")})
        self.assertEqual(report_for(units, {}, 200)["hydra-umc-twin.service"], "the unit is inactive")

    def test_a_unit_that_has_not_been_up_long_enough_is_not_well(self) -> None:
        recent = dict(ALL_OK, **{"hydra-umc-twin.service": shown(since="990000000")})
        self.assertEqual(report_for(recent, {}, 200, uptime=1000.0)["hydra-umc-twin.service"], "the unit has not been up long enough")
        self.assertEqual(report_for(ALL_OK, {}, 200, uptime=None)["hydra-umc-twin.service"], "the unit has not been up long enough")
        no_stamp = dict(ALL_OK, **{"hydra-umc-twin.service": shown(since="")})
        self.assertEqual(report_for(no_stamp, {}, 200)["hydra-umc-twin.service"], "the unit has not been up long enough")

    def test_no_stability_wait_accepts_a_young_unit(self) -> None:
        recent = dict(ALL_OK, **{"hydra-umc-twin.service": shown(since="999999000")})
        self.assertEqual(report_for(recent, {}, 200, stable=0)["hydra-umc-twin.service"], "ok")

    def test_the_health_route_decides_when_the_registry_has_one(self) -> None:
        routes = {"hydra-umc-server.service": "8080/health"}
        self.assertEqual(report_for(ALL_OK, routes, 200)["hydra-umc-server.service"], "ok")
        self.assertEqual(report_for(ALL_OK, routes, 401)["hydra-umc-server.service"], "ok")
        self.assertEqual(report_for(ALL_OK, routes, 403)["hydra-umc-server.service"], "ok")
        self.assertEqual(report_for(ALL_OK, routes, 500)["hydra-umc-server.service"], "the health route answers 500")
        self.assertEqual(report_for(ALL_OK, routes, 404)["hydra-umc-server.service"], "the health route answers 404")
        self.assertEqual(report_for(ALL_OK, routes, None)["hydra-umc-server.service"], "the health route does not answer")
        self.assertEqual(report_for(ALL_OK, routes, 200)["hydra-umc-twin.service"], "ok")

    def test_a_unit_that_cannot_be_asked_is_named_and_the_others_go_on(self) -> None:
        units = dict(ALL_OK, **{"hydra-umc-twin.service": "unaskable"})
        report = report_for(units, {}, 200)
        self.assertEqual(report["hydra-umc-twin.service"], "systemctl show answered 1")
        self.assertEqual(report["hydra-umc-server.service"], "ok")

    def test_a_system_with_no_service_at_all_is_not_well(self) -> None:
        self.assertFalse(ab_health.all_well({}))
        self.assertFalse(ab_health.all_well({"a": "ok", "b": "the unit is failed"}))


class RoutesAndBootTests(unittest.TestCase):
    def test_the_routes_come_from_the_registry_for_services_with_a_port_and_a_route(self) -> None:
        text = """services:
  - name: server
    systemd_unit: hydra-umc-server.service
    port: 8080
    health_path: /health
  - name: no-route
    systemd_unit: hydra-umc-no-route.service
    port: 9000
  - name: odd
    systemd_unit: not-a-service
    port: 9001
    health_path: /health
  # a comment: with a colon
  - name: twin
    systemd_unit: hydra-umc-twin.service
    port: 9100
    health_path: /ready
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ports.yaml"
            path.write_text(text, encoding="utf-8")
            self.assertEqual(ab_health.health_routes(path), {"hydra-umc-server.service": "8080/health", "hydra-umc-twin.service": "9100/ready"})

    def test_the_slot_that_booted_is_read_from_the_partition_number(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            partition = Path(folder) / "partition"
            partition.write_bytes((2).to_bytes(4, "big"))
            self.assertEqual(ab_health.booted_slot(partition), "A")
            partition.write_bytes((3).to_bytes(4, "big"))
            self.assertEqual(ab_health.booted_slot(partition), "B")
            partition.write_bytes((7).to_bytes(4, "big"))
            with self.assertRaises(ab_health.HealthError):
                ab_health.booted_slot(partition)
            partition.write_bytes(b"\x00\x01")
            with self.assertRaises(ab_health.HealthError):
                ab_health.booted_slot(partition)
            with self.assertRaises(ab_health.HealthError):
                ab_health.booted_slot(Path(folder) / "missing")


class SystemCallsTests(unittest.TestCase):
    def test_systemctl_output_is_returned_and_a_failure_is_a_health_error(self) -> None:
        with mock.patch.object(ab_health.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="fine")):
            self.assertEqual(ab_health.run_systemctl(["show", "x"]), "fine")
        with mock.patch.object(ab_health.subprocess, "run", return_value=mock.Mock(returncode=3, stdout="")):
            with self.assertRaises(ab_health.HealthError):
                ab_health.run_systemctl(["show", "x"])
        with mock.patch.object(ab_health.subprocess, "run", side_effect=FileNotFoundError("no systemctl")):
            with self.assertRaises(ab_health.HealthError):
                ab_health.run_systemctl(["show", "x"])

    def test_the_probe_reports_a_status_and_falls_back_to_https(self) -> None:
        answer = mock.MagicMock()
        answer.__enter__.return_value.status = 204
        with mock.patch.object(ab_health.urllib.request, "urlopen", return_value=answer):
            self.assertEqual(ab_health.http_status("8080/health"), 204)
        error = urllib.error.HTTPError("u", 401, "no", None, None)  # type: ignore[arg-type]
        with mock.patch.object(ab_health.urllib.request, "urlopen", side_effect=error):
            self.assertEqual(ab_health.http_status("8080/health"), 401)
        schemes: list[str] = []

        def second_scheme(url: str, **kwargs):
            schemes.append(url.split(":", 1)[0])
            if url.startswith("http:"):
                raise OSError("refused")
            return answer

        with mock.patch.object(ab_health.urllib.request, "urlopen", side_effect=second_scheme):
            self.assertEqual(ab_health.http_status("8080/health"), 204)
        self.assertEqual(schemes, ["http", "https"])
        with mock.patch.object(ab_health.urllib.request, "urlopen", side_effect=OSError("refused")):
            self.assertIsNone(ab_health.http_status("8080/health"))


class CommandTests(unittest.TestCase):
    def run_main(self, arguments: list[str], units: dict[str, str], status: int | None = 200) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ab_health.main(arguments, runner=runner_with(units), probe=lambda route: status)
        return code, out.getvalue(), err.getvalue()

    def test_check_prints_the_health_and_exits_by_it(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            ports = Path(folder) / "ports.yaml"
            ports.write_text("services:\n", encoding="utf-8")
            with mock.patch.object(ab_slots, "_uptime", return_value=5000.0):
                code, out, _ = self.run_main(["check", "--ports", str(ports)], ALL_OK)
                self.assertEqual(code, 0)
                self.assertTrue(json.loads(out)["healthy"])
                bad = dict(ALL_OK, **{"hydra-umc-twin.service": shown(state="failed")})
                code, out, _ = self.run_main(["check", "--ports", str(ports)], bad)
                self.assertEqual(code, 1)
                self.assertFalse(json.loads(out)["healthy"])

    def test_check_with_a_registry_that_cannot_be_read_is_not_healthy(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            code, out, _ = self.run_main(["check", "--ports", str(Path(folder) / "missing.yaml")], ALL_OK)
            self.assertEqual(code, 1)
            self.assertIn("error", json.loads(out)["services"])

    def test_evaluate_with_no_open_trial_changes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            ports = Path(folder) / "ports.yaml"
            ports.write_text("services:\n", encoding="utf-8")
            code, out, _ = self.run_main(
                ["evaluate", "--backend", "sim", "--dir", str(Path(folder) / "boot"), "--state", str(Path(folder) / "state.json"), "--ports", str(ports)], ALL_OK
            )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out), {"unchanged": True, "trial": None})


if __name__ == "__main__":
    unittest.main()
