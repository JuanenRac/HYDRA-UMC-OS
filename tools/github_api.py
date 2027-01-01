#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/github_api.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Reading the public API of GitHub without using up its limit: each answer is kept with its ETag and asked for again with `If-None-Match`, and an optional
read-only token (a file the owner writes) is sent to api.github.com only, never to where a redirect leads. Standard library only."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

API = "https://api.github.com/"
MAX_ENTRIES = 400


def _load(cache: Path | None) -> dict[str, Any]:
    if cache is None:
        return {}
    try:
        value = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _store(cache: Path, entries: dict[str, Any]) -> None:
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        temporary = cache.with_name(cache.name + ".new")
        temporary.write_text(json.dumps(dict(list(entries.items())[-MAX_ENTRIES:])), encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, cache)
    except OSError:
        pass  # without a cache the next look only costs requests


def read_token(token_file: str | None) -> str:
    if not token_file:
        return ""
    try:
        word = Path(token_file).read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return ""
    return word if word and word.isprintable() and " " not in word else ""


def get_json(url: str, agent: str, *, cache: Path | None = None, token_file: str | None = None, timeout: int = 20) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": agent, "X-GitHub-Api-Version": "2022-11-28"})
    word = read_token(token_file) if url.startswith(API) else ""
    if word:
        request.add_unredirected_header("Authorization", "Bearer " + word)
    entries = _load(cache)
    known = entries.get(url)
    if isinstance(known, dict) and known.get("etag") and "data" in known:
        request.add_header("If-None-Match", str(known["etag"]))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec - https://api.github.com only (the callers build the address)
            data = json.loads(response.read().decode("utf-8"))
            etag = response.headers.get("ETag") if response.headers else None
    except urllib.error.HTTPError as problem:
        if problem.code == 304 and isinstance(known, dict) and "data" in known:
            problem.close()
            return known["data"]
        raise
    if cache is not None and etag:
        entries.pop(url, None)
        entries[url] = {"etag": etag, "data": data}
        _store(cache, entries)
    return data
