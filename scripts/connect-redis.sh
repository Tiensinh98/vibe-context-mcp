#!/usr/bin/env bash
# Connect to Azure Redis using the VM's managed identity.
# Requires REDIS_HOST (environment variable, or in the .env next to this script).
# Optional: REDIS_PORT (default 10000), REDIS_CLUSTER (default 1),
#           AZURE_CLIENT_ID (for a user-assigned identity).
# Usage: ./connect-redis.sh         (open redis-cli)
#        ./connect-redis.sh PING    (run one command)
set -euo pipefail

ENV_FILE="${ENV_FILE:-$(dirname "$(readlink -f "$0")")/.env}"

env_get() {
  [[ -r "$ENV_FILE" ]] || return 0
  sed -n "s/^$1=//p" "$ENV_FILE" | tail -n1 | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'\$/\1/"
}

HOST="${REDIS_HOST:-$(env_get REDIS_HOST)}"
PORT="${REDIS_PORT:-$(env_get REDIS_PORT)}"
CLUSTER="${REDIS_CLUSTER:-$(env_get REDIS_CLUSTER)}"
CLIENT_ID="${AZURE_CLIENT_ID:-$(env_get AZURE_CLIENT_ID)}"
[[ -n "$HOST" ]] || { echo "Missing REDIS_HOST (set it in $ENV_FILE)" >&2; exit 1; }

URL="http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https://redis.azure.com"
[[ -z "$CLIENT_ID" ]] || URL+="&client_id=$CLIENT_ID"

RESPONSE="$(curl -sS --max-time 10 --noproxy '*' -H Metadata:true "$URL")"
TOKEN="$(jq -r '.access_token // empty' <<<"$RESPONSE")"
[[ -n "$TOKEN" ]] || { echo "Failed to get a token: $RESPONSE" >&2; exit 1; }

# The username is the Object ID, found in the token's "oid" claim.
OID="$(python3 -c 'import sys,json,base64; p=sys.stdin.read().split(".")[1]; print(json.loads(base64.urlsafe_b64decode(p+"="*(-len(p)%4)))["oid"])' <<<"$TOKEN")"

ARGS=(-h "$HOST" -p "${PORT:-10000}" --tls --sni "$HOST" --user "$OID")
[[ "${CLUSTER:-1}" != "1" ]] || ARGS+=(-c)

REDISCLI_AUTH="$TOKEN" exec redis-cli "${ARGS[@]}" "$@"