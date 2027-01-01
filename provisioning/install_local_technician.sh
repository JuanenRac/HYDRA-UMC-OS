#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - Install HYDRA-UMC-LOCAL-TECHNICIAN on the CM5
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Real gap found live: HYDRA-UMC-LOCAL-TECHNICIAN (family "Cognitive AI
# Node", parent HYDRA-UMC-COGNITIVE-NODE) has a real, tested CLI
# (`hydra-umc-local-technician`, see its own pyproject.toml
# [project.scripts]) but was never installed anywhere on this device,
# so it never showed up in STUDIO's own AI Family panel at all - not
# stale, genuinely invisible. Unlike every other project this repo
# installs, it declares no `service` block in its own manifest and has
# no systemd unit of its own (Fase 0 of six - a bounded, policy-gated
# CLI technician, not a standing daemon yet, see its own README
# Roadmap) - this script only ever drops its real source + manifest at
# a real host path, the same one every other project's manifest lives
# at, so GET /api/ecosystem/status's own discovery picks it up and
# reports it honestly as "not a service" (live: null), matching the
# same convention every other CLI/library-shaped project here already
# gets.
set -euo pipefail
# The audit journal (an append-only, hash-chained record of every tool request and its outcome, rotated by size: 5 MiB,
# 5 files) is ON by default: a request that cannot be recorded is not run, so the record is what makes the technician
# accountable. `--no-audit` (or HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT=off) leaves it off and takes the line out of an existing
# settings file; `--audit` is still accepted and means the same as the default. By hand: the line
#   HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT_LOG=/var/lib/hydra-umc-local-technician/audit.jsonl
# in /etc/hydra-umc-local-technician/local-technician.env (the CLI reads that file when it starts).
# The result of every tool is signed (HMAC-SHA256) with a key made when the device is installed: /etc/hydra-umc-local-technician/result.key,
# readable by root only, never in a repository, never replaced once it exists. ON by default; `--no-signing` (or
# HYDRA_UMC_LOCAL_TECHNICIAN_SIGNING=off) leaves the key out of the settings file, so results are not signed and the evidence package that
# asks for signatures refuses them; a key file that already exists is kept either way.
APPLY=0
AUDIT="${HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT:-on}"
SIGNING="${HYDRA_UMC_LOCAL_TECHNICIAN_SIGNING:-on}"
for arg in "$@"; do
  case "$arg" in
    --apply) APPLY=1 ;;
    --audit) AUDIT=on ;;
    --no-audit) AUDIT=off ;;
    --signing) SIGNING=on ;;
    --no-signing) SIGNING=off ;;
    *) echo "Unknown option: $arg (use --apply and, optionally, --no-audit and --no-signing)" >&2; exit 2 ;;
  esac
done
[[ "$AUDIT" == "on" || "$AUDIT" == "off" ]] || { echo "HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT must be on or off." >&2; exit 2; }
[[ "$SIGNING" == "on" || "$SIGNING" == "off" ]] || { echo "HYDRA_UMC_LOCAL_TECHNICIAN_SIGNING must be on or off." >&2; exit 2; }
[[ $APPLY -eq 1 ]] || { echo "Dry-run policy: rerun with --apply after review (the audit journal and the signature of the results are switched ON unless you add --no-audit / --no-signing)."; exit 0; }
[[ $EUID -eq 0 ]] || { echo "Run as root with sudo." >&2; exit 2; }

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SOURCE="$ROOT/HYDRA-UMC-LOCAL-TECHNICIAN"
TARGET=/opt/hydra-umc/local-technician

echo " ==============================================================="
echo "  HYDRA-UMC-OS - install_local_technician.sh"
echo "  Installs the real, policy-gated local AI technician CLI."
echo "  Copyright (C) 2026 JuanenRac (Electro Hobby 3D)"
echo "  <electrohobby3d@gmail.com> | GPL-3.0-or-later - see LICENSE"
echo " ==============================================================="

[[ -d "$SOURCE/src/hydra_umc_local_technician" ]] || {
  echo "HYDRA-UMC-LOCAL-TECHNICIAN source is incomplete: $SOURCE" >&2; exit 2;
}
command -v python3 >/dev/null || { echo "HYDRA-UMC-LOCAL-TECHNICIAN requires python3." >&2; exit 2; }

