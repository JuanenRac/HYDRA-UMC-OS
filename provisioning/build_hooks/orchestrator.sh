#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - build_hooks/orchestrator.sh
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Compiles the Rust program on the device and installs the binary.
# Sourced by provisioning/install_orchestrator.sh as root, after the service user and $TARGET exist and before the shared copy step;
# never run on its own. Uses $ROOT, $SOURCE, $TARGET, $STAGE (where program files go, never $TARGET), $SVC_USER and $HERE of the installer. Safe to run again.

[[ -f "$SOURCE/Cargo.toml" ]] || { echo "HYDRA-UMC-ORCHESTRATOR source is incomplete: $SOURCE" >&2; exit 2; }
if ! command -v cargo >/dev/null; then
  apt-get update
  apt-get install -y cargo
fi
command -v cargo >/dev/null || { echo "cargo installed but still not on PATH." >&2; exit 2; }
source "$HERE/rust_toolchain.sh"
require_rust "$SOURCE" HYDRA-UMC-ORCHESTRATOR
hydra_cargo_in "$SOURCE" build --release --locked   # as the owner of the checkout, never as root (deploy_lib.sh)
install -m 0755 -o root -g root "$SOURCE/target/release/hydra-umc-orchestrator" "$STAGE/hydra-umc-orchestrator"

# The camera that tells whether a part is held. Which camera watches which robot and the classes of the model cannot be guessed, so it is set up
# only when they are given: HYDRA_UMC_GRASP_ROBOTS="arm-1=http://127.0.0.1:8094 arm-2=http://..." and HYDRA_UMC_GRASP_HELD_LABEL=part_held
# (optional: HYDRA_UMC_GRASP_EMPTY_LABEL, HYDRA_UMC_GRASP_MIN_CONFIDENCE, HYDRA_UMC_GRASP_MAX_AGE_MS). A configuration that is there is never changed.
if [[ -n "${HYDRA_UMC_GRASP_ROBOTS:-}" ]]; then
  GRASP_ARGS=(--held-label "${HYDRA_UMC_GRASP_HELD_LABEL:-}")
  for GRASP_ROBOT in $HYDRA_UMC_GRASP_ROBOTS; do GRASP_ARGS+=(--robot "$GRASP_ROBOT"); done
  if [[ -n "${HYDRA_UMC_GRASP_EMPTY_LABEL:-}" ]]; then GRASP_ARGS+=(--empty-label "$HYDRA_UMC_GRASP_EMPTY_LABEL"); fi
  if [[ -n "${HYDRA_UMC_GRASP_MIN_CONFIDENCE:-}" ]]; then GRASP_ARGS+=(--min-confidence "$HYDRA_UMC_GRASP_MIN_CONFIDENCE"); fi
  if [[ -n "${HYDRA_UMC_GRASP_MAX_AGE_MS:-}" ]]; then GRASP_ARGS+=(--max-age-ms "$HYDRA_UMC_GRASP_MAX_AGE_MS"); fi
  hydra_etc_dir
  python3 "$HERE/device_defaults.py" grasp-camera "${GRASP_ARGS[@]}" --apply
else
  echo "Orchestrator: no grip camera given. A mission is completed only with a verified grip: set it up with provisioning/device_defaults.py grasp-camera."
fi
