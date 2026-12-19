#!/usr/bin/env bash
# Run from the approved, unpacked source. For standard Direct + Projects Compose installations only.
set -euo pipefail
umask 077
command -v curl >/dev/null || { echo 'Install curl before upgrading.' >&2; exit 1; }
cd "$(dirname "$0")/.."
die() { echo "$*" >&2; exit 1; }
exec 9>"$HOME/.agentrelay-upgrade.lock"
flock -n 9 || die 'An upgrade is already running.'
mapfile -t ids < <(docker ps -q --filter label=com.docker.compose.service=relay)
candidates=()
for id in "${ids[@]}"; do
  if docker inspect -f '{{range .Mounts}}{{println .Destination}}{{end}}' "$id" | grep -qx /run/secrets/projects-github-token; then
    candidates+=("$id")
  fi
done
(( ${#candidates[@]} == 1 )) || die 'Expected exactly one running AgentRelay Projects container.'
old=${candidates[0]}
inspect() { docker inspect -f "$1" "$old"; }
mountfile() { inspect "{{range .Mounts}}{{if eq .Destination \"$1\"}}{{.Source}}{{end}}{{end}}"; }
setting() { inspect '{{range .Config.Env}}{{println .}}{{end}}' | sed -n "s/^$1=//p"; }
project=$(inspect '{{index .Config.Labels "com.docker.compose.project"}}')
volume=$(inspect '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')
old_image=$(inspect '{{.Image}}')
[[ -n $project && -n $volume && $(setting RELAY_MODE) == direct ]] || die 'Unsupported service or storage.'
[[ $(docker port "$old" 8765/tcp) == 127.0.0.1:8765 ]] || die 'Custom port mapping. Aborting without changes.'
export AGENTRELAY_ENABLE_LIVE AGENTRELAY_DIRECT_PROVIDERS AGENTRELAY_RELAY_KEY_FILE AGENTRELAY_OWNER_KEY_FILE
export AGENTRELAY_PROJECTS_GITHUB_TOKEN_FILE AGENTRELAY_DIRECT_PROFILES_FILE
AGENTRELAY_ENABLE_LIVE=$(setting RELAY_ENABLE_LIVE)
AGENTRELAY_DIRECT_PROVIDERS=$(setting RELAY_DIRECT_PROVIDERS)
AGENTRELAY_RELAY_KEY_FILE=$(mountfile /run/secrets/relay-key)
AGENTRELAY_OWNER_KEY_FILE=$(mountfile /run/secrets/owner-key)
AGENTRELAY_PROJECTS_GITHUB_TOKEN_FILE=$(mountfile /run/secrets/projects-github-token)
AGENTRELAY_DIRECT_PROFILES_FILE=$(mountfile /run/agentrelay/direct.json)
[[ $AGENTRELAY_ENABLE_LIVE == owner-approved && -n $AGENTRELAY_DIRECT_PROFILES_FILE ]] || die 'Unsupported profile.'
[[ $(mountfile /run/agentrelay-codex.sock) == /run/agentrelay-codex.sock ]] || die 'Custom Codex socket.'
stack=(docker compose --env-file /dev/null -p "$project" -f compose.yaml -f compose.direct.yaml)
if [[ $(mountfile /run/agentrelay-claude.sock) == /run/agentrelay-claude.sock ]]; then
  stack+=(-f compose.direct.claude.yaml)
elif [[ $AGENTRELAY_DIRECT_PROVIDERS == *claude* ]]; then
  die 'Missing standard Claude socket.'
fi
backup=$(mktemp -d "$HOME/agentrelay-backup.XXXXXXXX")
echo "Compose project $project, volume $volume. Keep $backup private."
printf '%s\n' "$old_image" "$project" "$volume" >"$backup/original"
rollback=agentrelay-local:rollback-${backup##*.}
candidate=agentrelay-local:upgrade-${backup##*.}
rollback=${rollback,,}
candidate=${candidate,,}
docker tag "$old_image" "$rollback"
# Keep the exact volume and an explicit pinned local image. No host control channel in the relay.
export RELAY_UPGRADE_VOLUME="$volume" RELAY_UPGRADE_IMAGE="$candidate"
cat >"$backup/image.yaml" <<'YAML'
services:
  relay:
    image: ${RELAY_UPGRADE_IMAGE:?}
volumes:
  data:
    name: ${RELAY_UPGRADE_VOLUME:?}
    external: true
YAML
stack+=(-f compose.projects.yaml -f "$backup/image.yaml")
"${stack[@]}" config --quiet
docker build -t "$candidate" ./server
docker run --rm --network none --entrypoint python "$candidate" -c 'import main, autopilot, repo_check'
# Credentials stay inside the existing container. Only project IDs are written to the resume list.
control() {
  docker exec -i "$1" python - "$2" "${@:3}" <<'PY'
import json, os, pathlib, sqlite3, sys, time, urllib.request
def key(k):
    return pathlib.Path(os.environ[k]).read_text().strip()
def api(path="", action=None):
    request = urllib.request.Request("http://127.0.0.1:8765/projects"+path,
        data=json.dumps({"action": action}).encode() if action else None,
        headers={"Authorization":"Bearer "+key("RELAY_KEY_FILE"), "Content-Type":"application/json",
                 "X-AgentRelay-Owner-Key":key("RELAY_OWNER_KEY_FILE")})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as response:
        return json.load(response)
def states():
    return {p["id"]:p["status"] for p in api()["projects"]}
op = sys.argv[1]
if op == "inventory":
    for k in states():
        print(k)
elif op == "list":
    for k,v in states().items():
        if v == "running":
            print(k)
elif op in ("pause","resume"):
    for pid in sys.argv[2:]:
        if states().get(pid) == ("running" if op == "pause" else "paused"):
            api("/"+pid+"/control",op)
elif op == "wait":
    with sqlite3.connect("file:/data/relay.db?mode=ro", uri=True) as db:
        for _ in range(180):
            if (not set(states().values()) & {"running","planning","interviewing","checking_repo","creating_repo","adding_ci"}
                and not db.execute("select 1 from direct_turns where status='sending'").fetchone()
                and not db.execute("select 1 from autopilot_commands").fetchone()):
                break
            time.sleep(2)
        else:
            sys.exit("Not idle yet. Wait for provider operations to finish before retrying.")
elif op == "check":
    missing = set(sys.argv[2:]) - states().keys()
    if missing:
        sys.exit(f"New relay did not return {len(missing)} existing project(s).")
PY
}
control "$old" inventory >"$backup/projects"
mapfile -t projects <"$backup/projects"
control "$old" list >"$backup/running"
mapfile -t running <"$backup/running"
launch() { "${stack[@]}" up -d --no-build --pull never --no-deps --force-recreate --wait --wait-timeout 100 relay; }
current() { "${stack[@]}" ps -q relay; }
swapping=false
recover() {
  local rc=$?
  trap - EXIT
  echo "Upgrade stopped during $stage (exit $rc)." >&2
  if $swapping; then
    echo 'Upgrade failed. Restoring the previous image on the same volume.' >&2
    export RELAY_UPGRADE_IMAGE="$rollback"
    launch || { echo "Manual recovery required. Backup: $backup" >&2; exit 1; }
  fi
  control "$(current)" resume "${running[@]}" || echo 'Check paused projects in Android.' >&2
  exit "$rc"
}
stage='project pause and idle check'
trap recover EXIT
control "$old" pause "${running[@]}"
control "$old" wait
stage='relay stop and volume backup'
swapping=true
docker stop --time 60 "$old" >/dev/null
docker run --rm --network none --user 0:0 --entrypoint tar \
  --mount "type=volume,source=$volume,target=/data,readonly" "$old_image" -czf - -C /data . >"$backup/data.tgz"
tar -tzf "$backup/data.tgz" | grep -Fx './relay.db'
stage='Compose startup and health check'
launch
stage='container and image identity check'
new=$(current)
[[ $(docker inspect -f '{{.Image}}' "$new") == "$(docker image inspect -f '{{.Id}}' "$candidate")" ]]
stage='authenticated project inventory check'
control "$new" check "${projects[@]}"
stage='host loopback GET /live'
status=$(curl -q -sS --noproxy '*' --max-time 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/live)
[[ $status == 204 ]] || die "Expected HTTP 204 from /live, got HTTP $status."
echo "Verified the candidate image, ${#projects[@]} project(s) and /live (HTTP 204)."
swapping=false
stage='project resume after successful deployment'
control "$new" resume "${running[@]}"
trap - EXIT
echo "Healthy. Resume requested for ${#running[@]} previously running project(s). Previous image: $rollback"
