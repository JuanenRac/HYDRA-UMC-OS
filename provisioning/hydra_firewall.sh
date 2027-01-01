#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - Host firewall of the CM5: who may reach HYDRA-UMC's own ports, and nobody else
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
#
# It puts the network design into rules for the machine that runs the server and the broker:
#   - the broker's ports (plain and TLS) are reachable only from the FIELD network (the bridges and nodes) and from this machine: never from the clients' network, never from the Internet;
#   - the server's port (and Studio's, when it has its own) is reachable only from the CLIENTS' network (and this machine), when --clients is given.
# The rules live in ONE table of their own (inet hydra_core) that only ever mentions HYDRA-UMC's ports and has an "accept" policy: everything else on the
# machine (SSH, another project's ports, DNS...) is left exactly as it was. The default ports are the ones of the broker and the server. The rules act on the machine's
# INPUT for the services installed natively, and on what it FORWARDS for the ports Docker publishes (the broker's, 8000, 4840, 5000 and any --docker-port).
#
#   hydra_firewall.sh print  --field 192.168.0.0/24 [--clients 192.168.0.0/24] [--admin-any] ...   # the rules, on the standard output (nothing is changed)
#   hydra_firewall.sh check  --field ...                                                             # the same rules, checked by nft (-c) when it is installed
#   sudo hydra_firewall.sh apply --field ... [--clients ...] [--rollback-after 120] [--persist]      # loads them; with --rollback-after they are removed again after that many seconds
#                                                                                                     unless you run `confirm` (a rule that shut you out undoes itself)
#   sudo hydra_firewall.sh confirm                                                                   # keep the rules loaded by `apply --rollback-after`
#   sudo hydra_firewall.sh revert                                                                    # remove the table (and the boot unit, if there is one)
#   hydra_firewall.sh status                                                                         # the table as loaded
#
# Options: --field CIDR (required except for revert/status/confirm), --clients CIDR (repeatable), --mqtt-port N (1883), --mqtt-tls-port N (8883), --server-port N (3000),
#          --studio-port N (none: Studio is served by the server), --trust-iface NAME (repeatable: an interface whose traffic is accepted, e.g. a Docker bridge), --table NAME (hydra_core).
# IPv4 networks only. Nothing here has been run on the CM5.
set -euo pipefail

TABLE="hydra_core"
MQTT_PORT="1883"; MQTT_TLS_PORT="8883"; SERVER_PORT="3000"; STUDIO_PORT=""
FIELD=(); CLIENTS=(); IFACES=()
DOCKER_PORTS=(8000 4840 5000)  # the other ports the industrial gateway publishes
ROLLBACK=0; PERSIST=0
CONF_DIR="/etc/hydra-umc"; CONF_FILE="$CONF_DIR/firewall.nft"; UNIT="hydra-umc-firewall"; ROLLBACK_UNIT="hydra-umc-firewall-rollback"

fail() { echo "hydra_firewall: $*" >&2; exit 2; }

valid_cidr() {
  local text="$1" address mask octet
  [[ "$text" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})(/([0-9]{1,2}))?$ ]] || return 1
  for octet in "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}" "${BASH_REMATCH[4]}"; do
    (( 10#$octet <= 255 )) || return 1
  done
  mask="${BASH_REMATCH[6]:-32}"
  (( 10#$mask <= 32 )) || return 1
  return 0
}

valid_port() { [[ "$1" =~ ^[0-9]{1,5}$ ]] && (( 10#$1 >= 1 && 10#$1 <= 65535 )); }
valid_name() { [[ "$1" =~ ^[A-Za-z0-9_.-]{1,15}$ ]]; }

COMMAND="${1:-}"
[[ -n "$COMMAND" ]] || fail "usage: hydra_firewall.sh print|check|apply|confirm|revert|status [options]  (see the header of the script)"
shift
while [[ $# -gt 0 ]]; do
  case "$1" in
    --field) valid_cidr "${2:-}" || fail "--field wants an IPv4 network like 192.168.0.0/24, not '${2:-}'"; FIELD+=("$2"); shift 2 ;;
    --clients) valid_cidr "${2:-}" || fail "--clients wants an IPv4 network like 192.168.0.0/24, not '${2:-}'"; CLIENTS+=("$2"); shift 2 ;;
    --mqtt-port) valid_port "${2:-}" || fail "--mqtt-port wants a port number"; MQTT_PORT="$2"; shift 2 ;;
    --mqtt-tls-port) valid_port "${2:-}" || fail "--mqtt-tls-port wants a port number"; MQTT_TLS_PORT="$2"; shift 2 ;;
    --server-port) valid_port "${2:-}" || fail "--server-port wants a port number"; SERVER_PORT="$2"; shift 2 ;;
    --studio-port) valid_port "${2:-}" || fail "--studio-port wants a port number"; STUDIO_PORT="$2"; shift 2 ;;
    --docker-port) valid_port "${2:-}" || fail "--docker-port wants a port number"; DOCKER_PORTS+=("$2"); shift 2 ;;
    --trust-iface) valid_name "${2:-}" || fail "--trust-iface wants an interface name"; IFACES+=("$2"); shift 2 ;;
    --table) valid_name "${2:-}" || fail "--table wants a plain name"; TABLE="$2"; shift 2 ;;
    --rollback-after) [[ "${2:-}" =~ ^[0-9]{1,4}$ ]] && (( 10#$2 >= 10 )) || fail "--rollback-after wants a number of seconds, at least 10"; ROLLBACK="$((10#$2))"; shift 2 ;;
    --persist) PERSIST=1; shift ;;
    *) fail "unknown option '$1'" ;;
  esac
