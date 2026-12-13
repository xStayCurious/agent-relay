#!/usr/bin/env bash
# Install and verify disabled roles alongside the existing simulation.
set -euo pipefail
if [[ ${1:-} == --help ]]; then
    printf 'Usage: sudo bash deploy/prepare-codex-pi.sh FULL_REVIEWED_SHA COMPOSE_PROJECT\n'
    exit 0
fi
[[ $# == 2 && $1 =~ ^[0-9a-f]{40}$ && $2 =~ ^[a-z0-9][a-z0-9_-]*$ ]] || {
    printf 'Expected the full reviewed commit SHA and existing Compose project name.\n' >&2
    exit 1
}
[[ $(id -u) == 0 && $(uname -m) == aarch64 ]]
reviewed=$1
project=$2
cd "$(dirname "$0")/.."
# The deployment checkout may be owned by the operator, but tracked files must match.
git_read=(git -c "safe.directory=$PWD")
[[ $("${git_read[@]}" rev-parse HEAD) == "$reviewed" ]]
[[ -z $("${git_read[@]}" status --porcelain --untracked-files=no) ]]
[[ -d /run/systemd/system ]]
docker info --format '{{json .SecurityOptions}}' | python3 -c '
import json, sys
options = json.load(sys.stdin)
if any("rootless" in option or "userns" in option for option in options):
    raise SystemExit("UID verification requires rootful Docker without user namespace remapping")
'
test -f /etc/agentrelay/relay.key
test -f /etc/agentrelay/owner.key
test -f /etc/agentrelay/projects.simulation.json
for role in manager codex dispatch; do
    config=/etc/agentrelay/$role.json
    if [[ -e $config ]]; then
        python3 - "$config" <<'PY'
import json, sys
from pathlib import Path

path = Path(sys.argv[1])
stat = path.stat()
if path.is_symlink() or stat.st_uid != 0 or stat.st_mode & 0o027:
    raise SystemExit("An existing role config is not protected")
if json.loads(path.read_text()).get("enable_live") is not False:
    raise SystemExit("Disable and reconcile existing live roles before running this script")
PY
    fi
done
if ! python3 -m venv --help >/dev/null; then
    printf 'Install python3-venv and run this command again.\n' >&2
    exit 1
fi
export AGENTRELAY_RELAY_KEY_FILE=/etc/agentrelay/relay.key
export AGENTRELAY_OWNER_KEY_FILE=/etc/agentrelay/owner.key
export AGENTRELAY_PROJECTS_FILE=/etc/agentrelay/projects.simulation.json
compose=(docker compose -p "$project" -f compose.yaml -f compose.simulation.yaml)
# Save the running container identity. The one-shot probe does not bind a host port.
before=$("${compose[@]}" ps -q relay)
[[ -n $before ]]
[[ $(docker inspect -f '{{.State.Health.Status}}' "$before") == healthy ]]

for role in manager codex dispatch; do
    for unit in "agentrelay-role@$role.socket" "agentrelay-role@$role.service"; do
        if systemctl is-active --quiet "$unit"; then systemctl stop "$unit"; fi
    done
done
bash deploy/install-roles.sh
for role in manager codex dispatch; do
    systemctl is-active --quiet "agentrelay-role@$role.socket"
done

"${compose[@]}" -f compose.roles.yaml run --rm --no-deps -T -v /data --entrypoint python relay - <<'PY'
import asyncio

from runtime import options

_, _, config = options()
assert config["runtime_mode"] == "role-check" and "planner" not in config
result = asyncio.run(config["probes"]())
for role in result["roles"]:
    assert not role["enabled"]
    print(f"{role['role']}: disabled, UID {role['uid']}, relay peer {role['relay_uid']}")
PY

for role in manager codex dispatch; do
    unit="agentrelay-role@$role.service"
    pid=$(systemctl show --property=MainPID --value "$unit")
    uid=$(id -u "agentrelay-$role")
    [[ $pid =~ ^[1-9][0-9]*$ ]]
    [[ $(awk '/^Uid:/ {print $3}' "/proc/$pid/status") == "$uid" ]]
    files=(/etc/agentrelay/relay.key /etc/agentrelay/owner.key /run/docker.sock
           /var/lib/docker/volumes /var/lib/agentrelay /etc/agentrelay/github-read.token)
    for other in manager codex dispatch; do
        if [[ $role != "$other" ]]; then
            files+=("/etc/agentrelay/$other.json" "/var/lib/agentrelay-$other")
        fi
    done
    nsenter --target "$pid" --mount -- setpriv --reuid "$uid" --regid "$uid" --clear-groups \
        /bin/sh -ec 'for path do test ! -r "$path" && test ! -w "$path" && test ! -x "$path"; done' sh "${files[@]}"
done
[[ $("${compose[@]}" ps -q relay) == "$before" ]]
[[ $(docker inspect -f '{{.State.Health.Status}}' "$before") == healthy ]]
printf 'Disabled role isolation and peer checks passed. The existing simulation container is still healthy.\n'
