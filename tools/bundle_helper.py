#!/usr/bin/env python3
# =============================================================================
# HYDRA-UMC-OS - tools/bundle_helper.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""What the root helper does with an uploaded bundle (tools/update_bundle.py), the way that needs no GitHub.

* `bundle-plan`: takes the file the server left, keeps its own copy in the folder only root can read, checks every signature and hash, and says which program goes
  from which version to which. A file that does not hold is deleted and nothing else happens.
* `bundle-install`: needs the identifier of that look and, as ever, the one-time code. An older version is installed only when the request says the going back was
  confirmed. The programs are installed one at a time; when one fails, or when afterwards any service that was healthy before is not, EVERY program of the bundle goes
  back to what was there, and the report says so. A run that was cut (power, a killed process) is undone on the next request.

A bundle may also carry the Android apps of the phone and of the watch. They are not programs of the device: when everything else went well they are left in
/var/lib/hydra-umc-apps, where the server reads them to hand them to the phones. An app that is not newer than the one there is left alone.

Off unless helper.json says `"allowBundle": true`. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import threading
from pathlib import Path
from typing import Any

UPLOAD_NAME = "upload.hydrabundle"
# services that run once and end, and the helper itself: being inactive afterwards says nothing
NOT_WATCHED = {"hydra-umc-helper.service", "hydra-umc-helper-recover.service"}
# where the server reads the apps of a bundle (appUpdates.bundleDir of its configuration): written by root, readable by everyone
APPS_DIR = "/var/lib/hydra-umc-apps"


def paths(helper: Any) -> tuple[Path, Path, Path, Path]:
    """(folder, the opened bundle, the file as it came, the journal of a run)"""
    folder = helper.door.private / "bundle"
    return folder, folder / "open", folder / "incoming.tar", folder / "journal.json"