done

joined() { local IFS=,; echo "$*"; }

ruleset() {
  [[ ${#FIELD[@]} -gt 0 ]] || fail "the field network is required (--field 192.168.0.0/24): without it the broker would be closed to the bridges and nodes"
  [[ "$MQTT_PORT" != "$MQTT_TLS_PORT" && "$MQTT_PORT" != "$SERVER_PORT" && "$MQTT_TLS_PORT" != "$SERVER_PORT" ]] || fail "the ports must differ"
  if [[ -n "$STUDIO_PORT" ]]; then
    [[ "$STUDIO_PORT" != "$MQTT_PORT" && "$STUDIO_PORT" != "$MQTT_TLS_PORT" && "$STUDIO_PORT" != "$SERVER_PORT" ]] || fail "the ports must differ"
  fi
  local field clients web_ports
  field="$(joined "${FIELD[@]}")"
  web_ports="$SERVER_PORT"
  [[ -z "$STUDIO_PORT" ]] || web_ports="$SERVER_PORT, $STUDIO_PORT"
  echo "# HYDRA-UMC host firewall (HYDRA-UMC-OS provisioning/hydra_firewall.sh). Only HYDRA-UMC's own ports are mentioned; the policy accepts everything else."
  # the empty declaration lets the delete succeed on a first load: the old table goes and the new one comes in one transaction of nft
  echo "table inet $TABLE {}"
  echo "delete table inet $TABLE"
  echo "table inet $TABLE {"
  echo "  chain input {"
  echo "    type filter hook input priority -5; policy accept;"
  echo "    ct state established,related accept"
  echo "    iifname \"lo\" accept"
  local iface
  for iface in "${IFACES[@]+"${IFACES[@]}"}"; do echo "    iifname \"$iface\" accept"; done
  echo "    # the broker, plain and TLS: the bridges and nodes of the field network, and this machine"
  echo "    tcp dport { $MQTT_PORT, $MQTT_TLS_PORT } ip saddr { $field } accept"
  echo "    tcp dport { $MQTT_PORT, $MQTT_TLS_PORT } counter drop"
  if [[ ${#CLIENTS[@]} -gt 0 ]]; then
    clients="$(joined "${CLIENTS[@]}")"
    echo "    # the server (and Studio): the clients' network, and this machine"
    echo "    tcp dport { $web_ports } ip saddr { $clients } accept"
    echo "    tcp dport { $web_ports } counter drop"
  else
    echo "    # the server: no --clients given, so it stays as open as it was (the login protects it)"
  fi
  echo "  }"
  # a port that Docker publishes is forwarded, not input: only connections that were redirected (ct status dnat) are looked at, by the port they asked for
  local sources="$field" published
  [[ ${#CLIENTS[@]} -eq 0 ]] || sources="$field, $(joined "${CLIENTS[@]}")"
  published="$(joined "${DOCKER_PORTS[@]}")"
  echo "  chain forward {"
  echo "    type filter hook forward priority -5; policy accept;"
  echo "    ct state established,related accept"
  echo "    iifname \"docker0\" accept"
  echo "    iifname \"br-*\" accept"
  for iface in "${IFACES[@]+"${IFACES[@]}"}"; do echo "    iifname \"$iface\" accept"; done
  echo "    meta l4proto tcp ct status dnat ct original proto-dst { $MQTT_PORT, $MQTT_TLS_PORT } ip saddr != { $field } counter drop"
  echo "    meta l4proto tcp ct status dnat ct original proto-dst { $published } ip saddr != { $sources } counter drop"
  # the networks given are IPv4: over IPv6 a published port of these is closed, as the input chain does with the broker
  echo "    meta nfproto ipv6 meta l4proto tcp ct status dnat ct original proto-dst { $MQTT_PORT, $MQTT_TLS_PORT, $published } counter drop"
  echo "  }"
  echo "}"
}

need_root() { [[ "$(id -u)" == "0" ]] || fail "$COMMAND needs root (sudo)"; }
need_nft() { command -v nft >/dev/null 2>&1 || fail "nft (nftables) is not installed"; }

persist_unit() {
  cat > "/etc/systemd/system/$UNIT.service" <<EOF
[Unit]
Description=HYDRA-UMC host firewall (only its own ports)
After=network-pre.target
Before=network.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$(command -v nft) -f $CONF_FILE
ExecStop=$(command -v nft) delete table inet $TABLE

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload; systemctl enable "$UNIT.service" >/dev/null
  echo "the rules will be loaded at every boot ($UNIT.service)"
}

case "$COMMAND" in
  print) ruleset ;;
  check)
    text="$(ruleset)"
    if ! command -v nft >/dev/null 2>&1; then echo "FIREWALL_CHECK=SKIP nft is not installed here; the rules were generated but not checked"; exit 0; fi
    printf '%s\n' "$text" | nft -c -f - && echo "FIREWALL_CHECK=PASS nft accepts the rules"
    ;;
  apply)
    need_root; need_nft
    text="$(ruleset)"
    printf '%s\n' "$text" | nft -c -f - || fail "nft refused the rules: nothing was changed"
    install -d -m 0711 "$CONF_DIR"   # the mode of hydra_etc_dir (deploy_lib.sh)
    printf '%s\n' "$text" > "$CONF_FILE"; chmod 0640 "$CONF_FILE"
    nft -f "$CONF_FILE"
    echo "loaded: table inet $TABLE (the rules are in $CONF_FILE)"
    if (( ROLLBACK > 0 )); then
      command -v systemd-run >/dev/null 2>&1 || { nft delete table inet "$TABLE"; fail "--rollback-after needs systemd-run; the rules were removed again"; }
      systemctl stop "$ROLLBACK_UNIT.timer" 2>/dev/null || true
      # taking the rules away also takes away the boot unit that would load them again: "it undoes itself" must hold after a reboot too
      systemd-run --unit "$ROLLBACK_UNIT" --on-active="${ROLLBACK}s" /bin/sh -c "$(command -v nft) delete table inet $TABLE; systemctl disable $UNIT.service >/dev/null 2>&1; rm -f /etc/systemd/system/$UNIT.service" >/dev/null
      echo "they will be REMOVED again in ${ROLLBACK} s unless you run: sudo $0 confirm"
    fi
    if (( PERSIST && ROLLBACK > 0 )); then
      # a reboot before `confirm` would lose the timer that takes the rules away: the boot unit is made by `confirm`
      : > "$CONF_DIR/firewall.persist-pending"
      echo "the rules will be loaded at every boot once you run: sudo $0 confirm"
    elif (( PERSIST )); then
      persist_unit
    fi
    ;;
  confirm)
    need_root
    systemctl stop "$ROLLBACK_UNIT.timer" 2>/dev/null && echo "confirmed: the rules stay" || echo "nothing to confirm (no rollback was pending)"
    if [[ -f "$CONF_DIR/firewall.persist-pending" && -f "$CONF_FILE" ]] && nft list table inet "$TABLE" >/dev/null 2>&1; then
      persist_unit
      rm -f "$CONF_DIR/firewall.persist-pending"
    fi
    ;;
  revert)
    need_root; need_nft
    systemctl stop "$ROLLBACK_UNIT.timer" 2>/dev/null || true
    nft delete table inet "$TABLE" 2>/dev/null && echo "removed: table inet $TABLE" || echo "there was no table inet $TABLE"
    if [[ -f "/etc/systemd/system/$UNIT.service" ]]; then
      systemctl disable --now "$UNIT.service" >/dev/null 2>&1 || true
      rm -f "/etc/systemd/system/$UNIT.service"; systemctl daemon-reload
      echo "removed: $UNIT.service"
    fi
    rm -f "$CONF_FILE" "$CONF_DIR/firewall.persist-pending"
    ;;
  status) need_nft; nft list table inet "$TABLE" ;;
  *) fail "unknown command '$COMMAND' (print, check, apply, confirm, revert, status)" ;;
esac
