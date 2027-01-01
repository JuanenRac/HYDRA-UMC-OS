#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - provisioning/backup_stage.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""backup_stage.py SOURCE TARGET: a copy of the data folder to archive, with each SQLite database taken with the backup API (a service may be writing it)
instead of the bytes it had at that instant. A database that cannot be read that way is copied as the file it is, and said. Standard library only."""
from __future__ import annotations

import shutil
import sqlite3
import sys
from pathlib import Path

SUFFIXES = (".db", ".sqlite", ".sqlite3")
MAGIC = b"SQLite format 3\x00"
SIDECARS = ("-wal", "-shm", "-journal")


def is_database(path: Path) -> bool:
    if path.suffix not in SUFFIXES or path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as handle:
        return handle.read(len(MAGIC)) == MAGIC


def stage(source: Path, target: Path) -> int:
    databases = {p for p in source.rglob("*") if is_database(p)}
    skip = {Path(str(p) + end) for p in databases for end in SIDECARS} | databases
    shutil.copytree(source, target, symlinks=True, ignore=lambda folder, names: [n for n in names if n.endswith(".tmp") or Path(folder) / n in skip])
    damaged = 0
    for database in sorted(databases):
        copy = target / database.relative_to(source)
        origin = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
        destination = sqlite3.connect(str(copy))
        try:
            origin.backup(destination)
            failed = ""
        except sqlite3.Error as error:
            failed = str(error)
        finally:
            destination.close()
            origin.close()
        if failed:
            damaged += 1
            shutil.copy2(database, copy)
            print(f"backup_stage: {database.name} is damaged ({failed}): its file is in the archive as it is", file=sys.stderr)
        else:
            shutil.copystat(database, copy)
    return damaged


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: backup_stage.py SOURCE TARGET")
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
