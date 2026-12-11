#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/update_bundle.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""One signed file that brings the device to a set of versions without GitHub: made and signed on the computer of the maintainer, uploaded in Studio.

    python tools/update_bundle.py make --name 2-spring --workspace .. --component server --component studio --out dist-bundles
    python tools/update_bundle.py make --name hotfix --workspace .. --package downloads/hydra-twin-0.2.2.tgz --out dist-bundles
    python tools/update_bundle.py make --name apps --workspace .. --app ../HYDRA-UMC-ANDROID-CONTROL/dist/release-X/HYDRA-UMC-ANDROID-CONTROL-release.apk --out dist-bundles
    python tools/update_bundle.py verify dist-bundles/hydra-bundle-hotfix.tar

The file `hydra-bundle-<name>.tar` is a plain (not compressed) tar that holds, and holds nothing else:

* `bundle.json` and `bundle.json.sig`: the list of every other file with its size and SHA-256, and what changes in each program. The signature is Ed25519, by the key
  of the releases, of `hydra-umc-update-bundle/1\\n<sha256 of bundle.json>`.
* `train.json` and `train.json.sig`: the version train (repository, version, commit), in the shape and with the signature that HYDRA-UMC-UPDATER reads.
* `packages/hydra-<component>-<version>.tgz` with its `.sha256` and `.sig`: the signed package of each program (tools/package_component.py).
* `apps/hydra-app-<phone|watch>-<version>.apk`, when asked (`--app`): the Android app of the phone or of the watch, which the device then hands to them. Its size and
  SHA-256 are in the signed list like those of every file; Android checks the signature of the app itself when it installs it. A device whose helper is older than
  this refuses a bundle that holds one.

Reading it treats the file as hostile: it must be within the size limit, hold only plain files with these names, and its signature is checked before anything else of
it is read; each file is then copied under a name this tool builds and compared with the signed size and SHA-256; the packages are decompressed only after their own
signature was checked. Anything that does not hold refuses the whole file and leaves nothing behind.

The key is never in a repository and never printed: it is read from the file named by `--key`, `HYDRA_RELEASE_KEY` or `~/.hydra-umc-keys/hydra_release_ed25519.pem`.
Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent


def _load(name: str) -> Any:
    key = f"hydra_helper_{name}"
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, HERE / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


pc = _load("package_component")

