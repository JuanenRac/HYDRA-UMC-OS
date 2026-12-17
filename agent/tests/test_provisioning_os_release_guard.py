# =============================================================================
# HYDRA-UMC-OS - agent/tests/test_provisioning_os_release_guard.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The check of the release of the system before an installer changes anything (provisioning/os_release_guard.py): how an os-release file is read, which
releases are supported, and what each mode does with an unsupported or unreadable one."""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "provisioning"))

import os_release_guard as guard  # noqa: E402

TRIXIE = 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nID=debian\nVERSION_CODENAME=trixie\n'
BOOKWORM = "ID=debian\nVERSION_CODENAME=bookworm\n"
UBUNTU = "ID=ubuntu\nVERSION_CODENAME=noble\n"


def run(arguments: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = guard.main(arguments)
    return code, out.getvalue(), err.getvalue()


class ReadingTests(unittest.TestCase):
    def test_comments_blank_lines_and_quotes_are_handled(self) -> None:
        values = guard.parse_os_release("# a comment\n\nID='debian'\nNAME=\"Debian GNU/Linux\"\nnot a pair\nVERSION_CODENAME = trixie \n")
        self.assertEqual(values, {"ID": "debian", "NAME": "Debian GNU/Linux", "VERSION_CODENAME": "trixie"})

    def test_debian_and_raspbian_of_a_supported_release_pass(self) -> None:
        self.assertEqual(guard.check(TRIXIE), (True, "this system is debian trixie"))
        self.assertTrue(guard.check("ID=raspbian\nVERSION_CODENAME=trixie\n")[0])

    def test_another_release_another_system_or_an_empty_file_does_not(self) -> None:
        for text in (BOOKWORM, UBUNTU, ""):
            supported, message = guard.check(text)
            self.assertFalse(supported)
            self.assertIn("Debian trixie", message)
        self.assertIn("unknown unknown", guard.check("")[1])

    def test_the_list_of_supported_releases_can_be_widened(self) -> None:
        self.assertTrue(guard.check(BOOKWORM, ("trixie", "bookworm"))[0])


class CommandTests(unittest.TestCase):
    def write(self, folder: str, text: str) -> str:
        path = Path(folder) / "os-release"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_a_supported_release_passes_in_every_mode_that_looks(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, TRIXIE)
            for mode in ("warn", "enforce"):
                code, out, _ = run(["--os-release", path, "--mode", mode])
                self.assertEqual(code, 0)
                self.assertIn("OS_RELEASE_GUARD=PASS", out)

    def test_an_unsupported_release_is_a_warning_or_a_refusal_by_mode(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, BOOKWORM)
            code, _, err = run(["--os-release", path, "--mode", "warn"])
            self.assertEqual((code, "OS_RELEASE_GUARD=WARN" in err), (0, True))
            code, _, err = run(["--os-release", path, "--mode", "enforce"])
            self.assertEqual((code, "OS_RELEASE_GUARD=FAIL" in err), (3, True))
            self.assertEqual(run(["--os-release", path, "--mode", "off"]), (0, "", ""))

    def test_a_widened_list_of_releases_lets_enforce_pass(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, BOOKWORM)
            code, _, _ = run(["--os-release", path, "--mode", "enforce", "--supported", "trixie, Bookworm"])
            self.assertEqual(code, 0)
            code, _, _ = run(["--os-release", path, "--mode", "enforce", "--supported", " , "])
            self.assertEqual(code, 3)

    def test_a_file_that_cannot_be_read_warns_and_enforce_refuses(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            missing = str(Path(folder) / "missing")
            code, _, err = run(["--os-release", missing, "--mode", "warn"])
            self.assertEqual(code, 0)
            self.assertIn("cannot read", err)
            self.assertEqual(run(["--os-release", missing, "--mode", "enforce"])[0], 3)

    def test_a_mode_that_does_not_exist_is_refused_by_the_parser(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            guard.main(["--mode", "sometimes"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
