#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - build_hooks/server.sh
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Checks the build and the Node.js version, creates the settings file with its secrets (never printed), installs the built dashboard with its production dependencies and the polkit rules.
# Sourced by provisioning/install_server.sh as root, after the service user and $TARGET exist and before the shared copy step;
# never run on its own. Uses $ROOT, $SOURCE, $TARGET, $STAGE (where program files go, never $TARGET), $SVC_USER and $HERE of the installer. Safe to run again.

[[ -d "$SOURCE/dist" && -d "$SOURCE/public" && -f "$SOURCE/package.json" && -f "$SOURCE/package-lock.json" ]] || { echo "HYDRA-UMC-SERVER build is incomplete: $SOURCE" >&2; exit 2; }
[[ -n "$(find "$SOURCE/public/models" -iname '*.stl' -print -quit 2>/dev/null)" ]] || { echo "The frontend in $SOURCE/public has no 3D models. Run: node HYDRA-UMC-STUDIO/scripts/mesh_pack.mjs ensure --source auto (offline: copy the package to ~/.cache/hydra-umc/meshes or set HYDRA_UMC_MESH_PACKAGE), then HYDRA-UMC-SERVER/build-frontend.sh, then rerun this." >&2; exit 2; }
OS_ROOT="$(cd "$HERE/.." && pwd)"
hydra_etc_dir   # deploy_lib.sh, sourced by the installer: one mode for the shared folder
python3 "$OS_ROOT/provisioning/generate_secrets.py" /etc/hydra-umc/server.env --create-from "$OS_ROOT/provisioning/server.env.example" --apply --adopt "HYDRA_UMC_VOICE_UI_TOKEN=/etc/hydra-umc/voice-ui.env:HYDRA_UMC_VOICE_UI_TOKEN" --mirror "HYDRA_UMC_VOICE_UI_TOKEN=/etc/hydra-umc/voice-ui.env:HYDRA_UMC_VOICE_UI_TOKEN" --ensure HYDRA_UMC_VOICE_UI_RESULT_KEY --adopt "HYDRA_UMC_VOICE_UI_RESULT_KEY=/etc/hydra-umc/voice-ui.env:HYDRA_UMC_VOICE_UI_RESULT_KEY" --mirror "HYDRA_UMC_VOICE_UI_RESULT_KEY=/etc/hydra-umc/voice-ui.env:HYDRA_UMC_VOICE_UI_RESULT_KEY" --ensure HYDRA_UMC_VOICE_CONFIRM_REQUIRE_SIGNATURE=1
python3 "$OS_ROOT/provisioning/generate_secrets.py" /etc/hydra-umc/server.env --check || { echo "Fix /etc/hydra-umc/server.env (no example value, secrets long enough) and rerun." >&2; exit 2; }
# the token of the spi_bridge: made here once, in a file of its own, and the same line in server.env (never printed)
python3 "$OS_ROOT/provisioning/device_defaults.py" spi-bridge --apply
command -v node >/dev/null || { echo "HYDRA-UMC-SERVER requires Node.js 20 or later." >&2; exit 2; }
command -v npm >/dev/null || { echo "HYDRA-UMC-SERVER requires npm from the same supported Node.js installation." >&2; exit 2; }
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[[ "$NODE_MAJOR" =~ ^[0-9]+$ && "$NODE_MAJOR" -ge 20 ]] || { echo "HYDRA-UMC-SERVER requires Node.js 20 or later; found $(node --version)." >&2; exit 2; }
chown root:"$SVC_USER" /etc/hydra-umc/server.env
chmod 0640 /etc/hydra-umc/server.env
# prepared apart: npm ci needs the network, and a failure or a cut here must leave the program in use as it is
cp -a "$SOURCE/dist" "$SOURCE/public" "$SOURCE/package.json" "$SOURCE/package-lock.json" "$STAGE/"
# shellcheck disable=SC2046
( cd "$STAGE" && npm ci --omit=dev $(hydra_npm_install_flags) )
install -d -m 0755 /etc/polkit-1/rules.d
install -m 0644 "$OS_ROOT/provisioning/polkit/49-hydra-umc-server-power.rules" /etc/polkit-1/rules.d/49-hydra-umc-server-power.rules
install -m 0644 "$OS_ROOT/provisioning/polkit/50-hydra-umc-server-service-control.rules" /etc/polkit-1/rules.d/50-hydra-umc-server-service-control.rules

# the scheduled backup: it waits for a passphrase the owner writes, and does nothing without it
hook_after_install() {
  install -D -m 0755 "$HERE/backup_settings.sh" /usr/local/lib/hydra-umc/backup_settings.sh
  install -m 0644 "$HERE/backup_stage.py" /usr/local/lib/hydra-umc/backup_stage.py
  install -m 0644 "$HERE/../systemd/hydra-umc-backup.service" /etc/systemd/system/hydra-umc-backup.service
  install -m 0644 "$HERE/../systemd/hydra-umc-backup.timer" /etc/systemd/system/hydra-umc-backup.timer
  systemctl daemon-reload
  systemctl enable --now hydra-umc-backup.timer
}
