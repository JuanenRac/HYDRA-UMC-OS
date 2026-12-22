# =============================================================================
# HYDRA-UMC-OS - agent/tests/test_provisioning_cm5_scripts.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The read-only CM5 preflight (provisioning/preflight_cm5.py) and the list of the projects that target the CM5 (provisioning/inventory_cm5_projects.py), each branch on a
temporary folder or with a stand-in for the updater package. Nothing here touches the machine."""
from __future__ import annotations

import importlib.util
import io
import json
import runpy
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
PROVISIONING = ROOT / "provisioning"


def load_preflight():
    spec = importlib.util.spec_from_file_location("preflight_cm5_under_test", PROVISIONING / "preflight_cm5.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


preflight = load_preflight()


class PreflightHelperTests(unittest.TestCase):
    def test_fail_prints_to_stderr_and_exits_one(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            preflight.fail("nothing works")
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("CM5_PREFLIGHT=FAIL nothing works", err.getvalue())

    def test_run_check_reports_the_last_line_without_its_own_prefix(self) -> None:
        out = io.StringIO()
        script = "print('noise'); print('LABEL=PASS the summary')"
        with redirect_stdout(out):
            preflight.run_check("LABEL", [sys.executable, "-c", script])
        self.assertEqual(out.getvalue().strip(), "LABEL=PASS the summary")

    def test_run_check_with_no_output_says_pass(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            preflight.run_check("QUIET", [sys.executable, "-c", "pass"])
        self.assertEqual(out.getvalue().strip(), "QUIET=PASS PASS")

    def test_run_check_failure_uses_stderr_then_stdout_then_the_exit_code(self) -> None:
        cases = {
            "import sys; sys.stderr.write('from stderr'); sys.exit(3)": "from stderr",
            "import sys; print('from stdout'); sys.exit(3)": "from stdout",
            "import sys; sys.exit(3)": "exit code 3",
        }
        for script, expected in cases.items():
            err = io.StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit):
                preflight.run_check("BAD", [sys.executable, "-c", script])
            self.assertIn(f"BAD: {expected}", err.getvalue())

    def test_import_agent_loads_the_local_agent_and_reports_a_missing_one(self) -> None:
        sys.path.insert(0, str(preflight.AGENT_SOURCE))
        self.assertTrue(hasattr(preflight.import_agent(), "load_config"))
        err = io.StringIO()
        with mock.patch.object(preflight.importlib, "import_module", side_effect=ImportError("absent")), redirect_stderr(err), self.assertRaises(SystemExit):
            preflight.import_agent()
        self.assertIn("cannot load local HYDRA-UMC-OS agent: absent", err.getvalue())


class IdentityTests(unittest.TestCase):
    def test_the_example_identity_is_the_reviewed_one(self) -> None:
        identity = preflight.load_identity(preflight.DEFAULT_IDENTITY)
        self.assertEqual(identity["hostname"], "hydra-umc-test")

    def test_a_missing_broken_or_different_identity_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            broken = Path(tmp) / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            other = Path(tmp) / "other.json"
            other.write_text(json.dumps({"display_name": "X"}), encoding="utf-8")
            for path, expected in ((missing, "is invalid"), (broken, "is invalid"), (other, "does not match")):
                err = io.StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit):
                    preflight.load_identity(path)
                self.assertIn(expected, err.getvalue())


class EnvSecretsTests(unittest.TestCase):
    def test_a_folder_that_does_not_exist_is_skipped(self) -> None:
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(out):
            preflight.check_env_secrets(Path(tmp) / "absent")
        self.assertIn("ENV_SECRETS=SKIPPED", out.getvalue())

    def test_a_folder_of_clean_env_files_passes_and_counts_them(self) -> None:
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.env").write_text("LOG_LEVEL=info\n", encoding="utf-8")
            (Path(tmp) / "b.env").write_text("# nothing\n", encoding="utf-8")
            with redirect_stdout(out):
                preflight.check_env_secrets(Path(tmp))
        self.assertIn("ENV_SECRETS=PASS files=2", out.getvalue())

    def test_an_example_secret_is_a_failure_that_names_the_file(self) -> None:
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "server.env").write_text("SESSION_SECRET=SET_LOCALLY_TO_A_LONG_RANDOM_VALUE\n", encoding="utf-8")
            with redirect_stderr(err), self.assertRaises(SystemExit):
                preflight.check_env_secrets(Path(tmp))
        self.assertIn("example or weak secrets", err.getvalue())
        self.assertIn("server.env: SESSION_SECRET", err.getvalue())

    def test_an_unreadable_file_is_a_failure(self) -> None:
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.env").write_text("X=1\n", encoding="utf-8")
            with mock.patch.object(Path, "read_text", side_effect=OSError("denied")), redirect_stderr(err), self.assertRaises(SystemExit):
                preflight.check_env_secrets(Path(tmp))
        self.assertIn("cannot read", err.getvalue())

    def test_a_generate_secrets_module_that_cannot_be_loaded_is_a_failure(self) -> None:
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(preflight.importlib.util, "spec_from_file_location", return_value=None), redirect_stderr(err), self.assertRaises(SystemExit):
            preflight.check_env_secrets(Path(tmp))
        self.assertIn("cannot load provisioning/generate_secrets.py", err.getvalue())


class ServerContractTests(unittest.TestCase):
    def build_server(self, root: Path, user: str = "hydra-umc-server", group: str | None = None, with_sources: bool = True) -> None:
        (root / "systemd").mkdir(parents=True)
        (root / "systemd" / "hydra-umc-server.service").write_text(f"[Service]\nUser={user}\nGroup={group or user}\n", encoding="utf-8")
        if with_sources:
            (root / "dist").mkdir()
            (root / "public").mkdir()
            (root / "package.json").write_text("{}", encoding="utf-8")
            (root / "package-lock.json").write_text("{}", encoding="utf-8")

    INSTALLER = 'SERVER_USER="hydra-umc-server"\n'

    def check(self, root: Path, installer: str | None = None) -> tuple[str, str]:
        """Runs the contract with the installer text given (the check looks for a SERVER_USER line), whatever the installer of this checkout says."""
        real = Path.read_text
        text = self.INSTALLER if installer is None else installer

        def fake(path, *args, **kwargs):
            return text if path.name == "install_server.sh" else real(path, *args, **kwargs)

        out, err = io.StringIO(), io.StringIO()
        try:
            with mock.patch.object(Path, "read_text", fake), redirect_stdout(out), redirect_stderr(err):
                preflight.validate_server_contract(root)
        except SystemExit:
            pass
        return out.getvalue(), err.getvalue()

    def test_a_complete_matching_checkout_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.build_server(Path(tmp) / "server")
            out, err = self.check(Path(tmp) / "server")
        self.assertIn("SERVER_DEPLOYMENT_CONTRACT=PASS", out)
        self.assertEqual(err, "")

    def test_a_missing_checkout_is_a_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, err = self.check(Path(tmp) / "none")
        self.assertIn("cannot read HYDRA-UMC-SERVER deployment files", err)

    def test_a_wrong_user_or_group_is_a_failure(self) -> None:
        for user, group, key in (("root", None, "User"), ("hydra-umc-server", "root", "Group")):
            with tempfile.TemporaryDirectory() as tmp:
                self.build_server(Path(tmp) / "server", user=user, group=group)
                _, err = self.check(Path(tmp) / "server")
            self.assertIn(f"systemd {key} must be hydra-umc-server", err)

    def test_a_unit_without_a_user_line_is_a_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "server"
            self.build_server(root)
            (root / "systemd" / "hydra-umc-server.service").write_text("[Service]\n", encoding="utf-8")
            _, err = self.check(root)
        self.assertIn("systemd User must be", err)

    def test_an_installer_that_disagrees_is_a_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.build_server(Path(tmp) / "server")
            _, err = self.check(Path(tmp) / "server", installer='SERVER_USER="other"\n')
        self.assertIn("identity disagree", err)

    def test_an_incomplete_install_source_names_what_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.build_server(Path(tmp) / "server", with_sources=False)
            _, err = self.check(Path(tmp) / "server")
        self.assertIn("install source is incomplete: dist, public, package.json, package-lock.json", err)


class PreflightMainTests(unittest.TestCase):
    def run_main(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = preflight.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_a_base_run_with_the_sdk_skipped_reports_every_step(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(preflight, "run_check") as checked, mock.patch.object(preflight, "validate_server_contract") as server:
            code, out, _ = self.run_main(["--skip-sdk", "--env-dir", str(Path(tmp) / "absent")])
        self.assertEqual(code, 0)
        self.assertIn("CONFIG_PROFILE=PASS", out)
        self.assertIn("SDK_OS_CONTRACT=SKIPPED", out)
        self.assertIn("ENV_SECRETS=SKIPPED", out)
        self.assertIn("CM5_PREFLIGHT=PASS profile=base changes=none", out)
        self.assertEqual([call.args[0] for call in checked.call_args_list], ["AGENT_DEPLOYMENT_CONTRACT"])
        server.assert_not_called()

    def test_a_control_run_checks_the_sdk_and_the_server(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(preflight, "run_check") as checked, mock.patch.object(preflight, "validate_server_contract") as server:
            code, out, _ = self.run_main(["--profile", str(ROOT / "config" / "profiles" / "control.json"), "--env-dir", str(Path(tmp) / "absent"), "--sdk-root", str(Path(tmp) / "sdk"), "--server-root", str(Path(tmp) / "srv")])
        self.assertEqual(code, 0)
        self.assertIn("profile=control", out)
        self.assertEqual([call.args[0] for call in checked.call_args_list], ["AGENT_DEPLOYMENT_CONTRACT", "SDK_OS_CONTRACT"])
        server.assert_called_once()


class InventoryTests(unittest.TestCase):
    def run_script(self, projects: list, errors: list) -> tuple[str, str]:
        package = types.ModuleType("hydra_umc_updater")
        detect = types.ModuleType("hydra_umc_updater.detect")
        detect.discover_workspace = lambda root: types.SimpleNamespace(errors=errors, projects=projects)
        package.detect = detect
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(sys.modules, {"hydra_umc_updater": package, "hydra_umc_updater.detect": detect}), redirect_stdout(out), redirect_stderr(err):
            runpy.run_path(str(PROVISIONING / "inventory_cm5_projects.py"), run_name="inventory_under_test")
        return out.getvalue(), err.getvalue()

    @staticmethod
    def status(name: str, deploy: str, role: str = "service", tech: tuple[str, ...] = ("python",)):
        return types.SimpleNamespace(entry=types.SimpleNamespace(name=name, deploy=deploy, role=role, tech=list(tech)))

    def test_only_the_projects_that_deploy_to_the_cm5_are_listed(self) -> None:
        projects = [self.status("HYDRA-UMC-OS", "cm5", "platform", ("python", "bash")), self.status("HYDRA-UMC-ANDROID", "phone"), self.status("HYDRA-UMC-SERVER", "cm5", "server", ("typescript",))]
        out, err = self.run_script(projects, [])
        self.assertEqual(out.splitlines(), ["HYDRA-UMC-OS\tplatform\tpython, bash", "HYDRA-UMC-SERVER\tserver\ttypescript"])
        self.assertEqual(err, "")

    def test_discovery_errors_are_warnings_on_stderr(self) -> None:
        out, err = self.run_script([], ["bad manifest in X"])
        self.assertEqual(out, "")
        self.assertEqual(err.strip(), "warning: bad manifest in X")


if __name__ == "__main__":
    unittest.main()
