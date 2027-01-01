#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/verify_update_bundle.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Prove the update by an uploaded bundle without root, systemd or a network: real bundles signed with a throwaway key made here, opened by tools/update_bundle.py and
installed by the root helper into a temporary folder. Hostile files are built by hand. Needs a host that can make links."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import struct
import subprocess
import sys
import tarfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("package_install_bench", HERE / "verify_package_install.py")
assert spec and spec.loader
bench = importlib.util.module_from_spec(spec)
sys.modules["package_install_bench"] = bench
spec.loader.exec_module(bench)
rh, pi, pc, dr = bench.rh, bench.pi, bench.pc, bench.dr
ub = rh.bundles()
bh = rh._beside("bundle_helper")
ai = ub._load("apk_info")
COMMIT = "a" * 40


def binary_manifest(package: str, version: str, code: int, watch: bool) -> bytes:
    """The AndroidManifest.xml of a built app, with only what is read of it."""
    texts = ["versionCode", "versionName", "name", "package", "manifest", "uses-feature", package, version, "android.hardware.type.watch"]
    chunk = lambda kind, header, rest: struct.pack("<HHI", kind, header, 8 + len(rest)) + rest
    encoded = [bytes([len(t), len(t)]) + t.encode() + b"\0" for t in texts]
    offsets = [sum(len(e) for e in encoded[:i]) for i in range(len(encoded))]
    body = b"".join(encoded)
    body += b"\0" * (-len(body) % 4)
    pool = chunk(0x0001, 28, struct.pack("<IIIII", len(texts), 0, 0x100, 28 + 4 * len(texts), 0) + struct.pack(f"<{len(texts)}I", *offsets) + body)
    resources = chunk(0x0180, 8, struct.pack("<3I", 0x0101021B, 0x0101021C, 0x01010003))
    attribute = lambda name, kind, data, raw=-1: struct.pack("<IIiHBBI", 0xFFFFFFFF, texts.index(name), raw, 8, 0, kind, data)
    element = lambda name, attributes: chunk(0x0102, 16, struct.pack("<IIIIHHHHHH", 1, 0xFFFFFFFF, 0xFFFFFFFF, texts.index(name), 20, 20, len(attributes), 0, 0, 0) + b"".join(attributes))
    end = lambda name: chunk(0x0103, 16, struct.pack("<IIII", 1, 0xFFFFFFFF, 0xFFFFFFFF, texts.index(name)))
    text = lambda name, value: attribute(name, 0x03, texts.index(value), texts.index(value))
    rest = pool + resources + element("manifest", [attribute("versionCode", 0x10, code), text("versionName", version), text("package", package)])
    if watch:
        rest += element("uses-feature", [text("name", "android.hardware.type.watch")]) + end("uses-feature")
    rest += end("manifest")
    return struct.pack("<HHI", 3, 8, 8 + len(rest)) + rest