# ---- the look ---------------------------------------------------------------------------------------------------------------------------------------------
def take_upload(helper: Any, destination: Path, limit: int) -> str:
    """Copies the file of the server into the folder of root and removes the original. Returns "" or why not. A link or anything that is not a plain file is refused."""
    shared = helper.shared
    path, at = shared._at(UPLOAD_NAME)
    if shared.fd is None and Path(path).is_symlink():
        Path(path).unlink()
        return "bundle_bad_format"
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0), **at)
    except FileNotFoundError:
        return "bundle_missing"
    except OSError:
        return "bundle_bad_format"
    try:
        with os.fdopen(descriptor, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode):
                return "bundle_bad_format"
            if info.st_size > limit:
                return "bundle_too_large"
            # the file and, later, its content opened: twice its size, plus what the device keeps free
            if helper.free_mb() < helper.settings["minFreeMb"] + 2 * (info.st_size // 1048576):
                return "bundle_low_disk"
            size = 0
            with destination.open("xb") as out:
                while chunk := source.read(1 << 20):
                    size += len(chunk)
                    if size > limit:
                        return "bundle_too_large"
                    out.write(chunk)
        return ""
    except OSError:
        return "bundle_low_disk"
    finally:
        try:
            os.unlink(path, **at)
        except OSError:
            pass


def held_app(device: Any, app: str) -> tuple[str | None, int]:
    """(version, versionCode) of the app left by an earlier bundle, or (None, 0)."""
    folder = device.path(APPS_DIR)
    try:
        note = json.loads((folder / f"{app}.json").read_text(encoding="utf-8"))
        if (folder / f"{app}.apk").is_file():
            return str(note["version"]), int(note["versionCode"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None, 0


def app_rows(helper: Any, manifest: dict[str, Any], first: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in sorted(manifest.get("apps", []), key=lambda a: a["app"]):
        installed, code = held_app(helper.device, item["app"])
        if item["versionCode"] > code:
            action, reason = "update", ""
        elif item["versionCode"] == code:
            action, reason = "current", ""
        else:
            action, reason = "skip", "installed_newer"
        rows.append({"name": f"app-{item['app']}", "kind": "app", "repo": item["repository"], "installed": installed, "latest": f"v{item['version']}", "previous": None,
                     "mode": "package", "action": action, "reason": reason, "state": "waiting", "step": "", "detail": "", "error": "", "log": [], "order": first + len(rows),
                     "downgrade": False, "changes": list(item.get("changes", []))})
    return rows


def publish_app(helper: Any, manifest: dict[str, Any], app: str) -> None:
    """Leaves the APK of the bundle, and what it is, for the server; each file is written whole under another name and renamed."""
    item = next(a for a in manifest["apps"] if a["app"] == app)
    folder = helper.device.path(APPS_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o755)
    note = json.dumps({"version": item["version"], "versionCode": item["versionCode"], "bundle": manifest["name"]}).encode("utf-8")
    for name, source in ((f"{app}.apk", manifest["appFiles"][app]), (f"{app}.json", None)):
        temporary = folder / f"{name}.new"
        temporary.unlink(missing_ok=True)
        if source is None:
            temporary.write_bytes(note)
        else:
            shutil.copyfile(source, temporary)
        os.chmod(temporary, 0o644)
        os.replace(temporary, folder / name)


def rows_of(helper: Any, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    rh = helper.module
    order = rh.ORDER
    rows: list[dict[str, Any]] = []
    for item in sorted(manifest["components"], key=lambda c: order.index(c["component"]) if c["component"] in order else len(order)):
        name, version = item["component"], item["version"]
        present = (helper.device.root / name).is_dir()
        installed = helper.installed(name)
        downgrade = False
        if not present and not helper.settings["allowFirstInstall"]:
            action, reason = "skip", "first_install_off"
        elif present and installed is None:
            action, reason = "review", "version_unreadable"
        elif installed == version:
            action, reason = "current", ""
        else:
            downgrade = installed is not None and rh.dr.version_key(installed) > rh.dr.version_key(version)
            action, reason = "update", "downgrade" if downgrade else "" if present else "first_install"
        previous = rh.dr.Component(helper.device.components, name).state()["previous"]
        rows.append({"name": name, "kind": "frontend" if name == "studio" else "svc", "repo": item["repository"], "installed": installed, "latest": f"v{version}",
                     "previous": (previous or {}).get("version"), "mode": "package", "action": action, "reason": reason, "state": "waiting", "step": "", "detail": "",
                     "error": "", "log": [], "order": len(rows), "downgrade": downgrade, "changes": list(item.get("changes", []))})
    return rows + app_rows(helper, manifest, len(rows))


def report_look(helper: Any, manifest: dict[str, Any] | None, error: str = "", detail: str = "") -> None:
    """Writes the look on screen: the programs of the bundle with a new identifier, or no program and why there is none."""
    rows = rows_of(helper, manifest) if manifest else []
    helper.new_report("plan", rows)
    helper.report["source"] = "bundle"
    helper.report["error"] = error
    helper.report["bundle"] = {"name": manifest["name"] if manifest else "", "downgrade": any(r["downgrade"] for r in rows), "rolledBack": None, "detail": detail[:200]}
    if manifest:
        helper.report["planId"] = helper.door.keep_plan(rows, {"bundle": manifest["digest"], "downgrades": [r["name"] for r in rows if r["downgrade"]]})
    helper.save()


def plan(helper: Any) -> int:
    ub = helper.module.bundles()
    folder, opened, incoming, _journal = paths(helper)
    # the look that was kept before is gone: one bundle at a time
    shutil.rmtree(opened, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    incoming.unlink(missing_ok=True)
    (helper.door.private / "plan.json").unlink(missing_ok=True)
    if not helper.settings["allowBundle"]:
        path, at = helper.shared._at(UPLOAD_NAME)
        try:
            os.unlink(path, **at)
        except OSError:
            pass
        report_look(helper, None, "bundle_off")
        return 3
    limit = helper.settings["bundleMaxMb"] * 1048576
    try:
        why = take_upload(helper, incoming, limit)
        if why:
            report_look(helper, None, why)
            print(f"HELPER=REFUSED {why}")
            return 3
        try:
            manifest = ub.open_bundle(incoming, opened, helper.trusted_key(), max_bytes=limit, reserve_bytes=helper.settings["minFreeMb"] * 1048576)
        except ub.BundleRefused as error:
            report_look(helper, None, error.code, error.detail)
            print(f"HELPER=REFUSED {error}")
            return 3
    finally:
        incoming.unlink(missing_ok=True)
    manifest["digest"] = hashlib.sha256((opened / "bundle.json").read_bytes()).hexdigest()
    report_look(helper, manifest)
    return 0


def kept_manifest(helper: Any) -> dict[str, Any] | None:
    """The bundle that was looked at, its signature checked again."""
    ub = helper.module.bundles()
    _folder, opened, _incoming, _journal = paths(helper)
    try:
        content = (opened / "bundle.json").read_bytes()
        if not ub.signature_valid(ub.BUNDLE_DOMAIN, content, (opened / "bundle.json.sig").read_bytes(), helper.trusted_key()):
            return None
        manifest = ub.parse_manifest(content)
    except (OSError, ub.BundleRefused):
        return None
    manifest["digest"] = hashlib.sha256(content).hexdigest()
    manifest["packages"] = {c["component"]: opened / c["package"].rsplit("/", 1)[-1] for c in manifest["components"]}
    manifest["appFiles"] = ub.app_files(manifest, opened)
    return manifest


# ---- the health of the device -----------------------------------------------------------------------------------------------------------------------------
def running_services(device: Any) -> list[str]:
    rc, out = device.sh(["systemctl", "list-units", "--state=active", "--no-legend", "--plain", "--type=service", "hydra-umc-*"])
    names = [line.split()[0] for line in out.splitlines() if rc == 0 and line.split()]
    return [u for u in names if u not in NOT_WATCHED and device.sh(["systemctl", "show", "-p", "Type", "--value", u])[1].strip() != "oneshot"]


def snapshot(helper: Any, manifest: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
    """The services running now and the health routes that answer now: what must still be so afterwards."""
    pi, pc = helper.module.pi, helper.module.pc
    device = helper.device
    units = running_services(device)
    routes: dict[str, str] = {}
    for name in sorted(pc.LAYOUT):
        spec: Any = None
        try:
            spec = json.loads((device.root / name / pc.SPEC_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            package = manifest["packages"].get(name)
            if package and (device.root / name).is_dir():
                try:
                    spec = pi.read_spec(package.read_bytes(), name, package.name[len(f"hydra-{name}-"):-len(".tgz")])
                except (OSError, pi.InstallError):
                    spec = None
        health = spec.get("health") if isinstance(spec, dict) else None
        if health and spec.get("mainUnit") in units and isinstance(health.get("port"), int) and str(health.get("path", "")).startswith("/"):
            url = f"http://127.0.0.1:{health['port']}{health['path']}"
            if 200 <= device.health(url) < 400:
                routes[name] = url
    return units, routes


def answers(code: int) -> bool:
    """The rule of deploy_release.answers_healthy: a program that asks who you are (401, 403) is running."""
    return 200 <= code < 400 or code in (401, 403)


def unhealthy(device: Any, before: tuple[list[str], dict[str, str]]) -> list[str]:
    units, routes = before
    now = set(running_services(device))
    down = [u for u in units if u not in now]
    return down + [name for name, url in routes.items() if not answers(device.health(url))]


def wait_healthy(helper: Any, before: tuple[list[str], dict[str, str]]) -> list[str]:
    """[] when everything that was healthy is healthy again and still is after the settling time; else what is not."""
    device = helper.device
    tries = max(1, device.health_timeout_s // 2)
    for attempt in range(tries):
        bad = unhealthy(device, before)
        if not bad:
            break
        if attempt < tries - 1:
            device.sleep(2)
    if bad:
        return bad
    device.sleep(helper.settings["bundleSettleS"])
    return unhealthy(device, before)


# ---- install and go back ----------------------------------------------------------------------------------------------------------------------------------
def write_journal(journal: Path, name: str, done: list[dict[str, Any]], pending: dict[str, Any] | None) -> None:
    temporary = journal.with_name(journal.name + ".new")
    with temporary.open("w", encoding="utf-8") as out:
        out.write(json.dumps({"bundle": name, "done": done, "pending": pending}))
        out.flush()
        os.fsync(out.fileno())
    os.replace(temporary, journal)
    if hasattr(os, "O_DIRECTORY"):  # the rename itself is only on disk once its folder is
        folder = os.open(journal.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def revert(helper: Any, rows: dict[str, dict[str, Any]], done: list[dict[str, Any]]) -> list[str]:
    """Puts back, newest first, every program the run installed. Returns the ones that did not come back."""
    pi = helper.module.pi
    failed: list[str] = []
    for entry in reversed(done):
        name = entry["name"]
        row = rows.get(name)
        if row:
            helper.device.say = lambda text, row=row: helper.say(row, text)
            helper.say(row, f"{name}: going back to what was there", "installing")
        back = pi.go_back(helper.device, name, entry["restarted"], remove_link=entry["first"])
        if not back:
            failed.append(name)
        if row:
            row["state"], row["unitRestored"] = "rolled_back" if back else "failed", back
            row["error"] = "rolled_back_with_bundle" if back and not row["error"] else row["error"] if back else "rollback_failed"
            row["installed"] = helper.installed(name)
            helper.save()
    return failed


def finish_failed(helper: Any, rows: dict[str, dict[str, Any]], done: list[dict[str, Any]], error: str, stopped: str, own_back: bool = True) -> int:
    failed = revert(helper, rows, done)
    helper.report["state"], helper.report["error"], helper.report["stoppedAt"] = "failed", error if not failed and own_back else "rollback_failed", stopped
    helper.report["bundle"]["rolledBack"] = not failed and own_back
    helper.report["bundle"]["detail"] = f"did not come back: {', '.join(failed)}"[:200] if failed else helper.report["bundle"]["detail"]
    helper.save()
    paths(helper)[3].unlink(missing_ok=True)
    return 2


def install(helper: Any, plan_id: str, code: str, downgrade_confirmed: bool) -> int:
    pi = helper.module.pi
    folder, opened, _incoming, journal = paths(helper)
    manifest = kept_manifest(helper)

    def refuse(why: str) -> int:
        report_look(helper, manifest, why)
        print(f"HELPER=REFUSED {why}")
        return 3

    if not helper.settings["allowBundle"]:
        return refuse("bundle_off")
    if manifest is None:
        return refuse("bundle_missing")
    plan_seen, why = helper.door.open(plan_id, code, helper.settings)
    if why:
        return refuse(why)
    if plan_seen.get("bundle") != manifest["digest"]:
        return refuse("plan_changed")
    if plan_seen.get("downgrades") and not downgrade_confirmed:
        return refuse("downgrade_not_confirmed")
    rows = rows_of(helper, manifest)
    seen = plan_seen["updates"]
    wanted = [r for r in rows if r["action"] == "update"]
    if not wanted:
        return refuse("nothing_to_install")
    if {r["name"]: [r["installed"], r["latest"]] for r in wanted} != seen:
        return refuse("plan_changed")
    if helper.free_mb() < helper.settings["minFreeMb"]:
        return refuse("bundle_low_disk")

    helper.new_report("run", rows)
    helper.report["source"] = "bundle"
    helper.report["bundle"] = {"name": manifest["name"], "downgrade": any(r["downgrade"] for r in rows), "rolledBack": None, "detail": ""}
    helper.save()
    by_name = {r["name"]: r for r in rows}
    done: list[dict[str, Any]] = []
    stop = threading.Event()

    def keep_beating() -> None:
        while not stop.wait(5):
            helper.beat()
    helper.beat()
    threading.Thread(target=keep_beating, daemon=True).start()
    try:
        before = snapshot(helper, manifest)
        for row in [r for r in wanted if r["kind"] != "app"]:
            name = row["name"]
            row["state"] = "running"
            helper.device.say = lambda text, row=row: helper.say(row, text)
            package = manifest["packages"][name]
            first = not (helper.device.root / name).exists() and not (helper.device.root / name).is_symlink()
            try:
                spec = pi.read_spec(package.read_bytes(), name, row["latest"].lstrip("v")) or {}
                running = [u for u in pi.active_units(helper.device, list(spec.get("units", []))) if u not in spec.get("noRestart", [])]
                write_journal(journal, manifest["name"], done, {"name": name, "version": row["latest"].lstrip("v"), "restarted": running, "first": first})
                helper.say(row, f"{name}: installing {row['latest']}", "installing")
                result = pi.install(package, helper.device, allow_first_install=helper.settings["allowFirstInstall"], allow_downgrade=row["downgrade"])
            except (pi.InstallError, OSError) as failure:
                own_back = getattr(failure, "rolled_back", None)
                row["state"] = "failed" if own_back is False else "rolled_back" if own_back else "failed"
                row["error"] = getattr(failure, "code", "write_failed")
                row["unitRestored"] = own_back
                helper.say(row, f"{name}: {failure}")
                return finish_failed(helper, by_name, done, row["error"], name, own_back is not False)
            done.append({"name": name, "restarted": result["restarted"], "first": result["mode"] == "first"})
            write_journal(journal, manifest["name"], done, None)
            row["installed"], row["previous"], row["state"] = result["version"], result["previous"], "done"
            helper.say(row, f"{name}: {result['version']} is in place", "verifying")
        bad = wait_healthy(helper, before)
        if bad:
            helper.report["bundle"]["detail"] = f"not healthy after the installation: {', '.join(bad)}"[:200]
            print(f"HELPER=NOT_HEALTHY {', '.join(bad)}")
            return finish_failed(helper, by_name, done, "not_healthy_after", bad[0][:60])
        # the apps go last: they are handed out only once the programs they talk to are well
        for row in [r for r in wanted if r["kind"] == "app"]:
            app = row["name"][len("app-"):]
            row["state"] = "running"
            try:
                publish_app(helper, manifest, app)
            except OSError as failure:
                row["state"], row["error"] = "failed", "write_failed"
                helper.say(row, f"{row['name']}: {failure}")
                return finish_failed(helper, by_name, done, "write_failed", row["name"])
            row["installed"], row["state"] = row["latest"].lstrip("v"), "done"
            helper.say(row, f"{row['name']}: {row['installed']} is ready for the phones", "verifying")
        helper.report["state"] = "done"
        helper.save()
        journal.unlink(missing_ok=True)
        shutil.rmtree(opened, ignore_errors=True)
        return 0
    finally:
        stop.set()


def recover(helper: Any) -> list[str]:
    """Undoes a run that was cut before it ended. Returns the programs put back."""
    journal = paths(helper)[3]
    try:
        kept = json.loads(journal.read_text(encoding="utf-8"))
        done, pending = list(kept["done"]), kept.get("pending")
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        # empty or cut: nothing can be undone from it, but it is the only sign that a run did not end
        aside = journal.with_name(journal.name + ".damaged")
        os.replace(journal, aside)
        print(f"HELPER=WARNING the note of a run that was cut cannot be read (kept as {aside}): check the versions of the programs", flush=True)
        return []
    # the program that was being installed is put back only when the new release is the one in use
    if pending and helper.installed(pending["name"]) == pending["version"]:
        done.append(pending)
    for entry in reversed(done):
        print(f"HELPER=RECOVER {entry['name']} of the bundle {kept.get('bundle', '')} goes back: the run was cut", flush=True)
        helper.module.pi.go_back(helper.device, entry["name"], entry["restarted"], remove_link=entry["first"])
    journal.unlink(missing_ok=True)
    return [entry["name"] for entry in done]