install -d -o root -g root -m 0755 "$TARGET"
# shellcheck source=deploy_lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/deploy_lib.sh"
hydra_stage_new "$TARGET"
cp -a "$SOURCE/src" "$STAGE/"
cp -a "$SOURCE/contracts" "$STAGE/"
chown -R root:root "$STAGE/src" "$STAGE/contracts"
chmod -R go-w "$STAGE/src" "$STAGE/contracts"
install -m 0644 "$SOURCE/hydra-umc.project.json" "$STAGE/hydra-umc.project.json"
hydra_stage_switch "$TARGET"
cat >/usr/local/bin/hydra-umc-local-technician <<'EOF'
#!/usr/bin/env sh
export PYTHONPATH=/opt/hydra-umc/local-technician/src
# optional settings, one NAME=value per line (see the comments in the file itself)
if [ -r /etc/hydra-umc-local-technician/local-technician.env ]; then
  set -a
  . /etc/hydra-umc-local-technician/local-technician.env
  set +a
fi
exec /usr/bin/python3 -m hydra_umc_local_technician.cli "$@"
EOF
chmod 0755 /usr/local/bin/hydra-umc-local-technician

SETTINGS_DIR=/etc/hydra-umc-local-technician
SETTINGS_FILE="$SETTINGS_DIR/local-technician.env"
AUDIT_DIR=/var/lib/hydra-umc-local-technician
AUDIT_LINE="HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT_LOG=$AUDIT_DIR/audit.jsonl"
install -d -o root -g root -m 0755 "$SETTINGS_DIR"
if [[ ! -f "$SETTINGS_FILE" ]]; then
  cat >"$SETTINGS_FILE" <<EOF
# Settings read by /usr/local/bin/hydra-umc-local-technician (NAME=value, no quotes needed).
#
# Audit journal: an append-only, hash-chained JSONL record of every tool request and its outcome, rotated at 5 MiB
# (5 rotated files kept); a request that cannot be recorded is not run. ON by default: the next line is the switch.
# To turn it off put a # in front of it (or install_local_technician.sh --no-audit); the directory must exist and be
# writable by whoever runs the CLI (the installer makes it):
# $AUDIT_LINE
# Check it with: hydra-umc-local-technician audit-verify
EOF
  chmod 0644 "$SETTINGS_FILE"
fi
if [[ "$AUDIT" == "on" ]]; then
  # only root (sudo) runs the technician on the CM5 today; widen the group by hand if that changes
  install -d -o root -g root -m 0750 "$AUDIT_DIR"
  if grep -q '^HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT_LOG=' "$SETTINGS_FILE"; then
    echo "The audit journal setting is already in $SETTINGS_FILE (left as it is)."
  else
    echo "$AUDIT_LINE" >>"$SETTINGS_FILE"
    echo "Audit journal ON: $AUDIT_DIR/audit.jsonl, rotated at 5 MiB (verify with: hydra-umc-local-technician audit-verify)."
  fi
else
  # the operator asked for no journal: take an active line out (a comment saying why stays), and never delete what was recorded
  if grep -q '^HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT_LOG=' "$SETTINGS_FILE"; then
    sed -i 's|^\(HYDRA_UMC_LOCAL_TECHNICIAN_AUDIT_LOG=.*\)$|# switched off by install_local_technician.sh --no-audit: \1|' "$SETTINGS_FILE"
  fi
  echo "Audit journal: OFF (--no-audit). To switch it on: rerun without --no-audit, or edit $SETTINGS_FILE. Records already written are kept."
fi
OS_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KEY_FILE="$SETTINGS_DIR/result.key"
KEY_LINE="HYDRA_UMC_LOCAL_TECHNICIAN_RESULT_KEY_FILE=$KEY_FILE"
if [[ "$SIGNING" == "on" ]]; then
  python3 "$OS_ROOT/provisioning/make_result_key.py" "$KEY_FILE"
  if grep -q '^HYDRA_UMC_LOCAL_TECHNICIAN_RESULT_KEY' "$SETTINGS_FILE"; then
    echo "A result key setting is already in $SETTINGS_FILE (left as it is)."
  else
    echo "$KEY_LINE" >>"$SETTINGS_FILE"
    echo "Result signing ON: results are signed with the key in $KEY_FILE (root only)."
  fi
else
  # the operator asked for no signing: take an active line out (a comment saying why stays); the key file is never deleted
  if grep -q '^HYDRA_UMC_LOCAL_TECHNICIAN_RESULT_KEY_FILE=' "$SETTINGS_FILE"; then
    sed -i 's|^\(HYDRA_UMC_LOCAL_TECHNICIAN_RESULT_KEY_FILE=.*\)$|# switched off by install_local_technician.sh --no-signing: \1|' "$SETTINGS_FILE"
  fi
  echo "Result signing: OFF (--no-signing). To switch it on: rerun without --no-signing. A key file that exists is kept."
fi
echo "Local-Technician installed - a real CLI (hydra-umc-local-technician), no standing service yet."
echo "Try: hydra-umc-local-technician --help"
