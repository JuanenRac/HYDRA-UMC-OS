# =============================================================================
# HYDRA-UMC-OS - agent/tests/test_provisioning_wifi_flow.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The rest of the Wi-Fi set-up (provisioning/wifi_provision.py) with a fake NetworkManager: the AP password rules, the credentials file, the wait for the association, the join
attempt and its tracker, the web form over a real loopback socket, the serving loop and the environment switches. Nothing here needs root, nmcli or a network."""
from __future__ import annotations

import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "provisioning"))

import wifi_provision as wifi  # noqa: E402


class FakeManager:
    """A NetworkManager that records what it is asked and fails on command."""

    def __init__(self, connected: str | None = None, fail_connect: bool = False, fail_stop: bool = False, fail_start: bool = False, fail_scan: bool = False, connect_sticks: bool = True) -> None:
        self.connected = connected
        self.fail_connect, self.fail_stop, self.fail_start, self.fail_scan = fail_connect, fail_stop, fail_start, fail_scan
        self.connect_sticks = connect_sticks
        self.calls: list[tuple] = []

    def active_wifi_connection(self, ifname: str):
        self.calls.append(("active", ifname))
        return self.connected

    def start_hotspot(self, ifname: str, ssid: str, password: str) -> None:
        self.calls.append(("start", ifname, ssid, password))
        if self.fail_start:
            raise wifi.NmcliError("start refused")

    def stop_hotspot(self, ifname: str) -> None:
        self.calls.append(("stop", ifname))
        if self.fail_stop:
            raise wifi.NmcliError("stop refused")

    def connect(self, ifname: str, ssid: str, password: str) -> None:
        self.calls.append(("connect", ifname, ssid, password))
        if self.fail_connect:
            raise wifi.NmcliError("wrong password")
        if self.connect_sticks:
            self.connected = ssid

    def scan(self, ifname: str) -> list[str]:
        self.calls.append(("scan", ifname))
        if self.fail_scan:
            raise wifi.NmcliError("no radio")
        return ["HomeNet", "Cafe"]


class ApPasswordTests(unittest.TestCase):
    def test_each_unusable_password_names_its_reason(self) -> None:
        self.assertIn("no AP password", wifi.ap_password_problem(None))
        self.assertIn("no AP password", wifi.ap_password_problem(""))
        self.assertIn("publicly known", wifi.ap_password_problem(wifi.DEFAULT_AP_PASSWORD))
        self.assertIn("fewer than 12", wifi.ap_password_problem("short"))
        self.assertIsNone(wifi.ap_password_problem("a-long-enough-pass"))


class CredentialsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "state"

    def test_an_acceptable_explicit_password_is_used_and_a_code_is_made(self) -> None:
        password, code, generated = wifi.resolve_ap_credentials(self.state, "explicit-password-1")
        self.assertEqual(password, "explicit-password-1")
        self.assertRegex(code, r"^\d{8}$")
        self.assertTrue(generated)
        stored = json.loads((self.state / "credentials.json").read_text(encoding="utf-8"))
        self.assertEqual(stored, {"password": "explicit-password-1", "code": code})

    def test_a_second_call_keeps_what_the_first_wrote(self) -> None:
        first = wifi.resolve_ap_credentials(self.state)
        self.assertTrue(first[2])
        self.assertEqual(len(first[0]), 16)
        second = wifi.resolve_ap_credentials(self.state)
        self.assertEqual(second[:2], first[:2])
        self.assertFalse(second[2])

    def test_a_weak_explicit_password_is_replaced_by_a_generated_one(self) -> None:
        password, _, generated = wifi.resolve_ap_credentials(self.state, wifi.DEFAULT_AP_PASSWORD)
        self.assertNotEqual(password, wifi.DEFAULT_AP_PASSWORD)
        self.assertTrue(generated)

    def test_a_damaged_or_wrongly_shaped_file_is_replaced(self) -> None:
        self.state.mkdir(parents=True)
        path = self.state / "credentials.json"
        for text in ("not json at all", "[1, 2]", json.dumps({"password": "weak", "code": "12ab"})):
            path.write_text(text, encoding="utf-8")
            password, code, generated = wifi.resolve_ap_credentials(self.state)
            self.assertTrue(generated, text)
            self.assertEqual(wifi.ap_password_problem(password), None)
            self.assertRegex(code, r"^\d{8}$")

    def test_a_good_stored_password_survives_a_bad_stored_code(self) -> None:
        self.state.mkdir(parents=True)
        (self.state / "credentials.json").write_text(json.dumps({"password": "stored-password-ok", "code": "1"}), encoding="utf-8")
        password, code, generated = wifi.resolve_ap_credentials(self.state)
        self.assertEqual(password, "stored-password-ok")
        self.assertRegex(code, r"^\d{8}$")
        self.assertTrue(generated)


class AssociationTests(unittest.TestCase):
    def test_it_returns_true_as_soon_as_the_interface_is_connected(self) -> None:
        manager = FakeManager(connected="HomeNet")
        self.assertTrue(wifi.wait_for_association(manager, "wlan0", 10, sleep=lambda _s: self.fail("must not sleep")))

    def test_it_polls_until_the_clock_passes_the_wait(self) -> None:
        ticks = iter([0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        sleeps: list[float] = []
        manager = FakeManager()
        result = wifi.wait_for_association(manager, "wlan0", 3, sleep=sleeps.append, clock=lambda: next(ticks), poll_s=1.5)
        self.assertFalse(result)
        self.assertEqual(sleeps, [1.5, 1.5])

    def test_a_failing_nmcli_is_asked_again(self) -> None:
        answers = [wifi.NmcliError("starting"), "HomeNet"]

        class Flaky(FakeManager):
            def active_wifi_connection(self, ifname: str):
                answer = answers.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return answer

        sleeps: list[float] = []
        self.assertTrue(wifi.wait_for_association(Flaky(), "wlan0", 60, sleep=sleeps.append, clock=lambda: 0.0))
        self.assertEqual(len(sleeps), 1)


class JoinTests(unittest.TestCase):
    def test_hotspot_is_only_started_when_there_is_no_connection(self) -> None:
        connected = FakeManager(connected="HomeNet")
        self.assertFalse(wifi.ensure_hotspot_if_disconnected(connected, "wlan0", "AP", "ap-password-12"))
        self.assertNotIn("start", [call[0] for call in connected.calls])
        free = FakeManager()
        self.assertTrue(wifi.ensure_hotspot_if_disconnected(free, "wlan0", "AP", "ap-password-12"))
        self.assertIn(("start", "wlan0", "AP", "ap-password-12"), free.calls)

    def test_a_good_join_does_not_bring_the_hotspot_back(self) -> None:
        manager = FakeManager()
        result = wifi.attempt_join(manager, "wlan0", "HomeNet", "pw", "AP", "ap-password-12")
        self.assertTrue(result.ok)
        self.assertEqual([call[0] for call in manager.calls], ["stop", "connect", "active"])

    def test_a_refused_join_restarts_the_hotspot_with_the_run_credentials(self) -> None:
        manager = FakeManager(fail_connect=True, fail_stop=True)
        result = wifi.attempt_join(manager, "wlan0", "HomeNet", "pw", "MY-AP", "my-ap-password-1")
        self.assertFalse(result.ok)
        self.assertIn("wrong password", result.reason)
        self.assertIn(("start", "wlan0", "MY-AP", "my-ap-password-1"), manager.calls)

    def test_a_connect_that_does_not_stick_is_a_failure_and_a_failed_restart_is_not_raised(self) -> None:
        manager = FakeManager(connect_sticks=False, fail_start=True)
        result = wifi.attempt_join(manager, "wlan0", "HomeNet", "pw")
        self.assertFalse(result.ok)
        self.assertIn("not showing an active connection", result.reason)

    def test_the_tracker_allows_one_attempt_at_a_time(self) -> None:
        tracker = wifi.JoinTracker()
        self.assertFalse(tracker.busy())
        self.assertTrue(tracker.begin("HomeNet"))
        self.assertTrue(tracker.busy())
        self.assertFalse(tracker.begin("Other"))
        tracker.finish("HomeNet", wifi.JoinResult(False, "bad key"))
        self.assertEqual(tracker.snapshot(), {"state": "failed", "ssid": "HomeNet", "reason": "bad key"})
        self.assertTrue(tracker.begin("HomeNet"))

    def test_the_tracker_writes_the_outcome_without_a_password_and_survives_a_bad_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tracker = wifi.JoinTracker(Path(tmp))
            tracker.finish("HomeNet", wifi.JoinResult(True, ""))
            written = json.loads((Path(tmp) / wifi.LAST_JOIN_FILE).read_text(encoding="utf-8"))
            self.assertEqual(written, {"state": "joined", "ssid": "HomeNet", "reason": ""})
            blocked = Path(tmp) / "blocked"
            blocked.write_text("a file, not a folder", encoding="utf-8")
            broken = wifi.JoinTracker(blocked)
            broken.finish("HomeNet", wifi.JoinResult(False, "x"))
            self.assertEqual(broken.snapshot()["state"], "failed")


class FormTests(unittest.TestCase):
    """The web form on a real loopback socket (port chosen by the system)."""

    def start(self, manager: FakeManager, **kwargs):
        joined = [False]
        tracker = wifi.JoinTracker()
        handler = wifi.make_handler(manager, "wlan0", joined, "AP", "ap-password-12", tracker=tracker, **kwargs)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1], joined, tracker

    def request(self, port: int, method: str, path: str, body: str | None = None, headers: dict[str, str] | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, response.read().decode("utf-8")
        finally:
            conn.close()

    def post(self, port: int, **fields: str):
        from urllib.parse import urlencode

        return self.request(port, "POST", "/wifi", urlencode(fields), {"Content-Type": "application/x-www-form-urlencoded"})

    def wait_for(self, predicate) -> None:
        deadline = time.monotonic() + 10
        while not predicate() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(predicate())

    def test_get_routes(self) -> None:
        port, _, tracker = self.start(FakeManager())
        status, body = self.request(port, "GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Enter the Wi-Fi network", body)
        self.assertEqual(self.request(port, "GET", "/status")[0], 200)
        status, body = self.request(port, "GET", "/networks")
        self.assertEqual((status, json.loads(body)), (200, {"ssids": ["HomeNet", "Cafe"]}))
        self.assertEqual(self.request(port, "GET", "/nothing")[0], 404)
        tracker.begin("HomeNet")
        self.assertIn("Still trying", self.request(port, "GET", "/")[1])
        tracker.finish("HomeNet", wifi.JoinResult(False, "bad key"))
        self.assertIn("failed: bad key", self.request(port, "GET", "/")[1])

    def test_a_scan_that_fails_is_a_502(self) -> None:
        port, _, _ = self.start(FakeManager(fail_scan=True))
        status, body = self.request(port, "GET", "/networks")
        self.assertEqual(status, 502)
        self.assertIn("no radio", json.loads(body)["error"])

    def test_post_to_the_wrong_path_and_bad_lengths(self) -> None:
        port, _, _ = self.start(FakeManager())
        self.assertEqual(self.request(port, "POST", "/other", "x=1")[0], 404)
        self.assertEqual(self.request(port, "POST", "/wifi", "x" * (wifi.MAX_BODY_BYTES + 1))[0], 413)
        self.assertEqual(self.request(port, "POST", "/wifi", "", {"Content-Length": "abc"})[0], 413)

    def test_a_missing_ssid_is_a_400(self) -> None:
        port, _, _ = self.start(FakeManager())
        status, body = self.post(port, ssid="  ", password="pw")
        self.assertEqual(status, 400)
        self.assertIn("required", body)

    def test_a_good_submission_joins_in_the_background(self) -> None:
        manager = FakeManager()
        port, joined, tracker = self.start(manager)
        status, body = self.post(port, ssid="HomeNet", password="secret-pass")
        self.assertEqual(status, 202)
        self.assertNotIn("secret-pass", body)
        self.wait_for(lambda: joined[0])
        self.wait_for(lambda: tracker.snapshot()["state"] == "joined")

    def test_a_failed_join_is_kept_and_a_second_submission_while_joining_is_a_409(self) -> None:
        manager = FakeManager(fail_connect=True)
        port, joined, tracker = self.start(manager)
        self.assertTrue(tracker.begin("Busy"))
        self.assertEqual(self.post(port, ssid="HomeNet", password="pw")[0], 409)
        tracker.finish("Busy", wifi.JoinResult(False, ""))
        self.assertEqual(self.post(port, ssid="HomeNet", password="pw")[0], 202)
        self.wait_for(lambda: tracker.snapshot()["state"] == "failed")
        self.assertFalse(joined[0])

    def test_an_unexpected_error_in_the_join_still_leaves_the_joining_state(self) -> None:
        manager = FakeManager()
        port, _, tracker = self.start(manager)
        with mock.patch.object(wifi, "attempt_join", side_effect=RuntimeError("boom")):
            self.assertEqual(self.post(port, ssid="HomeNet", password="pw")[0], 202)
            self.wait_for(lambda: tracker.snapshot()["state"] == "failed")
        self.assertIn("RuntimeError", tracker.snapshot()["reason"])

    def test_the_setup_code_is_required_and_five_wrong_ones_lock_the_form(self) -> None:
        manager = FakeManager()
        port, joined, tracker = self.start(manager, setup_code="12345678")
        self.assertIn('name="code"', self.request(port, "GET", "/")[1])
        for _ in range(wifi.MAX_CODE_FAILURES):
            self.assertEqual(self.post(port, ssid="HomeNet", password="pw", code="00000000")[0], 403)
        self.assertEqual(self.post(port, ssid="HomeNet", password="pw", code="12345678")[0], 429)
        self.assertEqual(tracker.snapshot()["state"], "idle")
        self.assertFalse(joined[0])

    def test_the_right_code_is_accepted(self) -> None:
        port, joined, _ = self.start(FakeManager(), setup_code="12345678")
        self.assertEqual(self.post(port, ssid="HomeNet", password="pw", code=" 12345678 ")[0], 202)
        self.wait_for(lambda: joined[0])

    def test_the_join_delay_is_waited_before_the_attempt(self) -> None:
        port, joined, _ = self.start(FakeManager(), join_delay_s=0.05)
        with mock.patch.object(wifi.time, "sleep", wraps=time.sleep) as sleeper:
            self.assertEqual(self.post(port, ssid="HomeNet", password="pw")[0], 202)
            self.wait_for(lambda: joined[0])
        self.assertTrue(any(call.args == (0.05,) for call in sleeper.call_args_list))


class ServeUntilJoinedTests(unittest.TestCase):
    def run_serve(self, manager: FakeManager, **kwargs) -> str:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            wifi.serve_until_joined(manager, "wlan0", "AP", "ap-password-12", host="127.0.0.1", port=0, poll_interval_s=0.01, **kwargs)
        return buffer.getvalue()

    def test_a_device_that_is_already_connected_offers_nothing(self) -> None:
        manager = FakeManager(connected="HomeNet")
        self.assertIn("ALREADY_CONNECTED", self.run_serve(manager))
        self.assertNotIn("start", [call[0] for call in manager.calls])

    def test_a_window_that_passes_closes_the_setup_network(self) -> None:
        manager = FakeManager(fail_stop=True)
        output = self.run_serve(manager, window_s=0.05)
        self.assertIn("SERVING", output)
        self.assertIn("WINDOW_CLOSED", output)
        self.assertIn(("stop", "wlan0"), manager.calls)

    def test_a_join_during_the_loop_ends_it(self) -> None:
        manager = FakeManager()
        real_handler = wifi.make_handler

        def make(*args, **kwargs):
            joined = args[2]
            joined[0] = True
            return real_handler(*args, **kwargs)

        with mock.patch.object(wifi, "make_handler", side_effect=make):
            self.assertIn("JOINED", self.run_serve(manager))


class EnvironmentTests(unittest.TestCase):
    def test_associate_wait(self) -> None:
        cases = {None: wifi.DEFAULT_ASSOCIATE_WAIT_SECONDS, "0": 0.0, "12.5": 12.5, "601": wifi.DEFAULT_ASSOCIATE_WAIT_SECONDS, "-1": wifi.DEFAULT_ASSOCIATE_WAIT_SECONDS, "abc": wifi.DEFAULT_ASSOCIATE_WAIT_SECONDS}
        for raw, expected in cases.items():
            env = {} if raw is None else {"HYDRA_UMC_WIFI_ASSOCIATE_WAIT_S": raw}
            with mock.patch.dict(os.environ, env, clear=False):
                if raw is None:
                    os.environ.pop("HYDRA_UMC_WIFI_ASSOCIATE_WAIT_S", None)
                self.assertEqual(wifi._associate_wait_from_environment(), expected, raw)

    def test_window(self) -> None:
        cases = {None: float(wifi.DEFAULT_WINDOW_SECONDS), "90": 90.0, "0": float(wifi.DEFAULT_WINDOW_SECONDS), "-5": float(wifi.DEFAULT_WINDOW_SECONDS), "x": float(wifi.DEFAULT_WINDOW_SECONDS), "inf": float(wifi.DEFAULT_WINDOW_SECONDS)}
        for raw, expected in cases.items():
            with mock.patch.dict(os.environ, {}, clear=False), redirect_stdout(io.StringIO()):
                os.environ.pop("HYDRA_UMC_AP_WINDOW_S", None)
                if raw is not None:
                    os.environ["HYDRA_UMC_AP_WINDOW_S"] = raw
                self.assertEqual(wifi._window_from_environment(), expected, raw)

    def test_join_delay(self) -> None:
        cases = {None: wifi.DEFAULT_JOIN_DELAY_SECONDS, "0": 0.0, "7": 7.0, "600": wifi.DEFAULT_JOIN_DELAY_SECONDS, "-1": wifi.DEFAULT_JOIN_DELAY_SECONDS, "x": wifi.DEFAULT_JOIN_DELAY_SECONDS}
        for raw, expected in cases.items():
            with mock.patch.dict(os.environ, {}, clear=False), redirect_stdout(io.StringIO()):
                os.environ.pop("HYDRA_UMC_JOIN_DELAY_S", None)
                if raw is not None:
                    os.environ["HYDRA_UMC_JOIN_DELAY_S"] = raw
                self.assertEqual(wifi._join_delay_from_environment(), expected, raw)

    def test_default_ap_ssid_falls_back_to_the_fixed_name_when_the_identity_module_cannot_load(self) -> None:
        with mock.patch.object(wifi.importlib.util, "spec_from_file_location", return_value=None):
            self.assertEqual(wifi.device_default_ap_ssid(), wifi.DEFAULT_AP_SSID)
        with mock.patch.object(wifi.importlib.util, "spec_from_file_location", side_effect=OSError("gone")):
            self.assertEqual(wifi.device_default_ap_ssid(), wifi.DEFAULT_AP_SSID)

    def test_nmcli_available(self) -> None:
        with mock.patch.object(wifi.subprocess, "run", return_value=mock.Mock()):
            self.assertTrue(wifi._nmcli_available())
        with mock.patch.object(wifi.subprocess, "run", side_effect=FileNotFoundError("nmcli")):
            self.assertFalse(wifi._nmcli_available())


class MainTests(unittest.TestCase):
    def run_main(self, argv: list[str], env: dict[str, str] | None = None) -> tuple[int, str]:
        buffer = io.StringIO()
        with mock.patch.dict(os.environ, env or {}, clear=False), redirect_stdout(buffer):
            code = wifi.main(argv)
        return code, buffer.getvalue()

    def test_without_apply_it_only_describes(self) -> None:
        with mock.patch.object(wifi, "_nmcli_available", return_value=False), mock.patch.object(wifi.RealNetworkManager, "active_wifi_connection") as active:
            code, output = self.run_main(["--ifname", "wlan9"])
        self.assertEqual(code, 0)
        self.assertIn("[dry-run]", output)
        self.assertIn("not connected", output)
        active.assert_not_called()
        with mock.patch.object(wifi, "_nmcli_available", return_value=True), mock.patch.object(wifi.RealNetworkManager, "active_wifi_connection", return_value="HomeNet"):
            _, output = self.run_main([])
        self.assertIn("connected as HomeNet", output)

    def test_apply_with_a_known_network_offers_no_setup_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(wifi, "wait_for_association", return_value=True) as waited, mock.patch.object(wifi, "serve_until_joined") as serve:
            code, output = self.run_main(["--apply", "--state-dir", tmp, "--ap-password", wifi.DEFAULT_AP_PASSWORD], {"HYDRA_UMC_WIFI_ASSOCIATE_WAIT_S": "1"})
        self.assertEqual(code, 0)
        self.assertIn("CONNECTED", output)
        self.assertIn("publicly known default", output)
        self.assertIn("password and code are in", output)
        waited.assert_called_once()
        serve.assert_not_called()

    def test_apply_without_a_network_serves_and_print_once_shows_the_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(wifi, "wait_for_association", return_value=False), mock.patch.object(wifi, "serve_until_joined") as serve:
            code, output = self.run_main(["--apply", "--state-dir", tmp, "--print-once", "--join-delay-seconds", "-4"], {"HYDRA_UMC_WIFI_ASSOCIATE_WAIT_S": "1"})
        self.assertEqual(code, 0)
        self.assertIn("generated now; print_once is on", output)
        self.assertEqual(serve.call_args.kwargs["join_delay_s"], 0.0)
        self.assertEqual(serve.call_args.kwargs["state_dir"], Path(tmp))

    def test_a_zero_wait_skips_the_association_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(wifi, "wait_for_association") as waited, mock.patch.object(wifi, "serve_until_joined") as serve:
            self.run_main(["--apply", "--state-dir", tmp], {"HYDRA_UMC_WIFI_ASSOCIATE_WAIT_S": "0"})
        waited.assert_not_called()
        serve.assert_called_once()


if __name__ == "__main__":
    unittest.main()