SCHEMA = "hydra-update-bundle/1"
ECOSYSTEM = "HYDRA-UMC"
BUNDLE_DOMAIN = b"hydra-umc-update-bundle/1\n"
# the domain of the version trains of HYDRA-UMC-UPDATER (train_signing.py): a train made here is accepted there with the same public key
TRAIN_DOMAIN = b"hydra-umc-updater-train/1\n"
DEFAULT_MAX_BYTES = 512 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_COMPONENTS = 60
MAX_MEMBERS = 4 + 3 * MAX_COMPONENTS + 2  # the last two: the apps
MAX_CHANGES = 40
MAX_CHANGE_CHARS = 300
TOP_FILES = ("bundle.json", "bundle.json.sig", "train.json", "train.json.sig")
PACKAGE_MEMBER = re.compile(r"^packages/(hydra-[a-z][a-z0-9-]{0,60}-\d{1,6}(?:\.\d{1,6}){2,3}\.tgz)(\.sha256|\.sig)?$")
APP_MEMBER = re.compile(r"^apps/hydra-app-(?:phone|watch)-\d{1,6}(?:\.\d{1,6}){2,3}\.apk$")
# the two Android apps a bundle may carry, and the package both are published under (the watch one requires the watch feature)
APPS = {"phone": "HYDRA-UMC-ANDROID-CONTROL", "watch": "HYDRA-UMC-WATCH"}
APP_PACKAGE = "com.hydraumc.control"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}$")
VERSION = re.compile(r"^\d{1,6}(\.\d{1,6}){2,3}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class BundleRefused(Exception):
    """A bundle that must not be installed. `code` is a short name Studio has a sentence for."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def signed_text(domain: bytes, content: bytes) -> bytes:
    return domain + hashlib.sha256(content).hexdigest().encode("ascii")


def signature_valid(domain: bytes, content: bytes, signature: bytes, public_key_hex: str) -> bool:
    text = signature.decode("ascii", errors="replace").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{128}", text):
        return False
    return pc.ed25519_verify(bytes.fromhex(public_key_hex), signed_text(domain, content), bytes.fromhex(text))


# ---- reading ----------------------------------------------------------------------------------------------------------------------------------------------
def _members(tar: tarfile.TarFile) -> dict[str, tarfile.TarInfo]:
    """The members by name, only when every one is a plain file with a name a bundle may hold. Nothing is written here."""
    found: dict[str, tarfile.TarInfo] = {}
    while (member := tar.next()) is not None:
        if len(found) >= MAX_MEMBERS:
            raise BundleRefused("bundle_bad_format", "it holds too many files")
        name = member.name
        if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.sparse is not None:
            raise BundleRefused("bundle_bad_format", f"{name[:80]!r} is not a plain file (links, folders and devices are refused)")
        if name not in TOP_FILES and not PACKAGE_MEMBER.fullmatch(name) and not APP_MEMBER.fullmatch(name):
            raise BundleRefused("bundle_bad_format", f"{name[:80]!r} is not a file of a bundle")
        if name in found:
            raise BundleRefused("bundle_bad_format", f"{name} is there twice")
        found[name] = member
    return found


def _read_small(tar: tarfile.TarFile, members: dict[str, tarfile.TarInfo], name: str, limit: int) -> bytes:
    member = members.get(name)
    if member is None:
        raise BundleRefused("bundle_unsigned" if name.endswith(".sig") else "bundle_bad_format", f"{name} is missing")
    if member.size > limit:
        raise BundleRefused("bundle_bad_format", f"{name} is too large")
    handle = tar.extractfile(member)
    data = handle.read(limit + 1) if handle else b""
    if len(data) != member.size:
        raise BundleRefused("bundle_content_mismatch", f"{name} is cut short")
    return data


def parse_manifest(content: bytes) -> dict[str, Any]:
    """`bundle.json`, held to its exact shape. It is read only after its signature was checked."""
    def bad(why: str) -> BundleRefused:
        return BundleRefused("bundle_bad_format", why)

    try:
        data = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise bad("bundle.json is not JSON") from error
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("ecosystem") != ECOSYSTEM:
        raise bad(f"bundle.json is not a {SCHEMA} file of {ECOSYSTEM}")
    if not isinstance(data.get("name"), str) or not NAME.fullmatch(data["name"]):
        raise bad("the name of the bundle is not a plain name")
    files, components, apps = data.get("files"), data.get("components"), data.get("apps", [])
    if not isinstance(files, list) or not isinstance(components, list) or not isinstance(apps, list) or not components and not apps or len(components) > MAX_COMPONENTS or len(apps) > len(APPS):
        raise bad("bundle.json lists no programs, or too many")
    listed: set[str] = set()
    for item in files:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or name in listed or name.startswith("bundle.json") or not (name in TOP_FILES or PACKAGE_MEMBER.fullmatch(name) or APP_MEMBER.fullmatch(name)):
            raise bad("the list of files names something a bundle does not hold")
        if not isinstance(item.get("size"), int) or item["size"] < 0 or not isinstance(item.get("sha256"), str) or not SHA256.fullmatch(item["sha256"]):
            raise bad(f"{name} has no size or SHA-256")
        listed.add(name)
    if not {"train.json", "train.json.sig"} <= listed:
        raise bad("the version train is not listed")
    seen: set[str] = set()
    used: set[str] = {"train.json", "train.json.sig"}
    for item in components:
        if not isinstance(item, dict):
            raise bad("a program of the list is not described")
        component, version = item.get("component"), item.get("version")
        if component not in pc.LAYOUT or component in seen or not isinstance(version, str) or not VERSION.fullmatch(version):
            raise bad("a program of the list is unknown, listed twice or without a version")
        seen.add(component)
        if item.get("repository") != pc.LAYOUT[component][0] or not isinstance(item.get("commit"), str) or not COMMIT.fullmatch(item["commit"]):
            raise bad(f"{component}: repository or commit is wrong")
        package = f"packages/hydra-{component}-{version}.tgz"
        if item.get("package") != package or not {package, package + ".sha256", package + ".sig"} <= listed:
            raise bad(f"{component}: its package, hash and signature are not all there")
        changes = item.get("changes", [])
        if not isinstance(changes, list) or len(changes) > MAX_CHANGES or not all(isinstance(c, str) and len(c) <= MAX_CHANGE_CHARS for c in changes):
            raise bad(f"{component}: the list of changes is not a short list of lines")
        used |= {package, package + ".sha256", package + ".sig"}
    for item in apps:
        if not isinstance(item, dict):
            raise bad("an app of the list is not described")
        app, version, code = item.get("app"), item.get("version"), item.get("versionCode")
        if app not in APPS or app in seen or not isinstance(version, str) or not VERSION.fullmatch(version) or type(code) is not int or not 1 <= code <= 2_100_000_000:
            raise bad("an app of the list is unknown, listed twice or without a version")
        seen.add(app)
        if item.get("repository") != APPS[app] or not isinstance(item.get("commit"), str) or not COMMIT.fullmatch(item["commit"]):
            raise bad(f"app {app}: repository or commit is wrong")
        member = f"apps/hydra-app-{app}-{version}.apk"
        if item.get("file") != member or member not in listed:
            raise bad(f"app {app}: its file is not there")
        changes = item.get("changes", [])
        if not isinstance(changes, list) or len(changes) > MAX_CHANGES or not all(isinstance(c, str) and len(c) <= MAX_CHANGE_CHARS for c in changes):
            raise bad(f"app {app}: the list of changes is not a short list of lines")
        used.add(member)
    if used != listed:
        raise bad("a file of the bundle belongs to no program")
    return data


def check_train(content: bytes, manifest: dict[str, Any]) -> None:
    """The train says the same repository, version and commit as the bundle for every program."""
    try:
        train = json.loads(content.decode("utf-8"))
        rows = {str(r["name"]): (str(r["version"]), str(r["commit"])) for r in train["repositories"]}
        ecosystem = train["ecosystem"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as error:
        raise BundleRefused("bundle_bad_format", "train.json is not a version train") from error
    if ecosystem != ECOSYSTEM:
        raise BundleRefused("bundle_bad_format", "the train is of another ecosystem")
    for item in [*manifest["components"], *manifest.get("apps", [])]:
        if rows.get(item["repository"]) != (item["version"], item["commit"]):
            raise BundleRefused("bundle_content_mismatch", f"{item.get('component') or item.get('app')} {item['version']} is not what the version train lists")


def open_bundle(bundle: Path, destination: Path, public_key_hex: str, *, max_bytes: int = DEFAULT_MAX_BYTES, reserve_bytes: int = 0) -> dict[str, Any]:
    """Check the whole bundle and leave its files in `destination` (which must not exist). Returns the manifest, with `packages`: component -> path of its
    package, and `appFiles`: app -> path of its APK. Raises BundleRefused and leaves nothing otherwise."""
    if destination.exists():
        raise BundleRefused("bundle_bad_format", "the folder to open it in is already there")
    try:
        size = bundle.stat().st_size
    except OSError as error:
        raise BundleRefused("bundle_bad_format", "the file cannot be read") from error
    if size > max_bytes:
        raise BundleRefused("bundle_too_large", f"{size} bytes, the limit is {max_bytes}")
    try:
        with tarfile.open(bundle, "r:") as tar:
            members = _members(tar)
            # the signature comes first: nothing else of the file is believed before it
            content = _read_small(tar, members, "bundle.json", MAX_MANIFEST_BYTES)
            signature = _read_small(tar, members, "bundle.json.sig", 200)
            if not signature_valid(BUNDLE_DOMAIN, content, signature, public_key_hex):
                raise BundleRefused("bundle_signature_invalid", "the bundle was not signed with the key of the releases, or was changed")
            manifest = parse_manifest(content)
            listed = {item["name"]: item for item in manifest["files"]}
            if set(members) != set(listed) | {"bundle.json", "bundle.json.sig"}:
                raise BundleRefused("bundle_content_mismatch", "the files of the bundle are not the ones it lists")
            for name, item in listed.items():
                if members[name].size != item["size"]:
                    raise BundleRefused("bundle_content_mismatch", f"{name} does not have the signed size")
            total = sum(item["size"] for item in listed.values())
            free = shutil.disk_usage(destination.parent).free
            if total + reserve_bytes > free:
                raise BundleRefused("bundle_low_disk", f"{free // 1048576} MB free, {(total + reserve_bytes) // 1048576} MB needed")
            destination.mkdir(mode=0o700)
            try:
                for name, item in listed.items():
                    # the name is one of the closed set above; only its last part is used, so nothing can be written anywhere else
                    target = destination / name.rsplit("/", 1)[-1]
                    digest, source = hashlib.sha256(), tar.extractfile(members[name])
                    assert source is not None
                    with target.open("xb") as out:
                        while chunk := source.read(1 << 20):
                            digest.update(chunk)
                            out.write(chunk)
                    if digest.hexdigest() != item["sha256"] or target.stat().st_size != item["size"]:
                        raise BundleRefused("bundle_content_mismatch", f"{name} does not match its signed SHA-256")
                train = (destination / "train.json").read_bytes()
                if not signature_valid(TRAIN_DOMAIN, train, (destination / "train.json.sig").read_bytes()[:200], public_key_hex):
                    raise BundleRefused("bundle_signature_invalid", "the version train was not signed with the key of the releases")
                check_train(train, manifest)
                packages: dict[str, Path] = {}
                for item in manifest["components"]:
                    path = destination / item["package"].rsplit("/", 1)[-1]
                    try:
                        component, version, _digest = pc.verify_package(path, public_key_hex)
                    except pc.PackageRefused as error:
                        raise BundleRefused("bundle_signature_invalid", f"{path.name}: {error}") from error
                    if (component, version) != (item["component"], item["version"]):
                        raise BundleRefused("bundle_content_mismatch", f"{path.name} is not {item['component']} {item['version']}")
                    packages[component] = path
                (destination / "bundle.json").write_bytes(content)
                (destination / "bundle.json.sig").write_bytes(signature)
            except BaseException:
                shutil.rmtree(destination, ignore_errors=True)
                raise
    except (tarfile.TarError, EOFError) as error:
        raise BundleRefused("bundle_bad_format", "the file is not a bundle (a plain tar)") from error
    except OSError as error:
        raise BundleRefused("bundle_bad_format", f"the bundle cannot be opened: {error.strerror or error}") from error
    return {**manifest, "packages": packages, "appFiles": app_files(manifest, destination)}


def app_files(manifest: dict[str, Any], folder: Path) -> dict[str, Path]:
    return {item["app"]: folder / item["file"].rsplit("/", 1)[-1] for item in manifest.get("apps", [])}


# ---- making -----------------------------------------------------------------------------------------------------------------------------------------------
def read_seed(key_file: Path) -> bytes:
    """The 32 bytes of the private key, from a PEM file or from 64 hexadecimal digits. The key is never printed; a message names the file only."""
    try:
        text = key_file.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError) as error:
        raise SystemExit(f"the key file {key_file} cannot be read") from error
    if re.fullmatch(r"[0-9a-fA-F]{64}", text):
        return bytes.fromhex(text)
    try:
        return pc.seed_from_pem(text)
    except (ValueError, SystemExit):
        raise SystemExit(f"the key file {key_file} is not an unencrypted Ed25519 private key") from None


def changes_of(repo: Path, version: str, unreleased: bool = True) -> list[str]:
    """The lines of the CHANGELOG for this version: what is under [version] and, unless told otherwise (an app already built does not hold it), under
    [Unreleased]. Empty when there is no CHANGELOG."""
    try:
        text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    lines: list[str] = []
    taking = False
    for line in text.splitlines():
        if line.startswith("## "):
            head = line[3:].strip().lower()
            taking = unreleased and head.startswith("[unreleased]") or head.startswith(f"[{version}]")
            continue
        if not taking:
            continue
        if line.startswith(("- ", "* ")):
            lines.append(line[2:].strip())
        elif line.startswith("  ") and line.strip() and lines:
            lines[-1] = f"{lines[-1]} {line.strip()}"
    return [one if len(one) <= MAX_CHANGE_CHARS else one[: MAX_CHANGE_CHARS - 3] + "..." for one in lines[:MAX_CHANGES]]


def commit_of(repo: Path, version: str) -> str:
    """The commit of the version: its tag when there is one, else the commit checked out when its manifest says that version."""
    def git(*arguments: str) -> str:
        done = subprocess.run(["git", "-C", str(repo), *arguments], capture_output=True, text=True, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return done.stdout.strip() if done.returncode == 0 else ""

    tagged = git("rev-parse", "--verify", "--quiet", f"v{version}^{{commit}}")
    if pc.version_of(repo) == version:
        head = git("rev-parse", "HEAD")
        if COMMIT.fullmatch(head):
            return head
    if COMMIT.fullmatch(tagged):
        return tagged
    raise SystemExit(f"{repo.name}: no commit for version {version} (the checkout says {pc.version_of(repo)} and there is no tag v{version})")


def canonical_train(name: str, repositories: list[dict[str, str]]) -> bytes:
    canonical = json.dumps(repositories, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    train = {"schema_version": "1.0", "ecosystem": ECOSYSTEM, "name": name, "digest": hashlib.sha256(canonical.encode("ascii")).hexdigest(), "repositories": repositories}
    return (json.dumps(train, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def write_bundle(name: str, packages: list[Path], workspace: Path, out: Path, seed: bytes, *, trust_file: Path | None = None, apks: list[Path] | None = None) -> Path:
    """The bundle of these signed packages (each with its .sha256 and .sig beside it) and Android apps."""
    if not NAME.fullmatch(name):
        raise SystemExit("the name may only hold letters, digits, dot, dash and underscore")
    public = pc.trusted_key(trust_file)
    if pc.ed25519_public_key(seed).hex() != public:
        raise SystemExit("the key that would sign is not the one this repository trusts: the device would refuse the bundle")
    components: list[dict[str, Any]] = []
    repositories: dict[str, dict[str, str]] = {}
    members: list[tuple[str, bytes | Path]] = []
    for package in packages:
        try:
            component, version, _digest = pc.verify_package(package, public)
        except pc.PackageRefused as error:
            raise SystemExit(f"{package.name}: {error}") from error
        repository = pc.LAYOUT[component][0]
        if any(c["component"] == component for c in components):
            raise SystemExit(f"{component} is given twice")
        repo = workspace / repository
        if not repo.is_dir():
            raise SystemExit(f"{repository} is not in {workspace}: its commit and its changes are read there")
        commit = commit_of(repo, version)
        row = {"name": repository, "version": version, "commit": commit}
        if repositories.setdefault(repository, row) != row:
            raise SystemExit(f"two programs of {repository} have different versions: a bundle holds one version of a repository")
        inside = f"packages/{package.name}"
        components.append({"component": component, "repository": repository, "version": version, "commit": commit, "package": inside, "changes": changes_of(repo, version)})
        for suffix in ("", ".sha256", ".sig"):
            members.append((inside + suffix, package.parent / (package.name + suffix)))
    apps: list[dict[str, Any]] = []
    for apk in apks or []:
        reader = _load("apk_info")
        try:
            info = reader.read_apk(apk)
        except reader.ApkRefused as error:
            raise SystemExit(f"{apk.name}: {error}") from error
        if info["package"] != APP_PACKAGE or not VERSION.fullmatch(info["versionName"]):
            raise SystemExit(f"{apk.name} is not an app of HYDRA-UMC ({info['package']} {info['versionName']})")
        app = "watch" if info["watch"] else "phone"
        if any(a["app"] == app for a in apps):
            raise SystemExit(f"two apps for the {app} were given")
        repository, version = APPS[app], info["versionName"]
        repo = workspace / repository
        if not repo.is_dir():
            raise SystemExit(f"{repository} is not in {workspace}: its commit and its changes are read there")
        commit = commit_of(repo, version)
        repositories[repository] = {"name": repository, "version": version, "commit": commit}
        inside = f"apps/hydra-app-{app}-{version}.apk"
        apps.append({"app": app, "repository": repository, "version": version, "versionCode": info["versionCode"], "commit": commit, "file": inside, "changes": changes_of(repo, version, unreleased=False)})
        members.append((inside, apk))
    if not components and not apps:
        raise SystemExit("a bundle holds at least one program or app")
    train = canonical_train(name, [repositories[key] for key in sorted(repositories)])
    members = [("train.json", train), ("train.json.sig", (pc.ed25519_sign(seed, signed_text(TRAIN_DOMAIN, train)).hex() + "\n").encode("ascii")), *members]
    files = []
    for inside, source in members:
        data = source if isinstance(source, bytes) else source.read_bytes()
        files.append({"name": inside, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    content: dict[str, Any] = {"schema": SCHEMA, "ecosystem": ECOSYSTEM, "name": name, "components": sorted(components, key=lambda c: c["component"])}
    if apps:
        # left out when there is none, so that a bundle of programs only stays one an earlier helper opens
        content["apps"] = sorted(apps, key=lambda a: a["app"])
    content["files"] = files
    manifest = (json.dumps(content, indent=2, ensure_ascii=True) + "\n").encode("ascii")
    signature = (pc.ed25519_sign(seed, signed_text(BUNDLE_DOMAIN, manifest)).hex() + "\n").encode("ascii")
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"hydra-bundle-{name}.tar"
    if target.exists():
        raise SystemExit(f"{target} is already there: a bundle is never written over (choose another name)")
    partial = target.with_name(target.name + ".part")
    with tarfile.open(partial, "w", format=tarfile.GNU_FORMAT) as tar:
        for inside, source in [("bundle.json", manifest), ("bundle.json.sig", signature), *members]:
            data = source if isinstance(source, bytes) else source.read_bytes()
            info = tarfile.TarInfo(inside)
            info.size, info.mode = len(data), 0o644
            tar.addfile(info, io.BytesIO(data))
    partial.replace(target)
    return target


def make(name: str, workspace: Path, out: Path, key_file: Path, components: list[str], packages: list[Path], *, trust_file: Path | None = None, apks: list[Path] | None = None) -> Path:
    seed = read_seed(key_file)
    if pc.ed25519_public_key(seed).hex() != pc.trusted_key(trust_file):
        raise SystemExit("the key that would sign is not the one this repository trusts: the device would refuse the bundle")
    with tempfile.TemporaryDirectory(prefix="hydra-bundle-") as folder:
        stage = Path(folder)
        ready: list[Path] = []
        for component in components:
            if component not in pc.LAYOUT:
                raise SystemExit(f"unknown program {component!r}; known: {', '.join(sorted(pc.LAYOUT))}")
            package = pc.build(component, workspace / pc.LAYOUT[component][0], stage)[0]
            pc.sign_package(package, seed, trust_file)
            ready.append(package)
        for given in packages:
            # a package built elsewhere (the program for arm64): copied here, and signed here when it brings no signature
            copy = stage / given.name
            shutil.copyfile(given, copy)
            for suffix in (".sha256", ".sig"):
                beside = given.parent / (given.name + suffix)
                if beside.is_file():
                    shutil.copyfile(beside, stage / (given.name + suffix))
            if not (stage / (given.name + ".sha256")).is_file():
                raise SystemExit(f"{given.name} has no .sha256 beside it")
            if not (stage / (given.name + ".sig")).is_file():
                pc.sign_package(copy, seed, trust_file)
            ready.append(copy)
        return write_bundle(name, ready, workspace, out, seed, trust_file=trust_file, apks=apks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("make", help="pack and sign a bundle")
    build.add_argument("--name", required=True, help="the name of the bundle, shown in Studio")
    build.add_argument("--workspace", type=Path, default=HERE.parent.parent, help="the folder that holds the HYDRA-UMC repositories")
    build.add_argument("--component", action="append", default=[], help="a program to pack from its repository (repeat)")
    build.add_argument("--package", action="append", default=[], type=Path, help="a package already built, with its .sha256 beside it (repeat)")
    build.add_argument("--app", action="append", default=[], type=Path, help="the signed APK of the phone app or of the watch app (repeat)")
    build.add_argument("--out", type=Path, default=Path("dist-bundles"))
    build.add_argument("--key", type=Path, help="the private key file (default: HYDRA_RELEASE_KEY or ~/.hydra-umc-keys/hydra_release_ed25519.pem)")
    build.add_argument("--trust-file", type=Path, help="the public key the device trusts (default: config/release_key.pub)")
    check = commands.add_parser("verify", help="check a bundle without installing anything")
    check.add_argument("bundle", type=Path)
    check.add_argument("--trust-file", type=Path)
    check.add_argument("--max-mb", type=int, default=DEFAULT_MAX_BYTES // 1048576)
    arguments = parser.parse_args(argv)
    if arguments.command == "verify":
        with tempfile.TemporaryDirectory(prefix="hydra-bundle-") as folder:
            try:
                found = open_bundle(arguments.bundle.resolve(), Path(folder) / "open", pc.trusted_key(arguments.trust_file), max_bytes=arguments.max_mb * 1048576)
            except BundleRefused as error:
                print(f"BUNDLE=REFUSED {error}", file=sys.stderr)
                return 1
        print(f"BUNDLE=OK {found['name']}")
        for item in found["components"]:
            print(f"  {item['component']} {item['version']} ({item['commit'][:12]})")
        for item in found.get("apps", []):
            print(f"  app {item['app']} {item['version']} code {item['versionCode']} ({item['commit'][:12]})")
        return 0
    target = make(arguments.name, arguments.workspace.resolve(), arguments.out.resolve(), arguments.key or pc.key_path(), arguments.component,
                  [p.resolve() for p in arguments.package], trust_file=arguments.trust_file, apks=[p.resolve() for p in arguments.app])
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_name(target.name + ".sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii", newline="\n")
    print(f"{target}  {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
