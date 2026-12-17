# =============================================================================
# HYDRA-UMC-OS - agent/tests/test_hold_coverage_floor.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The comparison of the coverage with its floor: the percentages of a coverage.py report and what falls under the floor."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import hold_coverage_floor as gate  # noqa: E402

REPORT = {"totals": {"covered_lines": 90, "num_statements": 100, "covered_branches": 30, "num_branches": 40}}


class HoldCoverageFloorTests(unittest.TestCase):
    def test_the_percentages_come_from_the_totals(self) -> None:
        self.assertEqual(gate.measures(REPORT), (90.0, 75.0))

    def test_an_empty_report_does_not_divide_by_zero(self) -> None:
        empty = {"totals": {"covered_lines": 0, "num_statements": 0, "covered_branches": 0, "num_branches": 0}}
        self.assertEqual(gate.measures(empty), (0.0, 0.0))

    def test_a_figure_under_its_floor_is_named(self) -> None:
        self.assertEqual(gate.below_floor(90.0, 75.0, {"lines": 90.0, "branches": 75.0}), [])
        problems = gate.below_floor(89.9, 74.0, {"lines": 90.0, "branches": 75.0})
        self.assertEqual(len(problems), 2)
        self.assertIn("lines", problems[0])
        self.assertIn("branches", problems[1])

    def test_the_command_line_fails_under_the_floor_and_passes_on_it(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "coverage.json"
            report.write_text(json.dumps(REPORT), encoding="utf-8")
            floor = Path(folder) / "floor.json"
            floor.write_text(json.dumps({"lines": 90, "branches": 75}), encoding="utf-8")
            self.assertEqual(gate.main(["x", str(report), str(floor)]), 0)
            floor.write_text(json.dumps({"lines": 91, "branches": 75}), encoding="utf-8")
            self.assertEqual(gate.main(["x", str(report), str(floor)]), 1)
            self.assertEqual(gate.main(["x"]), 2)


if __name__ == "__main__":
    unittest.main()
