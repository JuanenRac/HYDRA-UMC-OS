#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - Reversible CM5 state backup and restore utility
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Creates/restores only HYDRA-UMC state. --apply is required for writes.
set -euo pipefail

ACTION="${1:-}"
ARCHIVE="${2:-}"
APPLY="${3:-}"
[[ "$ACTION" == backup || "$ACTION" == restore ]] || { echo "Usage: $0 <backup|restore> <archive.tar.gz> [--apply]" >&2; exit 2; }
[[ -n "$ARCHIVE" ]] || { echo "An archive path is required." >&2; exit 2; }
[[ -z "$APPLY" || "$APPLY" == --apply ]] || { echo "Unknown option: $APPLY" >&2; exit 2; }
[[ $EUID -eq 0 || -n "${HYDRA_UMC_RECOVERY_ROOT:-}" ]] || { echo "Run as root with sudo." >&2; exit 2; }

echo " ==============================================================="
echo "  HYDRA-UMC-OS - cm5_recovery.sh"
echo "  Backs up or restores only HYDRA-UMC configuration and state."
echo "  Copyright (C) 2026 JuanenRac (Electro Hobby 3D)"
echo "  <electrohobby3d@gmail.com> | GPL-3.0-or-later - see LICENSE"
echo " ==============================================================="
if [[ "$APPLY" != --apply ]]; then
  echo "[dry-run] $ACTION $ARCHIVE"
  echo "No files or services will be changed. Re-run with --apply after review."
  exit 0
fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCOPE="$HERE/recovery_scope.py"
[[ -f "$SCOPE" ]] || { echo "recovery_scope.py is missing next to this script." >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 is required (it computes the scope and copies the databases)." >&2; exit 2; }
# HYDRA_UMC_RECOVERY_ROOT names another root (the tests use it); on a device it is /.
RECOVERY_ROOT="${HYDRA_UMC_RECOVERY_ROOT:-/}"

if [[ "$ACTION" == backup ]]; then
  # A folder that is already there keeps its mode (it may be /tmp, or the home of the person who asked); only a folder made here is private.
  ARCHIVE_DIR="$(dirname "$ARCHIVE")"
  [[ -d "$ARCHIVE_DIR" ]] || install -d -m 0700 "$ARCHIVE_DIR"
  umask 077
  # The scope is what is installed (configuration, state, the data folder of every program, units, polkit rules), not a fixed list.
  mapfile -t PATHS < <(python3 "$SCOPE" list --root "$RECOVERY_ROOT")
  # The work files live next to the archive (a folder this script just made private), not in a shared /tmp that may not be writable.
  STAGE="$(mktemp -d "$ARCHIVE.stage.XXXXXX")"
  PLAIN="$(mktemp "$ARCHIVE.plain.XXXXXX")"
  trap 'rm -rf "$STAGE"; rm -f "$PLAIN"' EXIT
  # SQLite databases: a consistent copy of each one (the backup API), never the live file that a service may be writing.
  SNAPSHOT_STATUS=0
  python3 "$SCOPE" snapshot --root "$RECOVERY_ROOT" --stage "$STAGE" >"$STAGE.list" || SNAPSHOT_STATUS=$?
  mapfile -t STAGED <"$STAGE.list"
  rm -f "$STAGE.list"
  if [[ "$SNAPSHOT_STATUS" -ne 0 && "$SNAPSHOT_STATUS" -ne 3 ]]; then
    echo "CM5_RECOVERY=FAIL the databases could not be copied (status $SNAPSHOT_STATUS): no archive was written." >&2
    exit 1
  fi
  # Only a database that was really copied is left out of the first pass; a damaged one goes in as the file it is.
  EXCLUDES=()
  for copied in "${STAGED[@]}"; do
    [[ -n "$copied" ]] && EXCLUDES+=("--exclude=$copied" "--exclude=$copied-wal" "--exclude=$copied-shm" "--exclude=$copied-journal")
  done
  [[ ${#PATHS[@]} -gt 0 && -n "${PATHS[0]}" ]] || { echo "Nothing of HYDRA-UMC is installed under $RECOVERY_ROOT: nothing to back up." >&2; exit 2; }
  tar --create --force-local --file "$PLAIN" --numeric-owner --ignore-failed-read "${EXCLUDES[@]}" -C "$RECOVERY_ROOT" "${PATHS[@]}"
  if [[ ${#STAGED[@]} -gt 0 && -n "${STAGED[0]}" ]]; then
    tar --append --force-local --file "$PLAIN" --numeric-owner -C "$STAGE" "${STAGED[@]}"
  fi
  gzip -c "$PLAIN" >"$ARCHIVE"
  chmod 0600 "$ARCHIVE"
  if [[ "$SNAPSHOT_STATUS" -eq 3 ]]; then
    echo "CM5_RECOVERY=PARTIAL action=backup archive=$ARCHIVE paths=${#PATHS[@]} databases=${#STAGED[@]} (a database is damaged, see above: its file is in the archive as it is)" >&2
    exit 3
  fi
  echo "CM5_RECOVERY=PASS action=backup archive=$ARCHIVE paths=${#PATHS[@]} databases=${#STAGED[@]}"
  exit 0
fi

[[ -f "$ARCHIVE" ]] || { echo "Archive not found: $ARCHIVE" >&2; exit 2; }
LISTING="$(tar --list --force-local --gzip --file "$ARCHIVE")"
if ! printf '%s\n' "$LISTING" | python3 "$SCOPE" check-members; then
  echo "Refusing the archive (see the reason above)." >&2
  exit 2
fi
# Every running HYDRA-UMC service is stopped before its files are replaced (the databases most of all); none is started again here.
# Another root (the tests) holds no running service of this machine, so systemd is left alone then.
USE_SYSTEMD=false
if [[ "$RECOVERY_ROOT" == / ]] && command -v systemctl >/dev/null 2>&1; then USE_SYSTEMD=true; fi
if $USE_SYSTEMD; then
  systemctl list-units 'hydra-umc-*.service' --state=active --no-legend --plain 2>/dev/null | awk '{print $1}' | xargs -r systemctl stop 2>/dev/null || true
fi
# A -wal or -shm file left by the old database would be replayed over the restored one.
printf '%s\n' "$LISTING" | python3 "$SCOPE" drop-sidecars --root "$RECOVERY_ROOT"
tar --extract --force-local --gzip --file "$ARCHIVE" --numeric-owner -C "$RECOVERY_ROOT"
if $USE_SYSTEMD; then systemctl daemon-reload; fi
echo "CM5_RECOVERY=PASS action=restore archive=$ARCHIVE services=stopped"
echo "Review configuration, then enable services manually and run verify_cm5_runtime.sh."
