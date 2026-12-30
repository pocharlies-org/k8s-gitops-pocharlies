#!/bin/bash
# Sidecar: the only container that sees the GitHub App key. Mints one single-use
# JIT runner config each time the runner container asks for it.
set -uo pipefail
b64() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }
api() { curl -fsS --max-time 20 --retry 3 --retry-all-errors -H "Accept: application/vnd.github+json" "$@"; }
token() {
  local now h p s; now=$(date +%s)
  h=$(printf '{"alg":"RS256","typ":"JWT"}' | b64)
  p=$(printf '{"iat":%d,"exp":%d,"iss":"%s"}' $((now-60)) $((now+540)) "$(cat /app/github_app_id)" | b64)
  s=$(printf '%s.%s' "$h" "$p" | openssl dgst -sha256 -sign /app/github_app_private_key | b64)
  api -X POST -H "Authorization: Bearer $h.$p.$s" \
    "https://api.github.com/app/installations/$(cat /app/github_app_installation_id)/access_tokens" | jq -er .token
}
trap 'exit 0' TERM INT
while :; do
  if [ -e /jit/pide ]; then
    if t=$(token) && body=$(jq -nc --arg n "$POD_NAME-$(date +%s)" --arg l "$RUNNER_LABELS" \
          '{name:$n,runner_group_id:1,work_folder:"_work",labels:($l|split(","))}') \
       && api -X POST -H "Authorization: Bearer $t" -d "$body" \
          "https://api.github.com/orgs/$GITHUB_ORG/actions/runners/generate-jitconfig" \
          | jq -er .encoded_jit_config > /jit/.tmp && [ -s /jit/.tmp ]; then
      rm -f /jit/pide; chmod 644 /jit/.tmp; mv /jit/.tmp /jit/config
      echo "$(date -u +%T) config entregada"
    else
      echo "$(date -u +%T) fallo al pedir la config; reintento en 5 s" >&2; sleep 5
    fi
  fi
  sleep 0.2
done
