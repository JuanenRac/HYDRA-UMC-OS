#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/verify_github_api.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""The kept answers of GitHub: a second look sends the ETag and a 304 gives back what was said; the token goes only to the API, as a header a redirect loses."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("github_api", HERE / "github_api.py")
assert _spec and _spec.loader
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

URL = "https://api.github.com/repos/JuanenRac/HYDRA-UMC-OS/releases/latest"


class Answer(io.BytesIO):
    def __init__(self, body: dict, etag: str) -> None:
        super().__init__(json.dumps(body).encode("utf-8"))
        self.headers = {"ETag": etag}


class GithubApiTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.cache = self.work / "cache.json"

    def test_a_second_look_sends_the_etag_and_a_304_gives_what_was_kept(self) -> None:
        sent: list = []

        def first(request, timeout):
            sent.append(request)
            return Answer({"tag_name": "v1.0.0"}, '"abc"')

        def second(request, timeout):
            sent.append(request)
            raise urllib.error.HTTPError(URL, 304, "Not Modified", Message(), None)

        with mock.patch("urllib.request.urlopen", first):
            self.assertEqual(api.get_json(URL, "test", cache=self.cache), {"tag_name": "v1.0.0"})
        with mock.patch("urllib.request.urlopen", second):
            self.assertEqual(api.get_json(URL, "test", cache=self.cache), {"tag_name": "v1.0.0"})
        self.assertIsNone(sent[0].get_header("If-none-match"))
        self.assertEqual(sent[1].get_header("If-none-match"), '"abc"')

    def test_the_token_goes_to_the_api_only_and_not_after_a_redirect(self) -> None:
        token_file = self.work / "token"
        token_file.write_text("sample-read-word\n", encoding="ascii")
        sent: list = []

        def answer(request, timeout):
            sent.append(request)
            return Answer({}, "")

        with mock.patch("urllib.request.urlopen", answer):
            api.get_json(URL, "test", token_file=str(token_file))
            api.get_json("https://example.org/x", "test", token_file=str(token_file))
        self.assertEqual(sent[0].unredirected_hdrs.get("Authorization"), "Bearer sample-read-word")
        self.assertNotIn("Authorization", sent[0].headers)
        self.assertFalse(sent[1].has_header("Authorization"))


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    print(f"GITHUB_API_VERIFY={'PASS' if result.wasSuccessful() else 'FAIL'} tests={result.testsRun}")
    sys.exit(0 if result.wasSuccessful() else 1)
