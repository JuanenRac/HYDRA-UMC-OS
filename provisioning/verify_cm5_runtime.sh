#!/usr/bin/env bash
# =============================================================================
# HYDRA-UMC-OS - Read-only installed CM5 runtime verification
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Inspects an installed node; it never starts/stops services or writes files.
set -euo pipefail

WITH_SERVER=false
WITH_VOICE_UI=false
WITH_SERVICES=false
WITH_SECRETS=false
AS_JSON=false
PASSTHROUGH=()
for argument in "$@"; do
  [[ "$argument" == "--json" ]] || PASSTHROUGH+=("$argument")
  case "$argument" in
    --with-server) WITH_SERVER=true ;;
    --with-voice-ui) WITH_VOICE_UI=true ;;
    --with-services) WITH_SERVICES=true ;;
    --secrets) WITH_SECRETS=true ;;
    --json) AS_JSON=true ;;
    *) echo "Usage: $0 [--with-server] [--with-voice-ui] [--with-services] [--secrets] [--json]" >&2; exit 2 ;;
  esac
done
# --json: run the same checks and print them as one JSON document (for STUDIO and the operations agent); the exit code is the same.
if $AS_JSON; then
  panel_flag=(); $WITH_SECRETS && panel_flag=(--panel)
  json_status=0
  json_text="$("$0" "${PASSTHROUGH[@]}" 2>&1)" || json_status=$?
  printf '%s\n' "$json_text" | python3 "$(dirname "$0")/secrets_panel.py" --wrap-runtime "$json_status" "${panel_flag[@]}"
  exit "$json_status"
fi
$WITH_VOICE_UI && ! $WITH_SERVER && { echo "--with-voice-ui requires --with-server." >&2; exit 2; }
failures=0
check() { if "$@"; then echo "RUNTIME_CHECK=PASS $*"; else echo "RUNTIME_CHECK=FAIL $*" >&2; failures=$((failures + 1)); fi; }
check_test() { if eval "$1"; then echo "RUNTIME_CHECK=PASS $2"; else echo "RUNTIME_CHECK=FAIL $2" >&2; failures=$((failures + 1)); fi; }

echo " ==============================================================="
echo "  HYDRA-UMC-OS - verify_cm5_runtime.sh"
echo "  Read-only service, permission and local API verification."
echo "  Copyright (C) 2026 JuanenRac (Electro Hobby 3D)"
echo "  <electrohobby3d@gmail.com> | GPL-3.0-or-later - see LICENSE"
echo " ==============================================================="
check id hydra-umc-agent
check_test 'test "$(getent passwd hydra-umc-agent | cut -d: -f7)" = /usr/sbin/nologin' 'agent is non-login'
check_test 'test "$(stat -c %U:%G:%a /etc/hydra-umc/config.json 2>/dev/null)" = root:hydra-umc-agent:640' 'restricted agent configuration ownership'
check systemctl is-active --quiet hydra-umc-agent
if agent_json=$(/usr/local/bin/hydra-umc-agent --config /etc/hydra-umc/config.json health 2>/dev/null); then
  if python3 -c 'import json,sys; report=json.load(sys.stdin); sys.exit(0 if report.get("state") in {"READY", "DEGRADED"} else 1)' <<<"$agent_json"; then
    echo "RUNTIME_CHECK=PASS agent health is READY or DEGRADED"
  else
    echo "RUNTIME_CHECK=FAIL agent health is FAULT or malformed" >&2; failures=$((failures + 1))
  fi
else
  echo "RUNTIME_CHECK=FAIL agent health command" >&2; failures=$((failures + 1))
fi

