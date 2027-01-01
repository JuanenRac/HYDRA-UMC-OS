#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - Local package-free diagnostics agent installer
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
set -euo pipefail

APPLY=false
[[ "${1:-}" == "--apply" ]] && APPLY=true
[[ $EUID -eq 0 ]] || { echo "Run as root with sudo." >&2; exit 2; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=deploy_lib.sh
source "$ROOT/provisioning/deploy_lib.sh"
TARGET=/opt/hydra-umc/os-agent
SERVICE_USER=hydra-umc-agent

run() { if $APPLY; then "$@"; else printf '[dry-run] '; printf '%q ' "$@"; printf '\n'; fi; }
if $APPLY && ! id -u "$SERVICE_USER" >/dev/null 2>&1; then
  echo "Missing $SERVICE_USER. Run provisioning/first_boot.sh --apply first." >&2
  exit 2
fi
run install -d -o root -g root -m 0755 "$TARGET"
run hydra_etc_dir
# prepared apart and swapped in with a rename, so that a cut never leaves half an agent
STAGE="$TARGET/.incoming"
run hydra_stage_new "$TARGET"
run cp -a "$ROOT/agent/src/hydra_umc_os" "$STAGE/"
run chown -R root:root "$STAGE/hydra_umc_os"
run chmod -R go-w "$STAGE/hydra_umc_os"
run install -m 0644 "$ROOT/hydra-umc.project.json" "$STAGE/hydra-umc.project.json"
run hydra_stage_switch "$TARGET"
# the backups that root restores live in a folder of root alone, not in one the account of the agent owns
run install -d -o root -g root -m 0700 /var/lib/hydra-umc-rollback
run python3 "$ROOT/provisioning/rollback.py" backup /etc/systemd/system/hydra-umc-agent.service \
  --backup-dir /var/lib/hydra-umc-rollback --manifest /var/lib/hydra-umc-rollback/manifest.json
run install -m 0644 "$ROOT/systemd/hydra-umc-agent.service" /etc/systemd/system/hydra-umc-agent.service
# Real bug found live: every install_*.sh here updated the deployed
# build/binary but never this project's OWN hydra-umc.project.json -
# GET /api/ecosystem/status (STUDIO's own Services/AI Family panels)
# reads THIS file for name/version/maturity/family, so every one of
# them kept reporting whatever version happened to be here from the
# very first install, forever, no matter how many real updates
# followed. $ROOT here is HYDRA-UMC-OS's own checkout root (this repo
# installs its own agent, no separate sibling $SOURCE to read from). The
# manifest goes in with the program, by the same switch above.
if $APPLY && [[ ! -f /etc/hydra-umc/config.json ]]; then
  install -m 0640 -o root -g "$SERVICE_USER" "$ROOT/config/hydra-umc-os.example.json" /etc/hydra-umc/config.json
fi
if $APPLY; then
  cat >/usr/local/bin/hydra-umc-agent <<'EOF'
#!/usr/bin/env sh
export PYTHONPATH=/opt/hydra-umc/os-agent
exec /usr/bin/python3 -m hydra_umc_os.agent "$@"
EOF
  chmod 0755 /usr/local/bin/hydra-umc-agent
fi
# The optional probes of the diagnostics need two device nodes that PrivateDevices=true hides: a drop-in only while they are switched on in the configuration.
run python3 "$ROOT/tools/make_agent_probes_dropin.py" --config /etc/hydra-umc/config.json --out /etc/systemd/system/hydra-umc-agent.service.d/20-probes.conf
run systemctl daemon-reload
echo "Agent installed. Review config, then enable manually: systemctl enable --now hydra-umc-agent"
