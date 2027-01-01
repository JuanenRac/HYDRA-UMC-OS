#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - Install the HDMI kiosk: animated splash, then STUDIO fullscreen
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Plymouth (install_splashscreen.sh) cannot play this project's real splash
# animation - it only renders static raster frames or its own tiny scripting
# language, never inline SVG/CSS/SMIL. HYDRA_UMC_SPLASHSCREEN.svg's motion
# (its own <animate>/<animateTransform> elements and @keyframes) only plays
# back faithfully inside a real browser engine. So this script boots a
# minimal X11 session running exactly one thing - Chromium in kiosk mode -
# that shows the actual SVG file first (untouched, not re-implemented) and
# then hands off to HYDRA-UMC-SERVER's own STUDIO UI once it responds, both
# in the same fullscreen window. This is the only HDMI kiosk of the ecosystem.
#
# Usage: install_kiosk.sh [--apply] [--screen hdmi|dsi|none] [--session x11|wayland]
# The session is x11 (the default: X11 with openbox and picom, tuned on the device) or wayland (cage, a Wayland compositor that runs one
# program fullscreen, with Chromium on Wayland; no X server, no window manager, no compositing manager). The choice also comes from
# HYDRA_KIOSK_SESSION. Both run as the same locked account and show the same splash and STUDIO.
# Which local screen the CM5 drives is one setting (provisioning/local_screen.sh):
# hdmi (the default) is this kiosk, dsi leaves tty1 to the app of HYDRA-UMC-DSI
# and none leaves it to nobody. This script installs only for hdmi; for the other
# two it hands tty1 back, so the two kiosks never claim the console together.
set -euo pipefail
APPLY=false
SCREEN_REQUEST=""
SESSION_REQUEST=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply) APPLY=true ;;
    --screen)
      shift
      SCREEN_REQUEST="${1:-}"
      [[ -n "$SCREEN_REQUEST" ]] || { echo "--screen needs hdmi, dsi or none." >&2; exit 2; }
      ;;
    --session)
      shift
      SESSION_REQUEST="${1:-}"
      [[ -n "$SESSION_REQUEST" ]] || { echo "--session needs x11 or wayland." >&2; exit 2; }
      ;;
    *) echo "Unknown option: $1 (use --apply, --screen hdmi|dsi|none and/or --session x11|wayland)." >&2; exit 2 ;;
  esac
  shift
done
[[ $EUID -eq 0 ]] || { echo "Run as root with sudo." >&2; exit 2; }
SESSION="${SESSION_REQUEST:-${HYDRA_KIOSK_SESSION:-x11}}"
case "$SESSION" in x11|wayland) ;; *) echo "The session must be x11 or wayland (got: $SESSION)." >&2; exit 2 ;; esac
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# The session on the HDMI screen runs as its OWN account, hydra-umc-kiosk: no sudo, no password, no SSH key. It used to
# autologin as the administrator who ran this script and run the browser as them, so anyone with a keyboard on the
# screen, or anyone who found a way out of the browser, had the session of the administrator. HYDRA_KIOSK_USER names
# another existing account to use instead (it is then the operator's own decision).
KIOSK_USER="${HYDRA_KIOSK_USER:-hydra-umc-kiosk}"
PREVIOUS_KIOSK_USER="${SUDO_USER:-}"
KIOSK_DIR=/opt/hydra-umc/kiosk
SYSTEMD_DIR="${HYDRA_SYSTEMD_DIR:-/etc/systemd/system}"
BOOT_CONFIG=/boot/firmware/config.txt
BOOT_CMDLINE=/boot/firmware/cmdline.txt
run() { if $APPLY; then "$@"; else printf '[dry-run] '; printf '%q ' "$@"; printf '\n'; fi; }

echo " ==============================================================="
echo "  HYDRA-UMC-OS - install_kiosk.sh"
echo "  HDMI kiosk: HYDRA_UMC_SPLASHSCREEN.svg, then STUDIO fullscreen."
echo "  Copyright (C) 2026 JuanenRac (Electro Hobby 3D)"
echo "  <electrohobby3d@gmail.com> | GPL-3.0-or-later - see LICENSE"
echo " ==============================================================="

