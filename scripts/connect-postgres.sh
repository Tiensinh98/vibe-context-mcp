#!/usr/bin/env bash
# Connect to Azure Database for PostgreSQL Flexible Server using the VM's managed identity.
# Requires PG_HOST and PG_USER (environment variables, or in the .env next to this script).
#   PG_USER = the database role created for the identity (not the Object ID).
# Optional: PG_DATABASE (default vibe_context), PG_PORT (default 5432),
#           AZURE_ID_DB_CLIENT_ID (for a user-assigned identity).
# Usage: ./connect-postgres.sh            (open psql)
#        ./connect-postgres.sh -c '\dt'   (arguments are passed to psql)
set -euo pipefail

ENV_FILE="${ENV_FILE:-$(dirname "$(readlink -f "$0")")/.env}"

env_get() {
  [[ -r "$ENV_FILE" ]] || return 0
  sed -n "s/^$1=//p" "$ENV_FILE" | tail -n1 | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'\$/\1/"
}

HOST="${PG_HOST:-$(env_get PG_HOST)}"
DB_USER="${PG_USER:-$(env_get PG_USER)}"
DB="${PG_DATABASE:-$(env_get PG_DATABASE)}"
PORT="${PG_PORT:-$(env_get PG_PORT)}"
CLIENT_ID="${AZURE_ID_DB_CLIENT_ID:-$(env_get AZURE_ID_DB_CLIENT_ID)}"
[[ -n "$HOST" && -n "$DB_USER" ]] || { echo "Missing PG_HOST or PG_USER (set them in $ENV_FILE)" >&2; exit 1; }

URL="http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https://ossrdbms-aad.database.windows.net"
[[ -z "$CLIENT_ID" ]] || URL+="&client_id=$CLIENT_ID"

RESPONSE="$(curl -sS --max-time 10 --noproxy '*' -H Metadata:true "$URL")"
TOKEN="$(jq -r '.access_token // empty' <<<"$RESPONSE")"
[[ -n "$TOKEN" ]] || { echo "Failed to get a token: $RESPONSE" >&2; exit 1; }

# The token is the password; SSL is required.
PGPASSWORD="$TOKEN" PGSSLMODE="${PGSSLMODE:-require}" \
  exec psql -h "$HOST" -p "${PORT:-5432}" -U "$DB_USER" -d "${DB:-vibe_context}" "$@"