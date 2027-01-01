# Deployment contract of the installers

The `provisioning/install_*.sh` scripts put one program of the CM5 in place: they copy it into `/opt/hydra-umc/<component>`, install its systemd unit and reload systemd. The
deployment contract adds what an update needs and a first installation does not: keep what is installed now, restart the unit if it runs, check that it answers, and put the
earlier program back if it does not. It is versioned, so that an installer and the tool that runs it can tell whether they speak the same one.

## Contract 1

An installer that follows contract 1:

1. declares `DEPLOY_CONTRACT=1` and sources `provisioning/deploy_lib.sh`, after it has checked `--apply` and `root` and has set `TARGET`;
2. calls `deploy_begin <SERVICE> "$TARGET"` before it changes anything in the target (`<SERVICE>` is the repository it installs, for example `HYDRA-UMC-SERVER`);
3. calls `deploy_finish <SERVICE> "$TARGET"` after its last `systemctl daemon-reload`, so that the unit that gets restarted is the new one.

`deploy_lib.sh` then does the rest through `tools/deploy_tree.py`:

| Step | What happens |
| --- | --- |
| `deploy_begin` | The program that is installed now (everything in the target except the folders that hold state) is kept as a numbered release in `/opt/hydra-umc/.releases/<component>/releases/`, unless an identical one is already kept. Nothing in the target changes. If the copy cannot be made the installer stops before it installs anything. When an earlier installation was cut before `deploy_finish`, its copy is kept as the way back and is not replaced; `rollback` puts it back. |
| `deploy_finish` | The new program is kept as the current release. The same program as before: nothing else happens (`unchanged`). The unit is not running: it is left alone (`installed`; the operator enables it after review, as the installers say). The unit runs: `systemctl try-restart <unit>`, then the health route of the registry is polled (`http://127.0.0.1:<port><health_path>` from `provisioning/ports.yaml`, a 2xx on this machine; without a route, the unit has to be active) until it answers or `healthTimeoutS` passes. |
| It does not hold | The earlier program is put back in the target, the unit is restarted on it, and the installer ends with status 3. A first installation has nothing to go back to: it stays, and the status is 3 as well. |

The folders `data`, `models` and `workspace` of the target hold what the program writes; they are never kept, replaced or removed. A service user may write only in those
(`provisioning/install_plan.py --check` fails when an installer creates another folder owned by the service user).

### The Python SDK of the services that import it

A service that runs from `/opt/hydra-umc/<component>/src` cannot import `hydra_umc_sdk` unless the package is on its `PYTHONPATH`. The installers of the services named in
`needs_sdk` of `config/installer_generation.json` (today the semantic planner, which imports `hydra_umc_sdk.mcu_errors`) call `provide_sdk_python` and then
`verify_sdk_importable <module>...` after the build hook and BEFORE the program is copied. The first copies `HYDRA-UMC-SDK/clients/python/src/hydra_umc_sdk` (next to the other
repositories; `HYDRA_UMC_SDK_SOURCE` names another folder) to `/opt/hydra-umc/sdk-python` (`HYDRA_UMC_SDK_PYTHON_DIR`), owned by root and readable by everybody; the second
imports each module from that folder alone, as the service user, and ends the installer with status 2 when one cannot be imported, so a missing SDK stops the installation with
the earlier program in place. The unit of the service lists `/opt/hydra-umc/sdk-python` in its `PYTHONPATH`. `tools/verify_sdk_provision.py` proves all of it without root.

### The unit files go back with the program

`deploy_begin` also keeps the unit file of the service and its drop-in folder (`/etc/systemd/system/<unit>` and `<unit>.d`, `HYDRA_UMC_UNIT_DIR` names another folder) next to the kept
program. A deploy that does not hold, and the `rollback` command, put them back (a unit or a drop-in that only the new release had is removed), run `systemctl daemon-reload`
(`reloadCommand` in `deploy.json`) and then restart the unit, so the old program never runs with the new unit. `tools/verify_deploy_tree.py` covers it.

### Settings

`/opt/hydra-umc/.releases/deploy.json` (all optional; a value that is not valid is replaced by the default and said on the standard error):

| Key | Default | Meaning |
| --- | --- | --- |
| `keep` | 2 | Releases kept per component (2 to 100); the one in use and the previous one are never removed. |
| `healthTimeoutS` | 30 | Seconds to wait for the health check (1 to 600). |
| `healthIntervalS` | 1 | Seconds between two tries (0.1 to 30). |
| `restartCommand` | `systemctl try-restart {unit}` | Another way to restart; `{unit}`, `{component}`, `{version}`, `{release}`, `{target}` and `{root}` are replaced. No shell runs it. |
| `healthCommand` | empty | A command that exits 0 when the program is healthy; it replaces the route (use it for a service whose route needs a token). |
| `restartOnDeploy` | `true` | `false` keeps the new program but never restarts the unit. |
| `rollbackOnFailure` | `true` | `false` keeps the new program when it does not hold (the status is still 3). |

`HYDRA_UMC_DEPLOY=off` in the environment skips both steps for one run, and the installer behaves as it did before the contract.

## The program is prepared aside

An installer never writes the new program over the one in use. `hydra_stage_new` makes `$TARGET/.incoming`, the installer and its build hook fill it (`$STAGE`), and `hydra_stage_switch` then moves each file or folder into place with a rename, keeping the old one until all of them are in. A failure or a cut before the switch leaves the program as it was; the state folders (`data`, `models`, `workspace`) are never staged, and a switch that would touch them is refused. Services are restarted only after the switch. This is checked with temporary folders (`tools/verify_deploy_tree.py`), not yet with a power cut on a CM5.