# --- local screen begin
# One local screen at a time: the HDMI kiosk here and the DSI app (cage) both want tty1 and the seat of the console.
# --screen saves the choice; without it the saved one (or HYDRA_LOCAL_SCREEN, or hdmi) is used.
LOCAL_SCREEN_LIB="${LOCAL_SCREEN_LIB:-$ROOT/provisioning/local_screen.sh}"
# shellcheck source=local_screen.sh
source "$LOCAL_SCREEN_LIB"
[[ -z "$SCREEN_REQUEST" ]] || HYDRA_LOCAL_SCREEN="$SCREEN_REQUEST"
SCREEN="$(local_screen_read)" || exit 2
echo "local screen: $SCREEN"
if [[ -n "$SCREEN_REQUEST" ]]; then
  if $APPLY; then
    local_screen_write "$SCREEN"
    echo "saved HYDRA_LOCAL_SCREEN=$SCREEN in $HYDRA_LOCAL_SCREEN_FILE"
  else
    echo "[dry-run] save HYDRA_LOCAL_SCREEN=$SCREEN in $HYDRA_LOCAL_SCREEN_FILE"
  fi
fi
if [[ "$SCREEN" != hdmi ]]; then
  # Not the HDMI kiosk: take back the autologin it put on tty1 (the account and the files stay), and install nothing.
  run rm -f "$SYSTEMD_DIR/getty@tty1.service.d/hydra-umc-autologin.conf"
  run systemctl daemon-reload
  if [[ "$SCREEN" == none ]]; then
    # No local screen at all: the DSI app does not keep tty1 either, and a plain login prompt is the console again.
    if [[ -f "$SYSTEMD_DIR/hydra-umc-dsi.service" ]]; then run systemctl disable --now hydra-umc-dsi.service || true; fi
    run systemctl enable getty@tty1.service || true
    echo "No local screen: the HDMI kiosk is not installed and the DSI app is switched off."
  else
    echo "The DSI screen is chosen: the HDMI kiosk is not installed. Run kiosk/install_kiosk.sh --screen dsi of HYDRA-UMC-DSI to install the app."
  fi
  exit 0
fi
# The HDMI kiosk is chosen: the DSI app (cage) must not keep tty1, and the console login service is needed again.
if [[ -f "$SYSTEMD_DIR/hydra-umc-dsi.service" ]]; then run systemctl disable --now hydra-umc-dsi.service || true; fi
run systemctl enable getty@tty1.service || true
# --- local screen end
echo "kiosk session: $SESSION"

run apt-get update
if [[ "$SESSION" == wayland ]]; then
  # cage runs the one program fullscreen on the display itself (no X server, no window manager, no compositing manager)
  run apt-get install -y --no-install-recommends cage chromium
else
  run apt-get install -y --no-install-recommends \
    xserver-xorg x11-xserver-utils xinit openbox picom chromium unclutter
fi

# --- kiosk user begin
# The dedicated account: a normal (non-system) user so that login(1) and logind give it the seat of the console, with
# a login shell (agetty --autologin starts it), no password (locked: it cannot be used from SSH or from a text login
# prompt), no sudo, and only the groups the screen needs. An account that already exists is left as it is, except that
# it is not given anything more.
if ! id -u "$KIOSK_USER" > /dev/null 2>&1; then
  run useradd --create-home --home-dir "/var/lib/$KIOSK_USER" --shell /bin/bash --comment "HYDRA-UMC HDMI kiosk" "$KIOSK_USER"
  run passwd --lock "$KIOSK_USER"
fi
for group in video render input; do
  getent group "$group" > /dev/null 2>&1 && run usermod --append --groups "$group" "$KIOSK_USER"
done
if $APPLY; then
  KIOSK_HOME="$(getent passwd "$KIOSK_USER" | cut -d: -f6)"
else
  KIOSK_HOME="$(getent passwd "$KIOSK_USER" 2>/dev/null | cut -d: -f6 || true)"
  KIOSK_HOME="${KIOSK_HOME:-/var/lib/$KIOSK_USER}"
fi
[[ -n "$KIOSK_HOME" ]] || { echo "Cannot resolve a home directory for $KIOSK_USER" >&2; exit 2; }
echo "kiosk user: $KIOSK_USER (home $KIOSK_HOME)"
# --- kiosk user end