if $WITH_VOICE_UI; then
  check id hydra-umc-voice-ui
  check systemctl is-active --quiet hydra-umc-voice-ui
  check_test 'test "$(stat -c %U:%G:%a /etc/hydra-umc/voice-ui.env 2>/dev/null)" = root:hydra-umc-voice-ui:640' 'restricted Voice UI environment ownership'
  if voice_json=$(curl --fail --silent --show-error --max-time 5 http://127.0.0.1:8091/health); then
    if python3 -c 'import json,sys; value=json.load(sys.stdin); sys.exit(0 if value.get("product") == "HYDRA-UMC-VOICE-UI" and value.get("voiceTurnEndpoint") == "/v1/voice/turn" else 1)' <<<"$voice_json"; then
      echo "RUNTIME_CHECK=PASS local Voice UI health endpoint"
    else
      echo "RUNTIME_CHECK=FAIL local Voice UI health payload" >&2; failures=$((failures + 1))
    fi
  else
    echo "RUNTIME_CHECK=FAIL local Voice UI health endpoint" >&2; failures=$((failures + 1))
  fi
fi

if $WITH_SERVER; then
  check id hydra-umc-server
  check systemctl is-active --quiet hydra-umc-server
  check_test 'test "$(stat -c %U:%G:%a /etc/hydra-umc/server.env 2>/dev/null)" = root:hydra-umc-server:640' 'restricted server environment ownership'
  if server_json=$(curl --fail --silent --show-error --max-time 5 http://127.0.0.1:3000/api/hydra-info); then
    # Real bug found live against a real Server instance: "product" is
    # never the literal string "server" - HYDRA-UMC-SERVER's own
    # /api/hydra-info (src/server.ts) documents and returns it as a
    # human-readable, operator-customisable server name (settings'
    # serverName, defaulting to "HYDRA-UMC STUDIO") - this check could
    # never have passed as originally written. A non-empty string is
    # what the real contract actually guarantees.
    if python3 -c 'import json,sys; value=json.load(sys.stdin); sys.exit(0 if isinstance(value.get("product"), str) and value.get("product") and value.get("remoteApiVersion", 0) >= 1 else 1)' <<<"$server_json"; then
      echo "RUNTIME_CHECK=PASS local Server discovery endpoint"
    else
      echo "RUNTIME_CHECK=FAIL local Server discovery payload" >&2; failures=$((failures + 1))
    fi
  else
    echo "RUNTIME_CHECK=FAIL local Server discovery endpoint" >&2; failures=$((failures + 1))
  fi
fi

# Every service of the registry that is running answers on its health route. A service that is not running is not
# a failure (it was never installed or enabled here): it is reported as skipped. Read-only, like the rest.
if $WITH_SERVICES; then
  # shellcheck source=service_registry.sh
  source "$(dirname "$0")/service_registry.sh"
  while read -r name; do
    unit="$(service_field "$name" systemd_unit)" || { echo "RUNTIME_CHECK=SKIP $name has no systemd unit"; continue; }
    systemctl is-active --quiet "$unit" || { echo "RUNTIME_CHECK=SKIP $name is not running"; continue; }
    if health="$(service_field "$name" health_path)"; then
      port="$(service_field "$name" port)"
      # 401 / 403 count: a route that asks who is calling is up (the same rule as tools/deploy_release.py answers_healthy)
      check_test "curl --silent --max-time 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:$port$health | grep -qE '^(2[0-9][0-9]|401|403)$'" "$name answers on $health"
    else
      echo "RUNTIME_CHECK=SKIP $name has no HTTP health route"
    fi
  done < <(registry_services)
fi

# The secrets and permissions panel: owner, group and mode of the files of /etc/hydra-umc that hold secrets (config/secrets_policy.json).
# It never opens a file. A file looser than the policy allows is a failure; read-only, like the rest.
if $WITH_SECRETS; then
  while IFS= read -r secret_line; do
    echo "$secret_line"
    [[ "$secret_line" == RUNTIME_CHECK=FAIL* ]] && failures=$((failures + 1))
  done < <(python3 "$(dirname "$0")/secrets_panel.py" --lines || true)
fi

if (( failures > 0 )); then
  echo "CM5_RUNTIME=FAIL failures=$failures" >&2
  exit 1
fi
echo "CM5_RUNTIME=PASS profile=$($WITH_SERVER && printf control || printf base) voice_ui=$WITH_VOICE_UI services=$WITH_SERVICES secrets=$WITH_SECRETS changes=none"
