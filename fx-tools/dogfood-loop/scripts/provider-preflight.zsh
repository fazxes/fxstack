#!/usr/bin/env zsh
set -euo pipefail

provider="${1:?usage: provider-preflight.zsh <gateway|codex|grok> [profile-home]}"
profile_home="${2:-$HOME}"

case "$provider" in
  gateway)
    if [[ -z "${AI_GATEWAY_API_KEY:-}" ]]; then
      print -- '{"provider":"gateway","status":"blocked","reason":"missing AI_GATEWAY_API_KEY"}'
      exit 3
    fi
    if [[ "$("$HOME/.local/bin/aig" lane 2>/dev/null)" != test ]]; then
      print -- '{"provider":"gateway","status":"blocked","reason":"dogfood must bill the test lane; wrap the run in ~/.local/bin/aig test"}'
      exit 3
    fi
    print -- '{"provider":"gateway","status":"ready","source":"AI_GATEWAY_API_KEY","lane":"test"}'
    exit 0
    ;;
  codex)
    credential="$profile_home/.fx/chatgpt-auth.json"
    ;;
  grok)
    credential="$profile_home/.fx/grok-auth.json"
    ;;
  *)
    print -u2 -- "unsupported provider: $provider"
    exit 2
    ;;
esac

if [[ ! -f "$credential" ]]; then
  print -- "{\"provider\":\"$provider\",\"status\":\"blocked\",\"reason\":\"missing credential file\",\"path\":\"$credential\"}"
  exit 3
fi

mode="$(stat -f '%Lp' "$credential" 2>/dev/null || stat -c '%a' "$credential")"
if [[ "$mode" != "600" ]]; then
  print -- "{\"provider\":\"$provider\",\"status\":\"blocked\",\"reason\":\"credential mode must be 600\",\"path\":\"$credential\",\"mode\":\"$mode\"}"
  exit 4
fi

print -- "{\"provider\":\"$provider\",\"status\":\"ready\",\"source\":\"profile credential\",\"path\":\"$credential\"}"
