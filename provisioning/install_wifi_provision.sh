#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - WiFi first-contact provisioning installer
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Installs provisioning/wifi_provision.py to /opt/hydra-umc/wifi-provision/
# (same real install-root convention as install_local_agent.sh's own
# /opt/hydra-umc/os-agent) and the hydra-umc-wifi-provision.service unit.
# Does NOT enable/start it - same "review config, then enable manually"
# posture install_local_agent.sh already uses, doubly warranted here
# since this unit can bring up a real, over-the-air-reachable access
# point: its password and a one-time setup code are generated per device on the first
# start (see the notes printed at the end), never taken from the source code.
set -euo pipefail

APPLY=false
[[ "${1:-}" == "--apply" ]] && APPLY=true
[[ $EUID -eq 0 ]] || { echo "Run as root with sudo." >&2; exit 2; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET=/opt/hydra-umc/wifi-provision

run() { if $APPLY; then "$@"; else printf '[dry-run] '; printf '%q ' "$@"; printf '\n'; fi; }

run install -d -o root -g root -m 0755 "$TARGET"
run install -m 0755 "$ROOT/provisioning/wifi_provision.py" "$TARGET/wifi_provision.py"
run install -m 0644 "$ROOT/provisioning/secret_output.py" "$TARGET/secret_output.py"
run install -m 0644 "$ROOT/provisioning/device_identity.py" "$TARGET/device_identity.py"
# the version of what is installed, which the root helper reads to know whether a package of this program is newer
run install -m 0644 "$ROOT/hydra-umc.project.json" "$TARGET/hydra-umc.project.json"
# the backups that root restores live in a folder of root alone, not in one the account of the agent owns
run install -d -o root -g root -m 0700 /var/lib/hydra-umc-rollback
run python3 "$ROOT/provisioning/rollback.py" backup /etc/systemd/system/hydra-umc-wifi-provision.service \
  --backup-dir /var/lib/hydra-umc-rollback --manifest /var/lib/hydra-umc-rollback/manifest.json
run install -m 0644 "$ROOT/systemd/hydra-umc-wifi-provision.service" /etc/systemd/system/hydra-umc-wifi-provision.service
run systemctl daemon-reload

echo "WiFi provisioning installed."
echo "The setup network's password and a one-time setup code are generated for THIS device on its first start"
echo "(nothing is taken from the source code). They are kept in /var/lib/hydra-umc/wifi-provision/credentials.json"
echo "(root only, mode 0600) and the journal receives only that path, never the values. To write them on the device label:"
echo "  sudo cat /var/lib/hydra-umc/wifi-provision/credentials.json"
echo "To rotate them, stop the service, move that file away and start it again (new values are generated)."
echo "For a device without a screen you may turn print_once on (print_once = true in /etc/hydra-umc/provisioning.conf,"
echo "or HYDRA_UMC_PRINT_ONCE=1 in /etc/hydra-umc/wifi-provision.env): the values are then also printed once, when generated:"
echo "  journalctl -u hydra-umc-wifi-provision | grep WIFI_PROVISION=CREDENTIALS"
echo "The setup network stays open for 30 minutes after each start (HYDRA_UMC_AP_WINDOW_S in"
echo "/etc/hydra-umc/wifi-provision.env changes it); the form asks for the setup code."
echo "Then: systemctl enable --now hydra-umc-wifi-provision"