# GPU memory split: harmless to set, but real testing on this device showed
# it is not the relevant knob here - this image already ships
# dtoverlay=vc4-kms-v3d (full KMS), which sources GPU memory from a CMA
# reservation rather than the legacy VideoCore split gpu_mem= controls, so
# vcgencmd get_mem gpu staying low is expected and not a problem by itself.
# Idempotent: only appends if no gpu_mem line exists yet, never edits an
# operator's own existing value.
if $APPLY; then
  if [[ -f "$BOOT_CONFIG" ]] && ! grep -q '^gpu_mem=' "$BOOT_CONFIG"; then
    printf '\n# HYDRA-UMC-OS kiosk: GPU memory for the Chromium kiosk session\ngpu_mem=128\n' >> "$BOOT_CONFIG"
    echo "gpu_mem=128 appended to $BOOT_CONFIG (takes effect on next reboot)"
  fi
else
  echo "[dry-run] append gpu_mem=128 to $BOOT_CONFIG unless a gpu_mem= line already exists"
fi

# Real complaint from watching this device boot with a monitor attached,
# tracked down across MANY rounds of live testing - each one looked like a
# leftover "boot log" until actually read/photographed on the physical
# screen, and turned out to be a completely different, unrelated source
# every time:
#
# 1. With no "quiet"/"splash" at all, the kernel and every systemd unit
#    print their normal boot log straight onto tty1. quiet/splash/
#    logo.nologo/loglevel=0/vt.global_cursor_default=0 address the basics
#    (loglevel=0, not the usual 3 - real driver-probe warnings on this
#    device, e.g. dwc2/brcm-pcie regulator notices, still printed at
#    loglevel=3); systemd.show_status=0 additionally silences systemd's
#    own "[ OK ] Started ..." unit-status lines specifically.
# 2. Even with those, boot-log-looking text was STILL visible. Root
#    cause, found by researching real Plymouth behaviour rather than
#    guessing further: this device also carries a real serial console
#    (console=serial0,115200, kept intentionally for actual hardware
#    debugging) - and Plymouth deliberately falls back to its own
#    text-only "details" plugin whenever ANY serial console is present,
#    by design, regardless of quiet/splash/the theme's own config.
#    plymouth.ignore-serial-consoles is Plymouth's own, documented
#    opt-out of that fallback; it now shows this theme's real static
#    frame (see install_splashscreen.sh) instead.
# 3. Text kept appearing even after (2). Genuinely tried keeping Plymouth
#    holding the display for the device's ENTIRE boot instead (masking
#    plymouth-quit*.service, quitting it manually right before Chromium
#    from kiosk-session.sh) so nothing underneath could ever become
#    visible regardless of source - live-tested, and it deadlocked
#    agetty's own autologin on tty1 outright (stuck as bare "(agetty)",
#    never reaching login) instead: Plymouth holding that same tty1/VT
#    session open conflicts with agetty trying to claim it. Reverted -
#    plymouth-quit*.service stays unmasked, Plymouth quits on its own
#    normal ~4s schedule.
# 4. What was actually left after (1)-(2) turned out to be TWO more
#    separate, unrelated sources, only identified once the operator could
#    read/photograph the exact text rather than describe a fast flash:
#    (a) Xorg's own startup banner, which writes directly to the VT
#    device rather than through inherited stdout/stderr - "-verbose 0
#    -logverbose 0" passed to X itself (below) is the documented,
#    intended way to quiet it; (b) update-motd.d's real "10-uname" script
#    (`Linux hostname kernel-version arch`), which every login session on
#    this account prints AFTER agetty's autologin succeeds, completely
#    independent of agetty/Xorg/Plymouth - a plain ~/.hushlogin (see
#    below) is the standard way to suppress it for one account.
#
# cmdline.txt is a single line, so tokens are appended in place rather
# than as new lines like config.txt above; idempotent - only a token not
# already present anywhere on the line gets added, so re-running this (or
# a cmdline.txt an operator already customised) never duplicates or
# fights an existing choice. console=tty1 -> console=tty3 is a real
# substitution rather than an append: tty1 stays the visible/active VT
# (nothing switches away from it) while kernel/systemd console output
# routes to the otherwise-unused tty3 instead - a working text console
# still exists for real debugging (switchable from a physical keyboard),
# it is simply not the one shown on the display by default.
# --- boot write begin
# A boot file is never written in place: a copy is kept (.bak), the new text goes to a file beside it, is read back and takes its place with a rename,
# so that a cut or a full disk leaves the board with the file it booted with.
write_boot_file() {
  local file="$1" text="$2"
  cp "$file" "$file.bak"
  printf '%s' "$text" > "$file.new"
  if [[ "$(cat "$file.new")" != "$text" ]] || { grep -q 'root=' "$file" && ! grep -q 'root=' "$file.new"; }; then
    rm -f "$file.new"
    echo "The new $file could not be written whole: it is left as it was." >&2
    return 1
  fi
  sync
  mv -f "$file.new" "$file"
  sync
}
# --- boot write end

