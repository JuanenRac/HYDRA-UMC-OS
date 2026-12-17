#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/hold_coverage_floor.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Fail when the coverage of the tests is under the floor of docs/coverage_threshold.json.

    python tools/hold_coverage_floor.py coverage.json docs/coverage_threshold.json

The first file is the JSON report of coverage.py (`coverage json`, with branch counts); the second one holds a floor in percent for "lines" and for "branches".
"""
from __future__ import annotations

import json
import sys


def measures(report: dict) -> tuple[float, float]:
    """The percentage of lines and of branches that a coverage.py JSON report says were executed."""
    totals = report["totals"]
    lines = 100 * totals["covered_lines"] / max(1, totals["num_statements"])
    branches = 100 * totals["covered_branches"] / max(1, totals["num_branches"])
    return lines, branches


def below_floor(lines: float, branches: float, floor: dict) -> list[str]:
    """What is under the floor, one sentence each (empty when the floor holds)."""
    problems = []
    if lines < floor["lines"]:
        problems.append(f"lines {lines:.2f} % is under the floor of {floor['lines']} %")
    if branches < floor["branches"]:
        problems.append(f"branches {branches:.2f} % is under the floor of {floor['branches']} %")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: hold_coverage_floor.py <coverage.json> <coverage_threshold.json>", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as handle:
        report = json.load(handle)
    with open(argv[2], encoding="utf-8") as handle:
        floor = json.load(handle)
    lines, branches = measures(report)
    print(f"lines {lines:.2f} % (floor {floor['lines']}), branches {branches:.2f} % (floor {floor['branches']})")
    problems = below_floor(lines, branches, floor)
    for problem in problems:
        print(f"COVERAGE=FAIL {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
