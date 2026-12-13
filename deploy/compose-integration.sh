#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
project="agentrelay-sim-$(basename "$tmp" | tr '[:upper:].' '[:lower:]-')"
export TEST_RELAY_KEY TEST_RELAY_OWNER_KEY AGENTRELAY_PROJECTS_FILE AGENTRELAY_RELAY_KEY_FILE AGENTRELAY_OWNER_KEY_FILE
TEST_RELAY_KEY=$(openssl rand -hex 32)
TEST_RELAY_OWNER_KEY=$(openssl rand -hex 32)
AGENTRELAY_PROJECTS_FILE="$tmp/projects.json"
install -m 0644 deploy/projects.simulation.json "$AGENTRELAY_PROJECTS_FILE"
AGENTRELAY_RELAY_KEY_FILE="$tmp/relay"
AGENTRELAY_OWNER_KEY_FILE="$tmp/owner"
umask 077
printf '%s\n' "$TEST_RELAY_KEY" > "$AGENTRELAY_RELAY_KEY_FILE"
printf '%s\n' "$TEST_RELAY_OWNER_KEY" > "$AGENTRELAY_OWNER_KEY_FILE"
docker run --rm --network none -v "$tmp:/keys" python:3.12-slim     sh -ec 'chown 10001:10001 /keys/relay /keys/owner && chmod 0400 /keys/relay /keys/owner'
args=(-p "$project" -f compose.yaml -f compose.simulation.yaml)
if [ -n "${AGENTRELAY_TEST_COMPOSE_OVERRIDE:-}" ]; then
    args+=(-f "$AGENTRELAY_TEST_COMPOSE_OVERRIDE")
fi
cleanup() {
    docker compose "${args[@]}" down --volumes
    rm -f "$tmp/relay" "$tmp/owner" "$tmp/projects.json"
    rmdir "$tmp"
}
trap cleanup EXIT
if ! docker compose "${args[@]}" up -d --build --wait --wait-timeout 60; then
    docker compose "${args[@]}" logs --no-color --tail 30 relay
    exit 1
fi
"${AGENTRELAY_TEST_PYTHON:-python}" server/smoke_simulation.py