if $APPLY; then
  if [[ -f "$BOOT_CMDLINE" ]]; then
    cmdline="$(cat "$BOOT_CMDLINE")"
    case " $cmdline " in
      *' console=tty3 '*) ;;
      *) cmdline="$(printf '%s' "$cmdline" | sed 's/console=tty1/console=tty3/')" ;;
    esac
    for token in quiet splash logo.nologo loglevel=0 vt.global_cursor_default=0 systemd.show_status=0 fbcon=map:10 plymouth.ignore-serial-consoles; do
      case " $cmdline " in
        *" $token "*) ;;
        *) cmdline="$cmdline $token" ;;
      esac
    done
    write_boot_file "$BOOT_CMDLINE" "$cmdline"
    echo "cmdline.txt updated for a quiet graphical boot (takes effect on next reboot)"
  fi
else
  echo "[dry-run] ensure console=tty3 (not tty1) and quiet splash logo.nologo loglevel=0 vt.global_cursor_default=0 systemd.show_status=0 fbcon=map:10 plymouth.ignore-serial-consoles are present in $BOOT_CMDLINE"
fi

# Real bugs found live on this device's first boot into the kiosk, in order:
# (1) with both the modern KMS "modesetting" driver and the legacy "fbdev"
# driver available (xserver-xorg-video-all, pulled in by the xserver-xorg
# metapackage), X's driver auto-probe tried fbdev after modesetting and
# died with "Cannot run in framebuffer mode. Please specify busIDs for all
# framebuffer devices". (2) pinning bare "Driver modesetting" alone still
# failed with "No devices detected"/"no screens found" even with a real
# monitor confirmed connected (/sys/class/drm/card1-HDMI-A-1/status ==
# connected): the CM5 exposes 2 DRM nodes under vc4-kms-v3d - card0 is
# v3d (3D/compute only, no display output) and card1 is vc4 (the real
# display controller) - and modesetting's own autodetection did not
# reliably resolve to card1 on its own. Pinning kmsdev explicitly is the
# documented fix for this dual-node situation.
# --- x11 only begin
if [[ "$SESSION" == x11 ]]; then
run install -d -m 0755 /etc/X11/xorg.conf.d
if $APPLY; then
  cat > /etc/X11/xorg.conf.d/20-hydra-umc-modesetting.conf <<'EOF'
Section "Device"
    Identifier "HYDRA-UMC-KMS"
    Driver "modesetting"
    Option "kmsdev" "/dev/dri/card1"
EndSection
EOF
else
  echo "[dry-run] write /etc/X11/xorg.conf.d/20-hydra-umc-modesetting.conf (pin Driver \"modesetting\", kmsdev /dev/dri/card1)"
fi

# Nobody can switch to a text console from the keyboard (Ctrl+Alt+F1..F12) or kill X with Ctrl+Alt+Backspace: with
# the kiosk account locked there would be no login there anyway, but there is also nothing to find. Work on the device
# is by SSH. HYDRA_KIOSK_ALLOW_VT_SWITCH=1 leaves the console switch alone (a keyboard on the device for debugging).
if [[ "${HYDRA_KIOSK_ALLOW_VT_SWITCH:-0}" != "1" ]]; then
  if $APPLY; then
    cat > /etc/X11/xorg.conf.d/30-hydra-umc-kiosk-flags.conf <<'EOF'
Section "ServerFlags"
    Option "DontVTSwitch" "true"
    Option "DontZap" "true"
EndSection
EOF
  else
    echo "[dry-run] write /etc/X11/xorg.conf.d/30-hydra-umc-kiosk-flags.conf (DontVTSwitch, DontZap)"
  fi
