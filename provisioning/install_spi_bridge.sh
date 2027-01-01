#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - install_spi_bridge.sh (the spi_bridge of HYDRA-UMC, from its checkout next to this one)
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# The spi_bridge is the program of the CM5 that talks to the controller board: it flashes it for HYDRA-UMC-SERVER and passes it the heartbeat
# of HYDRA-UMC-SAFETY-ZONES. This copies it to /opt/hydra-umc/spi-bridge, installs its unit and gives it a token (shared with the server).
# It never enables the unit: the GPIO line of DATA_READY and the key of the tool bootloaders belong to this machine and are put by hand.
# Safe to run again. Settings, for the tests: HYDRA_UMC_SPI_SOURCE, HYDRA_UMC_SPI_TARGET, HYDRA_UMC_UNIT_DIR, HYDRA_UMC_ETC_DIR.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPLY=0
for arg in "$@"; do if [[ "$arg" == "--apply" ]]; then APPLY=1; fi; done
[[ $APPLY -eq 1 ]] || { echo "Dry-run policy: rerun with --apply after review."; exit 0; }
[[ $EUID -eq 0 ]] || { echo "Run as root with sudo." >&2; exit 2; }

ROOT="$(cd "$HERE/../.." && pwd)"
SOURCE="${HYDRA_UMC_SPI_SOURCE:-$ROOT/HYDRA-UMC/src/cm5_host/spi_bridge}"
TARGET="${HYDRA_UMC_SPI_TARGET:-/opt/hydra-umc/spi-bridge}"
UNIT_DIR="${HYDRA_UMC_UNIT_DIR:-/etc/systemd/system}"
ETC_DIR="${HYDRA_UMC_ETC_DIR:-/etc/hydra-umc}"
UNIT=hydra-umc-spi-bridge.service
SVC_USER=hydra-umc-spi

[[ -d "$SOURCE/spi_bridge" && -f "$SOURCE/systemd/$UNIT" ]] || { echo "The spi_bridge source is incomplete: $SOURCE (check out HYDRA-UMC next to HYDRA-UMC-OS)" >&2; exit 2; }
command -v python3 >/dev/null || { echo "The spi_bridge requires python3." >&2; exit 2; }
python3 -c 'import spidev, gpiod; gpiod.request_lines' 2>/dev/null || { echo "The spi_bridge needs spidev and libgpiod 2: install the packages python3-spidev and python3-libgpiod with the package manager first. Nothing was installed." >&2; exit 2; }

# shellcheck source=deploy_lib.sh
source "$HERE/deploy_lib.sh"
for group in spi gpio; do getent group "$group" >/dev/null 2>&1 || groupadd --system "$group"; done
if ! id -u "$SVC_USER" >/dev/null 2>&1; then
  useradd --system --home "$TARGET" --no-create-home --shell /usr/sbin/nologin "$SVC_USER"
fi
hydra_etc_dir "$ETC_DIR"
install -d -o root -g root -m 0755 "$TARGET"
hydra_stage_new "$TARGET"
cp -a "$SOURCE/spi_bridge" "$STAGE/"
find "$STAGE/spi_bridge" -name __pycache__ -type d -prune -exec rm -rf {} +
chown -R root:root "$STAGE/spi_bridge"
chmod -R go-w "$STAGE/spi_bridge"
hydra_stage_switch "$TARGET"

# one token, in spi-bridge.env and (when the server is installed) in server.env; never printed, a line that is there is never changed
python3 "$HERE/device_defaults.py" spi-bridge --apply --spi-env "$ETC_DIR/spi-bridge.env" --server-env "$ETC_DIR/server.env"
if [[ -f "$ETC_DIR/server.env" ]] && ! grep -q '^HYDRA_UMC_SPI_BRIDGE_URL=' "$ETC_DIR/server.env"; then
  printf 'HYDRA_UMC_SPI_BRIDGE_URL=http://127.0.0.1:8765\n' >> "$ETC_DIR/server.env"
  echo "Server: HYDRA_UMC_SPI_BRIDGE_URL added to $ETC_DIR/server.env (restart hydra-umc-server to use it)."
fi

install -m 0644 "$SOURCE/systemd/$UNIT" "$UNIT_DIR/$UNIT"
systemctl daemon-reload
systemctl try-restart "$UNIT"
echo "spi_bridge installed. Before enabling it:"
echo "  1. add HYDRA_UMC_SPI_GPIO_CHIP=/dev/gpiochipN and HYDRA_UMC_SPI_GPIO_LINE=N (the DATA_READY line of your wiring) to $ETC_DIR/spi-bridge.env"
echo "  2. put the key of the tool bootloaders (32 bytes or 64 hexadecimal characters) in $ETC_DIR/spi-bridge.hmac, owner root, mode 0600"
echo "  3. sudo systemctl enable --now hydra-umc-spi-bridge"