## Running it

`hydra-umc-os` (written to `/usr/local/bin` by `install_cm5_base.sh --apply`) runs an installer by project:

```
hydra-umc-os plan [PROJECT]            the row of the table: installer, unit, port, health route, contract
hydra-umc-os deploy PROJECT [--apply]  without --apply it only says what it would run
hydra-umc-os rollback PROJECT          the previous program back, restart and health check when the unit runs
hydra-umc-os status [PROJECT]          the releases kept and the history
```

`deploy --apply` ends with one JSON line (`result`: `deployed`, `installed`, `installed-not-restarted`, `unchanged`, `rolled-back`, `failed`, `refused`) and exits 0, 3 (the unit did
not hold and the earlier program is back), 2 (refused: unknown project, no contract, a contract this tool does not support) or the status of the installer. This is what the updater
runs after it promotes a project (`HYDRA_UMC_UPDATER_OS_DEPLOY`, in the updater's own documentation).

When the updater is not root it runs the command through `sudo -n`. The rule for its account is `provisioning/sudoers.d/hydra-umc-updater` (generated by
`tools/make_updater_sudoers.py` from the install plan): one line per project, with the exact words `deploy PROJECT --apply` and no wildcard, so `rollback`, another
argument or another project is refused. `install_cm5_base.sh --apply` installs it, after `visudo -cf`, only when `HYDRA_UMC_INSTALL_UPDATER_SUDOERS=1`.

## The table and its versions

`provisioning/install_plan.json` is generated from the scripts (`python provisioning/install_plan.py`, checked by `--check`). Each row carries the contract the installer declares;
the file carries the contract the tool supports (`supported_contract`). `--check` fails when an installer that puts a unit in place neither follows the contract nor is listed
with the reason it does not (the agent of the node and the Wi-Fi setup service come from this repository and are not restarted by an installer).

A change that an installer written for contract 1 could not follow is contract 2: the lib and the command refuse an installer that declares another number, before anything is
installed, and the table says which installers have moved. Contract 1 is not changed in place.

## How the installers are produced

The `install_*.sh` of the programs that have a complete row in the table (repository, folder, user, units, contract 1) are generated, not edited: `python provisioning/generate_installers.py --replace`
writes them from `provisioning/install_plan.json` and `config/installer_generation.json`, so the guards, the service user, the program folder, the unit files, the project manifest and the calls
of the contract are the same in every one. What a program needs beyond that is a hook, `provisioning/build_hooks/<folder>.sh`, sourced as root after the service user and the folder exist and
before the shared copy step (compile, fetch the toolchain, install packages, create the settings file, lay out the workspace); it may define `hook_after_install`, which runs once the program
is installed, and it must not call `sudo`. `<folder>.preflight.sh` reads the options of the installer before the dry-run policy. `tools/verify_installer_generation.py` fails when a program that
needs a hook has none or when an installer differs from what the generator writes. The installers whose row is incomplete (the base system, the kiosk, the splash screen, the local agent, the
Wi-Fi setup, the industrial gateway, the technician, the vision streamer) keep their own script.

**The common `GET /health` is opened on the CM5 by the installer.** The Python services that carry the common health route (the anomaly detector, cognitive node, data lake, detection HEF, docs QA, production reports,
safety zones, semantic planner, vision node and visual servoing API) answer `404` on `GET /health` unless the operator opens it. The names under `health_open` in `config/installer_generation.json` get, from their
installer, the drop-in `/etc/systemd/system/<unit>.d/10-health-open.conf` with `Environment=HYDRA_UMC_<SERVICE>_HEALTH_OPEN=1`, so the route answers on loopback (and, from elsewhere, only with the bearer token of the
service) and the unit file of the repository stays closed anywhere else. The health path that the registry gives to the watchdog and the probes (`provisioning/ports.yaml`) is not changed by this.
**The installer of the safety zones proves that the account of the service can read its zones file before it installs anything.** The unit of HYDRA-UMC-SAFETY-ZONES runs as its own account, which cannot enter the shared `/etc/hydra-umc`, so its zones file lives in a folder of its own, `/etc/hydra-umc-safety-zones/zones.json` (systemd creates the folder for the unit, mode `0750`). The build hook `provisioning/build_hooks/safety-zones.sh` runs before the copy and before anything is restarted: it creates that folder when it is missing (owner root, group of the service, `0750`), asks the program that is about to be installed to copy the zones file of the earlier place once (`prepare-config`, never overwriting and never deleting), and runs `check-access` as the service account (`runuser -u hydra-umc-safety-zones`). When the account cannot read the file the installer prints `SAFETY_ZONES=REFUSED`, ends with status 2 and the program that runs now is not touched (the update tool reports `installer_failed` and restores the earlier program, which was never changed). The one case that does not stop it is a first installation: no zones file at all and the unit not running, which prints `SAFETY_ZONES=WAIT` (the service does not start without zones, which is the safe state). The shared `/etc/hydra-umc` is never changed by it. `tools/verify_safety_zones_install.py` proves it without root.

## What it does not do

* It does not deploy a signed package: that is `tools/deploy_release.py`, which keeps its own `releases/current` layout and is not wired to the units yet.
* It does not start a unit that is not running, and it does not enable anything.
* It has been run on a Linux host with systemd (a first installation, the same program again, a changed program with the unit running, and a health check that fails), not on
  the CM5.