def make_apk(path: Path, version: str = "0.8.1.3", code: int = 82, watch: bool = False, package: str = "com.hydraumc.control", signed: bool = True) -> Path:
    """A zip with a manifest and, when `signed`, a signature block of the v2 scheme before its directory (nothing is really signed)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("AndroidManifest.xml", binary_manifest(package, version, code, watch))
    data = buffer.getvalue()
    if signed:
        end = data.rfind(b"PK\x05\x06")
        directory = struct.unpack_from("<I", data, end + 16)[0]
        pair = struct.pack("<QI", 8, 0x7109871A) + b"\0\0\0\0"
        size = len(pair) + 24
        block = struct.pack("<Q", size) + pair + struct.pack("<Q", size) + b"APK Sig Block 42"
        tail = bytearray(data[directory:])
        struct.pack_into("<I", tail, end - directory + 16, directory + len(block))
        data = data[:directory] + block + bytes(tail)
    path.write_bytes(data)
    return path


class BundleBase(bench.Base):
    def workspace(self) -> Path:
        return self.root / "workspace"

    def bundle(self, programs: dict[str, str], name: str = "test", seed: bytes | None = None, **package_changes) -> Path:
        """A signed bundle of these programs (component -> version)."""
        packages = []
        for component, version in programs.items():
            packages.append(self.package(component, version, **package_changes.get(component.replace("-", "_"), {})))
            repo = self.workspace() / pc.LAYOUT[component][0]
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "CHANGELOG.md").write_text(f"# Changelog\n\n## [Unreleased]\n\n## [{version}]\n- {component} now does more,\n  on two lines\n\n## [0.0.1]\n- old\n", encoding="utf-8")
        with mock.patch.object(ub, "commit_of", lambda repo, version: COMMIT):
            return ub.write_bundle(name, packages, self.workspace(), self.root / "bundles" / os.urandom(4).hex(), seed or self.seed, trust_file=self.trust)

    def public(self) -> str:
        return pc.ed25519_public_key(self.seed).hex()

    def open(self, bundle: Path, **options):
        return ub.open_bundle(bundle, self.root / "opened", self.public(), **options)

    def refused(self, bundle: Path, code: str, **options) -> None:
        with self.assertRaises(ub.BundleRefused) as caught:
            self.open(bundle, **options)
        self.assertEqual(caught.exception.code, code, caught.exception.detail)
        self.assertFalse((self.root / "opened").exists())

    def rewrite(self, bundle: Path, change) -> Path:
        """The same bundle with its members changed by `change(list of (TarInfo, bytes))`."""
        with tarfile.open(bundle, "r:") as tar:
            members = [(m, tar.extractfile(m).read()) for m in tar.getmembers()]
        members = change(members)
        target = self.root / f"changed-{os.urandom(4).hex()}.tar"
        with tarfile.open(target, "w", format=tarfile.GNU_FORMAT) as tar:
            for info, data in members:
                if info.isreg():
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
                else:
                    tar.addfile(info)
        return target


class FormatTests(BundleBase):
    def test_a_signed_bundle_opens_with_its_programs_versions_and_changes(self) -> None:
        found = self.open(self.bundle({"datalake": "0.2.7", "twin": "0.3.0"}, twin={"extra": {"package/hydra-umc-twin": "x", "package/workspace/a": "b"}}))
        self.assertEqual([(c["component"], c["version"]) for c in found["components"]], [("datalake", "0.2.7"), ("twin", "0.3.0")])
        self.assertEqual(found["components"][0]["changes"], ["datalake now does more, on two lines"])
        self.assertTrue(found["packages"]["datalake"].is_file())

    def test_a_bundle_signed_with_another_key_is_refused(self) -> None:
        other = os.urandom(32)
        mine = self.bundle({"datalake": "0.2.7"})
        with self.assertRaises(ub.BundleRefused) as caught:
            ub.open_bundle(mine, self.root / "opened", pc.ed25519_public_key(other).hex())
        self.assertEqual(caught.exception.code, "bundle_signature_invalid")
        self.assertFalse((self.root / "opened").exists())

    def test_the_maker_never_signs_with_a_key_the_device_does_not_trust(self) -> None:
        with self.assertRaises(SystemExit):
            self.bundle({"datalake": "0.2.7"}, seed=os.urandom(32))

    def test_a_missing_signature_is_refused(self) -> None:
        self.refused(self.rewrite(self.bundle({"datalake": "0.2.7"}), lambda m: [x for x in m if x[0].name != "bundle.json.sig"]), "bundle_unsigned")

    def test_a_changed_list_or_a_changed_file_is_refused(self) -> None:
        bundle = self.bundle({"datalake": "0.2.7"})
        self.refused(self.rewrite(bundle, lambda m: [(i, d.replace(b"more", b"less") if i.name == "bundle.json" else d) for i, d in m]), "bundle_signature_invalid")
        self.refused(self.rewrite(bundle, lambda m: [(i, d[:-1] + bytes([d[-1] ^ 1]) if i.name.endswith(".tgz") else d) for i, d in m]), "bundle_content_mismatch")
        self.refused(self.rewrite(bundle, lambda m: [(i, d + b"x" if i.name.endswith(".tgz") else d) for i, d in m]), "bundle_content_mismatch")
        self.refused(self.rewrite(bundle, lambda m: [x for x in m if not x[0].name.endswith(".tgz")]), "bundle_content_mismatch")

    def test_a_path_that_leaves_the_folder_a_link_or_a_stranger_is_refused_before_anything_is_written(self) -> None:
        bundle = self.bundle({"datalake": "0.2.7"})

        def add(name: str, kind: bytes = tarfile.REGTYPE, link: str = ""):
            def change(members):
                info = tarfile.TarInfo(name)
                info.type, info.linkname = kind, link
                return [*members, (info, b"x" if kind == tarfile.REGTYPE else b"")]
            return change

        for change in (add("../outside"), add("/etc/passwd"), add("packages/../../x"), add("packages/hydra-datalake-0.2.7.tgz/../x"), add("notes.txt"),
                       add("packages/hydra-x-1.0.0.tgz", tarfile.SYMTYPE, "/etc/shadow"), add("packages/hydra-x-1.0.0.tgz", tarfile.LNKTYPE, "bundle.json"),
                       add("packages", tarfile.DIRTYPE), add("bundle.json")):
            self.refused(self.rewrite(bundle, change), "bundle_bad_format")
        self.assertFalse((self.root / "outside").exists())

    def test_a_compressed_a_cut_or_a_random_file_is_refused(self) -> None:
        import gzip
        bundle = self.bundle({"datalake": "0.2.7"})
        squeezed = self.root / "squeezed.tar"
        squeezed.write_bytes(gzip.compress(bundle.read_bytes()))
        self.refused(squeezed, "bundle_bad_format")
        noise = self.root / "noise.tar"
        noise.write_bytes(os.urandom(4096))
        self.refused(noise, "bundle_bad_format")
        cut = self.root / "cut.tar"
        cut.write_bytes(bundle.read_bytes()[:1500])
        with self.assertRaises(ub.BundleRefused):
            self.open(cut)

    def test_a_file_over_the_limit_or_without_room_for_it_is_refused(self) -> None:
        bundle = self.bundle({"datalake": "0.2.7"})
        self.refused(bundle, "bundle_too_large", max_bytes=100)
        self.refused(bundle, "bundle_low_disk", reserve_bytes=1 << 62)

    def test_a_package_that_is_not_signed_inside_a_signed_bundle_is_refused(self) -> None:
        # signed list, but the signature of the package itself is not of the key: both are asked
        packages = [self.package("datalake", "0.2.7")]
        other = os.urandom(32)
        (self.root / "other.pub").write_text(pc.ed25519_public_key(other).hex() + "\n", encoding="ascii")
        pc.sign_package(packages[0], other, self.root / "other.pub")
        repo = self.workspace() / "HYDRA-UMC-DATALAKE"
        repo.mkdir(parents=True)
        with mock.patch.object(ub, "commit_of", lambda r, v: COMMIT), self.assertRaises(SystemExit):
            ub.write_bundle("x", packages, self.workspace(), self.root / "bundles", self.seed, trust_file=self.trust)
        with mock.patch.object(ub, "commit_of", lambda r, v: COMMIT), mock.patch.object(pc, "verify_package", lambda p, k=None: ("datalake", "0.2.7", "0" * 64)):
            forged = ub.write_bundle("x", packages, self.workspace(), self.root / "bundles", self.seed, trust_file=self.trust)
        self.refused(forged, "bundle_signature_invalid")

    def test_the_maker_never_writes_over_a_bundle_and_refuses_a_bad_name(self) -> None:
        packages = [self.package("datalake", "0.2.7")]
        (self.workspace() / "HYDRA-UMC-DATALAKE").mkdir(parents=True)
        with mock.patch.object(ub, "commit_of", lambda r, v: COMMIT):
            ub.write_bundle("one", packages, self.workspace(), self.root / "b", self.seed, trust_file=self.trust)
            for name in ("one", "../up", "a b", ""):
                with self.assertRaises(SystemExit):
                    ub.write_bundle(name, packages, self.workspace(), self.root / "b", self.seed, trust_file=self.trust)

    def test_make_packs_from_a_repository_with_a_key_read_from_a_file(self) -> None:
        repo = self.workspace() / "HYDRA-UMC-DATALAKE"
        package = self.package("datalake", "0.2.7")
        source = self.root / "src" / "datalake-0.2.7" / "HYDRA-UMC-DATALAKE"
        repo.parent.mkdir(parents=True)
        source.rename(repo)
        env = {**os.environ, "GIT_AUTHOR_NAME": "bench", "GIT_AUTHOR_EMAIL": "bench@example.invalid", "GIT_COMMITTER_NAME": "bench", "GIT_COMMITTER_EMAIL": "bench@example.invalid"}
        for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one", "--no-gpg-sign"]):
            subprocess.run(["git", "-C", str(repo), *command], check=True, env=env, capture_output=True)
        key = self.root / "throwaway.key"
        key.write_text(self.seed.hex() + "\n", encoding="ascii")
        made = ub.make("from-repo", self.workspace(), self.root / "made", key, ["datalake"], [], trust_file=self.trust)
        found = self.open(made)
        self.assertEqual((found["components"][0]["version"], len(found["components"][0]["commit"])), ("0.2.7", 40))
        self.assertNotIn(self.seed.hex().encode(), made.read_bytes())
        self.assertTrue(package.is_file())

    def test_the_train_inside_is_the_one_the_updater_reads(self) -> None:
        updater = HERE.parent.parent / "HYDRA-UMC-UPDATER" / "src" / "hydra_umc_updater"
        if not updater.is_dir():
            self.skipTest("HYDRA-UMC-UPDATER is not beside this repository")
        self.open(self.bundle({"datalake": "0.2.7"}))
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from hydra_umc_updater import train; "
                "print(train.load_signed_train(Path(sys.argv[2]), sys.argv[3]).repos[0].version)")
        done = subprocess.run([sys.executable, "-c", code, str(updater.parent), str(self.root / "opened" / "train.json"), self.public()], capture_output=True, text=True, check=False)
        if "cryptography" in done.stderr:
            self.skipTest("the cryptography package is not here")
        self.assertEqual(done.stdout.strip(), "0.2.7", done.stderr)


class HelperBundleTests(BundleBase):
    def setUp(self) -> None:
        super().setUp()
        self.clock = [1_000_000.0]
        self.state = self.root / "server-data" / "fleet-update" / "state.json"
        self.state.parent.mkdir(parents=True)
        self.private = self.root / "private"
        self.secret_file = self.root / "helper.totp"
        self.secret = rh.totp_enroll(self.secret_file)
        self.door = rh.Door(self.private, self.secret_file, now=lambda: self.clock[0])
        self.settings = dict(rh.DEFAULTS, enabled=True, minFreeMb=1, allowBundle=True, bundleSettleS=1)

        def no_network(*_a):
            raise AssertionError("an uploaded bundle asks nothing of the network")
        self.helper = rh.Helper(self.state, self.device, self.settings, self.door, self.private / "downloads", http=no_network, fetch=no_network, now=lambda: self.clock[0],
                                free_mb=lambda: 10_000)

    def report(self) -> dict:
        return json.loads(self.state.read_text(encoding="utf-8"))

    def code(self) -> str:
        self.clock[0] += 60
        return rh.totp_code(self.secret, int(self.clock[0] // 30))

    def request(self, command: str, **fields) -> int:
        (self.state.parent / "request.json").write_text(json.dumps({"v": 1, "id": "abc1", "command": command, "names": [], **fields}), encoding="utf-8")
        return self.helper.handle("request.json")

    def upload(self, bundle: Path) -> int:
        (self.state.parent / bh.UPLOAD_NAME).write_bytes(bundle.read_bytes())
        code = self.request("bundle-plan")
        self.assertFalse((self.state.parent / bh.UPLOAD_NAME).exists(), "the file of the server is taken away whatever it was")
        return code

    def install(self, **fields) -> int:
        return self.request("bundle-install", planId=self.report()["planId"], code=self.code(), **fields)

    def two_programs(self, old: str = "0.2.6") -> None:
        self.old_install("datalake", old)
        self.old_install("safety-zones", old)
        self.system.active |= {"hydra-umc-datalake.service", "hydra-umc-safety-zones.service"}

    def test_the_look_shows_versions_and_changes_and_installs_nothing(self) -> None:
        self.two_programs()
        self.assertEqual(self.upload(self.bundle({"datalake": "0.2.7", "safety-zones": "0.2.7"})), 0)
        report = self.report()
        self.assertEqual((report["source"], report["mode"], report["state"], report["bundle"]["name"], report["bundle"]["downgrade"]), ("bundle", "plan", "planned", "test", False))
        self.assertEqual([(r["name"], r["installed"], r["latest"], r["action"]) for r in report["services"]], [("datalake", "0.2.6", "v0.2.7", "update"), ("safety-zones", "0.2.6", "v0.2.7", "update")])
        self.assertIn("datalake now does more", report["services"][0]["changes"][0])
        self.assertEqual(self.version("datalake"), "0.2.6")
        self.assertEqual(self.system.ran("systemctl", "restart"), [])

    def test_install_brings_every_program_to_the_version_of_the_bundle(self) -> None:
        self.two_programs()
        self.upload(self.bundle({"datalake": "0.2.7", "safety-zones": "0.2.7"}))
        self.assertEqual(self.install(), 0, self.report())
        self.assertEqual((self.version("datalake"), self.version("safety-zones"), self.report()["state"]), ("0.2.7", "0.2.7", "done"))
        self.assertFalse((self.private / "bundle" / "journal.json").exists())

    def test_it_needs_the_identifier_of_the_look_and_a_code_each_once(self) -> None:
        self.two_programs()
        self.upload(self.bundle({"datalake": "0.2.7"}))
        self.assertEqual(self.request("bundle-install", planId="0" * 32, code=self.code()), 3)
        self.assertEqual(self.report()["error"], "confirmation_needed")
        self.assertEqual(self.request("bundle-install", planId=self.report()["planId"], code="000000"), 3)
        self.assertEqual(self.report()["error"], "totp_invalid")
        self.assertEqual(self.version("datalake"), "0.2.6")
        self.assertEqual(self.install(), 0)

    def test_the_identifier_of_a_bundle_never_starts_a_download_and_the_other_way_round(self) -> None:
        self.two_programs()
        self.upload(self.bundle({"datalake": "0.2.7"}))
        self.helper.rows = lambda: []
        self.assertEqual(self.request("run", planId=self.report()["planId"], code=self.code()), 3)
        self.assertEqual(self.report()["error"], "plan_changed")
        self.assertEqual(self.version("datalake"), "0.2.6")

    def test_a_bundle_without_a_valid_signature_leaves_nothing(self) -> None:
        self.two_programs()
        bad = self.rewrite(self.bundle({"datalake": "0.2.7"}), lambda m: [(i, d.replace(b"more", b"less") if i.name == "bundle.json" else d) for i, d in m])
        self.assertEqual(self.upload(bad), 3)
        report = self.report()
        self.assertEqual((report["error"], report["services"], report["planId"]), ("bundle_signature_invalid", [], ""))
        self.assertEqual(self.version("datalake"), "0.2.6")
        self.assertFalse((self.private / "bundle" / "open").exists())
        self.assertFalse((self.private / "bundle" / "incoming.tar").exists())
        self.assertEqual(self.request("bundle-install", planId="0" * 32, code=self.code()), 3)

    def test_it_is_off_until_root_allows_it(self) -> None:
        self.assertFalse(rh.DEFAULTS["allowBundle"])
        self.settings["allowBundle"] = False
        self.assertEqual(self.upload(self.bundle({"datalake": "0.2.7"})), 3)
        self.assertEqual(self.report()["error"], "bundle_off")

    def test_a_file_over_the_limit_of_root_is_refused(self) -> None:
        self.settings["bundleMaxMb"] = 1
        big = self.root / "big.tar"
        big.write_bytes(b"\0" * (2 * 1048576))
        self.assertEqual(self.upload(big), 3)
        self.assertEqual(self.report()["error"], "bundle_too_large")

    def test_an_older_version_needs_the_going_back_confirmed(self) -> None:
        self.two_programs(old="0.2.9")
        self.upload(self.bundle({"datalake": "0.2.7"}))
        report = self.report()
        self.assertTrue(report["bundle"]["downgrade"])
        self.assertEqual((report["services"][0]["downgrade"], report["services"][0]["reason"]), (True, "downgrade"))
        self.assertEqual(self.install(), 3)
        self.assertEqual((self.report()["error"], self.version("datalake")), ("downgrade_not_confirmed", "0.2.9"))
        self.assertEqual(self.install(downgrade=True), 0, self.report())
        self.assertEqual(self.version("datalake"), "0.2.7")

    def test_the_same_version_has_nothing_to_install(self) -> None:
        self.two_programs(old="0.2.7")
        self.upload(self.bundle({"datalake": "0.2.7"}))
        self.assertEqual(self.report()["services"][0]["action"], "current")
        self.assertEqual(self.install(), 3)
        self.assertEqual(self.report()["error"], "nothing_to_install")

    def test_when_the_second_program_fails_the_first_goes_back_too(self) -> None:
        self.two_programs()
        self.upload(self.bundle({"datalake": "0.2.7", "safety-zones": "0.2.7"}))
        original = self.system.sh

        def sh(argv, timeout=300):
            if argv[:2] == ["systemctl", "restart"] and argv[2] == "hydra-umc-safety-zones.service" and self.version("safety-zones") == "0.2.7":
                return 1, "it does not start"
            return original(argv, timeout)
        self.device.sh = sh
        self.assertEqual(self.install(), 2)
        report = self.report()
        self.assertEqual((self.version("datalake"), self.version("safety-zones")), ("0.2.6", "0.2.6"))
        self.assertEqual((report["state"], report["bundle"]["rolledBack"], report["stoppedAt"]), ("failed", True, "safety-zones"))
        self.assertEqual([r["state"] for r in report["services"]], ["rolled_back", "rolled_back"])
        self.assertIn("Description=old", self.unit("hydra-umc-datalake.service"))

    def test_a_service_outside_the_bundle_that_stops_afterwards_undoes_the_whole_bundle(self) -> None:
        self.two_programs()
        self.system.active.add("hydra-umc-server.service")
        self.upload(self.bundle({"datalake": "0.2.7", "safety-zones": "0.2.7"}))
        original = self.system.sh

        def sh(argv, timeout=300):
            if argv[:2] == ["systemctl", "restart"]:
                if self.version("safety-zones") == "0.2.7":
                    self.system.active.discard("hydra-umc-server.service")
                else:
                    self.system.active.add("hydra-umc-server.service")
            return original(argv, timeout)
        self.device.sh = sh
        self.assertEqual(self.install(), 2)
        report = self.report()
        self.assertEqual((report["error"], report["bundle"]["rolledBack"]), ("not_healthy_after", True))
        self.assertIn("hydra-umc-server.service", report["bundle"]["detail"])
        self.assertEqual((self.version("datalake"), self.version("safety-zones")), ("0.2.6", "0.2.6"))
        self.assertEqual({r["error"] for r in report["services"]}, {"rolled_back_with_bundle"})

    def test_a_service_that_was_already_down_does_not_undo_anything(self) -> None:
        self.old_install("datalake", "0.2.6")
        self.upload(self.bundle({"datalake": "0.2.7"}))
        self.system.health_code = 500
        self.assertEqual(self.install(), 0, self.report())
        self.assertEqual(self.version("datalake"), "0.2.7")

    def test_a_run_that_was_cut_is_undone_on_the_next_request(self) -> None:
        self.two_programs()
        self.upload(self.bundle({"datalake": "0.2.7", "safety-zones": "0.2.7"}))

        def cut(_helper, _before):
            raise KeyboardInterrupt
        with mock.patch.object(bh, "wait_healthy", cut), self.assertRaises(KeyboardInterrupt):
            self.install()
        self.assertEqual(self.version("datalake"), "0.2.7")
        self.assertTrue((self.private / "bundle" / "journal.json").is_file())
        self.upload(self.bundle({"datalake": "0.2.8"}, name="next"))
        self.assertEqual((self.version("datalake"), self.version("safety-zones")), ("0.2.6", "0.2.6"))
        self.assertEqual(self.report()["bundle"]["name"], "next")

    def test_a_note_of_a_cut_run_that_cannot_be_read_is_kept_not_deleted(self) -> None:
        journal = self.private / "bundle" / "journal.json"
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text("", encoding="utf-8")
        self.two_programs()
        self.assertEqual(self.upload(self.bundle({"datalake": "0.2.7"})), 0)
        self.assertFalse(journal.exists())
        self.assertTrue(journal.with_name("journal.json.damaged").is_file())

    def test_a_program_that_asks_who_you_are_counts_as_running(self) -> None:
        self.assertEqual([code for code in (200, 302, 401, 403, 404, 500, 0) if bh.answers(code)], [200, 302, 401, 403])

    @unittest.skipIf(os.name == "nt", "links to a file need rights on Windows")
    def test_a_link_left_instead_of_the_file_is_not_followed(self) -> None:
        secret = self.root / "secret"
        secret.write_text("not yours", encoding="utf-8")
        os.symlink(secret, self.state.parent / bh.UPLOAD_NAME)
        self.assertEqual(self.request("bundle-plan"), 3)
        self.assertTrue(secret.is_file())

    def test_the_helper_package_carries_the_two_new_tools(self) -> None:
        targets = {target for _source, target in pc.LAYOUT["helper"][1]}
        self.assertTrue({"tools/bundle_helper.py", "tools/update_bundle.py"} <= targets)


class AppTests(HelperBundleTests):
    """A bundle that carries the Android apps of the phone and of the watch."""

    def apk(self, **fields) -> Path:
        return make_apk(self.root / f"app-{os.urandom(4).hex()}.apk", **fields)

    def app_bundle(self, apks: list[Path], programs: dict[str, str] | None = None) -> Path:
        packages = [self.package(component, version) for component, version in (programs or {}).items()]
        for repository in [*ub.APPS.values(), *(pc.LAYOUT[c][0] for c in programs or {})]:
            (self.workspace() / repository).mkdir(parents=True, exist_ok=True)
        with mock.patch.object(ub, "commit_of", lambda repo, version: COMMIT):
            return ub.write_bundle("apps", packages, self.workspace(), self.root / "bundles" / os.urandom(4).hex(), self.seed, trust_file=self.trust, apks=apks)

    def held(self, app: str) -> bytes | None:
        path = self.device.path(bh.APPS_DIR) / f"{app}.apk"
        return path.read_bytes() if path.is_file() else None

    def test_the_manifest_of_an_apk_says_which_app_it_is(self) -> None:
        self.assertEqual(ai.read_apk(self.apk()), {"package": "com.hydraumc.control", "versionName": "0.8.1.3", "versionCode": 82, "watch": False})
        self.assertTrue(ai.read_apk(self.apk(watch=True, version="0.3.9", code=32))["watch"])
        for wrong in (self.apk(signed=False), self.root / "release_key.pub"):
            with self.assertRaises(ai.ApkRefused):
                ai.read_apk(wrong)

    def test_a_bundle_carries_both_apps_with_their_versions_in_the_signed_list(self) -> None:
        phone, watch = self.apk(), self.apk(watch=True, version="0.3.9", code=32)
        found = self.open(self.app_bundle([phone, watch]))
        self.assertEqual([(a["app"], a["version"], a["versionCode"]) for a in found["apps"]], [("phone", "0.8.1.3", 82), ("watch", "0.3.9", 32)])
        self.assertEqual(found["components"], [])
        self.assertEqual(found["appFiles"]["watch"].read_bytes(), watch.read_bytes())

    def test_the_changes_of_an_app_are_the_ones_of_the_version_that_was_built(self) -> None:
        repo = self.workspace() / ub.APPS["phone"]
        repo.mkdir(parents=True)
        (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n- not in this file\n\n## [0.8.1.3]\n- in it\n", encoding="utf-8")
        self.assertEqual(self.open(self.app_bundle([self.apk()]))["apps"][0]["changes"], ["in it"])

    def test_a_bundle_of_programs_only_has_no_list_of_apps(self) -> None:
        self.assertNotIn("apps", self.open(self.bundle({"datalake": "0.2.7"})))

    def test_an_app_of_something_else_or_twice_the_same_is_not_packed(self) -> None:
        for apks in ([self.apk(package="com.other.app")], [self.apk(signed=False)], [self.apk(), self.apk(code=83)]):
            with self.assertRaises(SystemExit):
                self.app_bundle(apks)

    def test_a_changed_apk_refuses_the_whole_file(self) -> None:
        bundle = self.app_bundle([self.apk()])
        changed = self.rewrite(bundle, lambda m: [(i, d[:-1] + bytes([d[-1] ^ 1]) if i.name.startswith("apps/") else d) for i, d in m])
        self.refused(changed, "bundle_content_mismatch")

    def test_the_helper_leaves_the_apps_for_the_server_only_when_asked_to_install(self) -> None:
        phone = self.apk()
        self.assertEqual(self.upload(self.app_bundle([phone])), 0)
        self.assertEqual([(r["name"], r["kind"], r["installed"], r["latest"], r["action"]) for r in self.report()["services"]], [("app-phone", "app", None, "v0.8.1.3", "update")])
        self.assertIsNone(self.held("phone"))
        self.assertEqual(self.install(), 0, self.report())
        self.assertEqual((self.report()["state"], self.report()["services"][0]["state"]), ("done", "done"))
        self.assertEqual(self.held("phone"), phone.read_bytes())

    def test_an_app_that_is_not_newer_is_left_alone(self) -> None:
        newer = self.apk(version="0.8.1.4", code=83)
        self.upload(self.app_bundle([newer]))
        self.assertEqual(self.install(), 0)
        self.upload(self.app_bundle([self.apk()]))
        self.assertEqual((self.report()["services"][0]["action"], self.report()["services"][0]["reason"]), ("skip", "installed_newer"))
        self.assertEqual(self.install(), 3)
        self.assertEqual(self.report()["error"], "nothing_to_install")
        self.assertEqual(self.held("phone"), newer.read_bytes())

    def test_programs_that_do_not_come_up_leave_no_app_behind(self) -> None:
        self.two_programs()
        self.upload(self.app_bundle([self.apk()], {"datalake": "0.2.7"}))
        with mock.patch.object(bh, "wait_healthy", lambda helper, before: ["hydra-umc-datalake.service"]):
            self.assertEqual(self.install(), 2)
        self.assertEqual((self.report()["state"], self.version("datalake")), ("failed", "0.2.6"))
        self.assertIsNone(self.held("phone"))


# the tests of the class it is built on run once, in that class
for _name in [n for n in vars(HelperBundleTests) if n.startswith("test_")]:
    setattr(AppTests, _name, None)

del bench  # the tests of the other file are not run again from here

if __name__ == "__main__":
    unittest.main()
