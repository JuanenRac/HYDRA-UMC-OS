#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/apk_info.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""What an Android APK says it is: its package, its version, whether it is the app of a watch and whether it carries a signature block of the v2 or v3 scheme.

    python tools/apk_info.py app.apk

Used when an update bundle is made (tools/update_bundle.py --app), so that a wrong file, a debug build left unsigned or the app of something else is not put in it.
The signature itself is not verified here: Android does that when it installs. Standard library only.
"""
from __future__ import annotations

import json
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

MAX_MANIFEST_BYTES = 4 * 1024 * 1024
NAME, VERSION_CODE, VERSION_NAME, REQUIRED = 0x01010003, 0x0101021B, 0x0101021C, 0x0101028E


class ApkRefused(Exception):
    pass


def _strings(chunk: bytes) -> list[str]:
    count, _styles, flags, start = struct.unpack_from("<IIII", chunk, 8)
    header = struct.unpack_from("<H", chunk, 2)[0]
    if count > 100_000:
        raise ApkRefused("the manifest holds too many texts")
    found = []
    for index in range(count):
        at = start + struct.unpack_from("<I", chunk, header + 4 * index)[0]
        if flags & 0x100:
            at += 2 if chunk[at] & 0x80 else 1
            length = chunk[at]
            at += 1
            if length & 0x80:
                length = ((length & 0x7F) << 8) | chunk[at]
                at += 1
            found.append(chunk[at:at + length].decode("utf-8", "replace"))
        else:
            length = struct.unpack_from("<H", chunk, at)[0]
            at += 2
            if length & 0x8000:
                length = ((length & 0x7FFF) << 16) + struct.unpack_from("<H", chunk, at)[0]
                at += 2
            found.append(chunk[at:at + 2 * length].decode("utf-16-le", "replace"))
    return found


def parse_manifest(xml: bytes) -> dict[str, Any]:
    """`package`, `versionName`, `versionCode` and `watch` from the binary AndroidManifest.xml of a built app."""
    if len(xml) < 8 or struct.unpack_from("<H", xml, 0)[0] != 0x0003:
        raise ApkRefused("the manifest is not the binary one of a built app")
    strings: list[str] = []
    ids: tuple[int, ...] = ()
    found: dict[str, Any] = {"package": "", "versionName": "", "versionCode": 0, "watch": False}
    at, depth = struct.unpack_from("<H", xml, 2)[0], 0
    while at + 8 <= len(xml):
        kind, header, size = struct.unpack_from("<HHI", xml, at)
        if size < 8 or at + size > len(xml):
            raise ApkRefused("the manifest is damaged")
        chunk = xml[at:at + size]
        at += size
        if kind == 0x0001:
            strings = _strings(chunk)
        elif kind == 0x0180:
            ids = struct.unpack_from(f"<{(size - 8) // 4}I", chunk, 8)
        elif kind == 0x0103:
            depth -= 1
        elif kind == 0x0102:
            depth += 1
            element = strings[struct.unpack_from("<I", chunk, header + 4)[0]]
            start, stride, count = struct.unpack_from("<HHH", chunk, header + 8)
            attributes = []
            for index in range(count):
                _space, name, raw, _size, _zero, data_type, data = struct.unpack_from("<IIiHBBI", chunk, header + start + index * stride)
                text = strings[raw] if raw >= 0 else strings[data] if data_type == 0x03 else None
                attributes.append((ids[name] if name < len(ids) else 0, strings[name], text, data_type, data))
            by_id = {a[0]: a for a in attributes if a[0]}
            if element == "manifest" and depth == 1:
                found["package"] = next((a[2] for a in attributes if not a[0] and a[1] == "package"), "") or ""
                code = by_id.get(VERSION_CODE)
                found["versionCode"] = code[4] if code and 0x10 <= code[3] <= 0x1F else 0
                found["versionName"] = (by_id.get(VERSION_NAME) or (0, "", ""))[2] or ""
            elif element == "uses-feature" and depth == 2 and (by_id.get(NAME) or (0, "", ""))[2] == "android.hardware.type.watch":
                required = by_id.get(REQUIRED)
                found["watch"] = required is None or required[4] != 0
    if not found["package"] or not found["versionName"] or found["versionCode"] < 1:
        raise ApkRefused("the manifest does not say its package and version")
    return found


def _signature_block(data: bytes) -> bool:
    """Whether the block before the directory of the zip holds a v2 or v3 signature."""
    end = data.rfind(b"PK\x05\x06")
    if end < 0:
        return False
    directory = struct.unpack_from("<I", data, end + 16)[0]
    if directory < 32 or data[directory - 16:directory] != b"APK Sig Block 42":
        return False
    size = struct.unpack_from("<Q", data, directory - 24)[0]
    at, stop = directory - size, directory - 24
    while 0 <= at and at + 12 <= stop:
        length, ident = struct.unpack_from("<QI", data, at)
        if ident in (0x7109871A, 0xF05368C0):
            return True
        if length < 4:
            return False
        at += 8 + length
    return False


def read_apk(path: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = [i for i in archive.infolist() if i.filename == "AndroidManifest.xml"]
            if len(entries) != 1 or entries[0].file_size > MAX_MANIFEST_BYTES:
                raise ApkRefused("the file does not hold one AndroidManifest.xml")
            found = parse_manifest(archive.read(entries[0]))
        if not _signature_block(path.read_bytes()):
            raise ApkRefused("the file has no signature of the v2 or v3 scheme")
    except (OSError, zipfile.BadZipFile, struct.error, IndexError, ValueError) as error:
        raise ApkRefused(f"the file is not a signed APK: {error}") from error
    return found


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("usage: apk_info.py FILE.apk", file=sys.stderr)
        return 64
    try:
        print(json.dumps(read_apk(Path(arguments[0]))))
    except ApkRefused as error:
        print(f"APK=REFUSED {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