else
  run rm -f /etc/X11/xorg.conf.d/30-hydra-umc-kiosk-flags.conf
fi

fi
# --- x11 only end

# Chromium: no developer tools, no password manager, no sign-in (the page is STUDIO and nothing else needs the browser)
run install -d -m 0755 /etc/chromium/policies/managed
if $APPLY; then
  cat > /etc/chromium/policies/managed/hydra-umc-kiosk.json <<'EOF'
{
  "DeveloperToolsAvailability": 2,
  "PasswordManagerEnabled": false,
  "AutofillAddressEnabled": false,
  "AutofillCreditCardEnabled": false,
  "BrowserSignin": 0,
  "IncognitoModeAvailability": 1,
  "TranslateEnabled": false
}
EOF
else
  echo "[dry-run] write /etc/chromium/policies/managed/hydra-umc-kiosk.json (no developer tools, password manager or sign-in)"
fi

run install -d -o root -g root -m 0755 "$KIOSK_DIR"
run install -m 0644 "$ROOT/images/HYDRA_UMC_SPLASHSCREEN.svg" "$KIOSK_DIR/HYDRA_UMC_SPLASHSCREEN.svg"
run install -m 0644 "$ROOT/provisioning/kiosk/splash.html" "$KIOSK_DIR/splash.html"
run install -m 0755 "$ROOT/provisioning/kiosk/kiosk-session.sh" "$KIOSK_DIR/kiosk-session.sh"
run install -m 0755 "$ROOT/provisioning/kiosk/kiosk-session-wayland.sh" "$KIOSK_DIR/kiosk-session-wayland.sh"
# the version of what is installed, which the root helper reads to know whether a package of this program is newer
run install -m 0644 "$ROOT/hydra-umc.project.json" "$KIOSK_DIR/hydra-umc.project.json"

# Autologin on the physical console (tty1) - the standard, minimal way to
# reach a graphical kiosk session on a Lite install with no display manager.
# --noissue: suppresses /etc/issue (distro banner); the "login:" prompt
# line itself is agetty's own separate, hardcoded output and briefly
# shows regardless, autologin or not - real, seen live, and small enough
# next to the other fixes above to not warrant chasing further.
run install -d -m 0755 "$SYSTEMD_DIR/getty@tty1.service.d"
run install -d -o "$KIOSK_USER" -g "$KIOSK_USER" -m 0700 "$KIOSK_HOME"
if $APPLY; then
  cat > "$SYSTEMD_DIR/getty@tty1.service.d/hydra-umc-autologin.conf" <<EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin $KIOSK_USER --noclear --noissue %I \$TERM
EOF
else
  echo "[dry-run] write $SYSTEMD_DIR/getty@tty1.service.d/hydra-umc-autologin.conf (autologin: $KIOSK_USER, --noissue)"
fi
run systemctl daemon-reload

# ~/.hushlogin - see root cause 4(b) above: suppresses update-motd.d's
# per-login "Linux <hostname> <kernel version> <arch>" banner
# (10-uname), the one real, live-confirmed remaining line after every
# fix above. install(1) both creates it and fixes ownership in one call.
run install -o "$KIOSK_USER" -g "$KIOSK_USER" -m 0644 /dev/null "$KIOSK_HOME/.hushlogin"

# .bash_profile starts X only for an interactive login on the physical
# console (tty1), never for an SSH session - an SSH login has no controlling
# tty1 and $DISPLAY stays unset there, so this never fights an
# administrator's own SSH work on the same account. "&> /dev/null" is a
# real, live-diagnosed fix: X itself (not the kernel/systemd - unaffected
# by console=/quiet/fbcon settings) writes its own startup banner to
# whatever's on stdout/stderr when startx launches it, and that flashed on
# screen briefly every boot until this was redirected away.
# --- profile line begin
if [[ "$SESSION" == wayland ]]; then
  # cage closes the text consoles unless -s is given: the same switch (HYDRA_KIOSK_ALLOW_VT_SWITCH=1) opens it
  CAGE_FLAGS=""
  [[ "${HYDRA_KIOSK_ALLOW_VT_SWITCH:-0}" != "1" ]] || CAGE_FLAGS="-s "
  PROFILE_LINE='[ -z "$DISPLAY" ] && [ -z "$WAYLAND_DISPLAY" ] && [ "$(tty)" = "/dev/tty1" ] && ! grep -Eqx "HYDRA_LOCAL_SCREEN=(dsi|none)" /etc/hydra-umc/local-screen.conf 2>/dev/null && exec cage '"$CAGE_FLAGS"'-- /opt/hydra-umc/kiosk/kiosk-session-wayland.sh &> /dev/null'
else
  PROFILE_LINE='[ -z "$DISPLAY" ] && [ "$(tty)" = "/dev/tty1" ] && ! grep -Eqx "HYDRA_LOCAL_SCREEN=(dsi|none)" /etc/hydra-umc/local-screen.conf 2>/dev/null && exec startx /opt/hydra-umc/kiosk/kiosk-session.sh -- -verbose 0 -logverbose 0 &> /dev/null'
fi
# the line of either session, whichever an earlier run put there
KIOSK_LINE_PATTERNS=(-e 'exec startx /opt/hydra-umc/kiosk/kiosk-session.sh' -e 'kiosk-session-wayland.sh')
# --- profile line end
if $APPLY; then
  touch "$KIOSK_HOME/.bash_profile"
  # Drop any earlier version of this exact line (e.g. before the &> /dev/null
  # above was added) before appending the current one, so re-running this
  # script after an update never leaves two competing startx lines behind.
  grep -v "${KIOSK_LINE_PATTERNS[@]}" "$KIOSK_HOME/.bash_profile" > "$KIOSK_HOME/.bash_profile.tmp" || true
  mv "$KIOSK_HOME/.bash_profile.tmp" "$KIOSK_HOME/.bash_profile"
  echo "$PROFILE_LINE" >> "$KIOSK_HOME/.bash_profile"
  chown "$KIOSK_USER":"$KIOSK_USER" "$KIOSK_HOME/.bash_profile"
else
  echo "[dry-run] ensure $KIOSK_HOME/.bash_profile starts the kiosk session on tty1 only, output silenced"
fi

# The administrator who ran this script no longer autologs in on the screen: take the kiosk line out of their profile
# (an earlier version put it there), so logging in on tty1 by hand does not start the kiosk as them either.
# --- previous user begin
KIOSK_LINE_PATTERNS=(-e 'exec startx /opt/hydra-umc/kiosk/kiosk-session.sh' -e 'kiosk-session-wayland.sh')
if [[ -n "$PREVIOUS_KIOSK_USER" && "$PREVIOUS_KIOSK_USER" != "$KIOSK_USER" && "$PREVIOUS_KIOSK_USER" != "root" ]]; then
  PREVIOUS_HOME="$(getent passwd "$PREVIOUS_KIOSK_USER" 2>/dev/null | cut -d: -f6 || true)"
  if [[ -n "$PREVIOUS_HOME" && -f "$PREVIOUS_HOME/.bash_profile" ]] && grep -q "${KIOSK_LINE_PATTERNS[@]}" "$PREVIOUS_HOME/.bash_profile"; then
    if $APPLY; then
      grep -v "${KIOSK_LINE_PATTERNS[@]}" "$PREVIOUS_HOME/.bash_profile" > "$PREVIOUS_HOME/.bash_profile.tmp" || true
      mv "$PREVIOUS_HOME/.bash_profile.tmp" "$PREVIOUS_HOME/.bash_profile"
      chown "$PREVIOUS_KIOSK_USER":"$PREVIOUS_KIOSK_USER" "$PREVIOUS_HOME/.bash_profile"
      echo "Removed the kiosk line from $PREVIOUS_HOME/.bash_profile (the screen now runs as $KIOSK_USER)."
    else
      echo "[dry-run] remove the kiosk line from $PREVIOUS_HOME/.bash_profile"
    fi
  fi
fi
# --- previous user end

echo "Kiosk installed. Reboot to see it on HDMI, or on this console: sudo systemctl restart getty@tty1"
echo "The screen runs as $KIOSK_USER, a locked account: STUDIO asks for its login again once (the browser profile is new)."
echo "Splash source stays HYDRA_UMC_SPLASHSCREEN.svg unmodified; edit provisioning/kiosk/splash.html to change hand-off timing."
