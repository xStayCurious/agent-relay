# Raspberry Pi 5 deployment

The owner verified Phase 1 on a Pi 5 with Ubuntu 24.04 ARM64, Docker Compose,
private Tailscale Serve HTTPS, and an earlier Android APK that observed a mock
task complete. owner also verified Phase 2A simulation on the Pi. Installed roles and live
providers require their own verification.

## 1. Back up Phase 1

Run from the existing Pi checkout and keep this shell open. Use the current
Compose project name so the same volume and port are selected. If the existing
service used an explicit `-p` flag, pass that flag to the initial `ps` command. These commands
leave Tailscale Serve untouched.

```bash
git status --short --branch
test -z "$(git status --porcelain --untracked-files=no)" || exit 1
relay_container=$(docker compose ps -q relay)
test -n "$relay_container" || exit 1
relay_project=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$relay_container")
relay_volume=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$relay_container")
previous_commit=$(git rev-parse HEAD)
relay_image=$(docker inspect -f '{{.Image}}' "$relay_container")
{ test -n "$relay_volume" && test -n "$relay_project"; } || exit 1
backup_dir=$(mktemp -d "$HOME/agentrelay-backup.XXXXXXXX")
chmod 700 "$backup_dir"
printf '%s\n' "$previous_commit" > "$backup_dir/commit"
printf '%s\n' "$relay_project" > "$backup_dir/project"
printf '%s\n' "$relay_volume" > "$backup_dir/volume"
printf '%s\n' "$relay_image" > "$backup_dir/image"
tailscale serve status --json > "$backup_dir/tailscale-serve.json"
if test -f .env; then cp .env "$backup_dir/phase1.env"; chmod 600 "$backup_dir/phase1.env"; fi
if sudo test -d /etc/agentrelay; then
  sudo tar -czf "$backup_dir/agentrelay-config.tgz" -C /etc agentrelay
  sudo chmod 600 "$backup_dir/agentrelay-config.tgz"
fi
docker compose -p "$relay_project" stop relay
docker run --rm --network none --user 0:0 --entrypoint /bin/tar \
  --mount "type=volume,source=$relay_volume,target=/data,readonly" \
  --mount "type=bind,source=$backup_dir,target=/backup" \
  "$relay_image" -czf /backup/relay-data.tgz -C /data .
sudo chown "$(id -u):$(id -g)" "$backup_dir/relay-data.tgz"
chmod 600 "$backup_dir/relay-data.tgz"
tar -tzf "$backup_dir/relay-data.tgz"
printf 'Backup directory: %s\n' "$backup_dir"
```

If the archive check fails, restart the existing relay with
`docker compose -p "$relay_project" start relay` and resolve the backup before
upgrading. The archive includes SQLite sidecar files. Keep it private.

## 2. Install the reviewed simulation build

An owner-approved review build or a reviewed merged commit can be pinned for
this mock-safe deployment. Use the full reviewed SHA from GitHub.

```bash
read -rp 'Full reviewed Phase 2A commit SHA: ' release_commit
[[ "$release_commit" =~ ^[0-9a-f]{40}$ ]] || exit 1
git fetch origin main || exit 1
git cat-file -e "$release_commit^{commit}" 2>/dev/null || git fetch origin "$release_commit" || exit 1
git merge-base --is-ancestor "$previous_commit" "$release_commit" || exit 1
git switch --detach "$release_commit" || exit 1
test "$(git rev-parse HEAD)" = "$release_commit" || exit 1
test -z "$(git status --porcelain --untracked-files=no)" || exit 1

sudo install -d -o root -g root -m 0755 /etc/agentrelay
sudo install -m 0644 deploy/projects.simulation.json /etc/agentrelay/projects.simulation.json
if ! sudo test -f /etc/agentrelay/relay.key; then
  read -rsp 'Existing 64-character relay key: ' relay_key; printf '\n'
  [[ "$relay_key" =~ ^[0-9a-f]{64}$ ]] || exit 1
  sudo install -o root -g 10001 -m 0440 /dev/null /etc/agentrelay/relay.key || exit 1
  printf '%s\n' "$relay_key" | sudo tee /etc/agentrelay/relay.key >/dev/null || exit 1
  unset relay_key
fi
if ! sudo test -f /etc/agentrelay/owner.key; then
  sudo install -o root -g 10001 -m 0440 /dev/null /etc/agentrelay/owner.key || exit 1
  openssl rand -hex 32 | sudo tee /etc/agentrelay/owner.key >/dev/null || exit 1
fi

export AGENTRELAY_RELAY_KEY_FILE=/etc/agentrelay/relay.key
export AGENTRELAY_OWNER_KEY_FILE=/etc/agentrelay/owner.key
export AGENTRELAY_PROJECTS_FILE=/etc/agentrelay/projects.simulation.json
compose_sim=(docker compose -p "$relay_project" -f compose.yaml -f compose.simulation.yaml)
"${compose_sim[@]}" up -d --build --wait --wait-timeout 90 relay
curl --fail --silent --show-error -o /dev/null http://127.0.0.1:8765/live
confirm_container=$("${compose_sim[@]}" ps -q relay)
test "$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$confirm_container")" = "$relay_volume"
tailscale serve status --json | cmp - "$backup_dir/tailscale-serve.json"
```

Use the existing private hostname and relay key in Android. Select
**Orchestration**, enter `xStayCurious/agent-relay`, and request a plan. Read the
separate owner key on the Pi with `sudo cat /etc/agentrelay/owner.key` and enter
it in the phone using a private channel. Approve the plan. The Claude task
starts blocked, then completes after simulated Codex evidence is verified.
Both results show **Verified simulated evidence** in the updated APK.
Earlier APKs display the **SIMULATION** plan title and task statuses. The
simulated results have no GitHub PR links. Try the **Mock** tab to confirm
compatibility with the prior workflow.

The default `docker compose up` still starts the mock relay. The simulation
overlay loads no provider credential or socket. Its stored plans cannot be
claimed in pilot mode.

## 3. Check role sockets on the Pi without providers

Use rootful Docker with no UID remapping for this profile. The container runs as
UID/GID 10001. The host-side manager, Codex, and dispatcher run as 10002, 10003
and 10004. The installer fails on an occupied UID or a previously enabled role
configuration. It requires the Ubuntu `python3-venv` package.

```bash
sudo apt-get install -y python3-venv
sudo bash deploy/install-roles.sh
sudo systemctl is-active agentrelay-role@{manager,codex,dispatch}.socket
sudo stat -c '%n %a %u:%g' /run/agentrelay-{manager,codex,dispatch}.sock
compose_roles=("${compose_sim[@]}" -f compose.roles.yaml)
"${compose_roles[@]}" up -d --wait --wait-timeout 90 relay
"${compose_roles[@]}" exec -T relay id
sudo python3 - <<'PY'
import json
from pathlib import Path
from urllib.request import Request, urlopen

root = Path("/etc/agentrelay")
request = Request("http://127.0.0.1:8765/roles/health", headers={
    "Authorization": "Bearer " + (root / "relay.key").read_text().strip(),
    "X-AgentRelay-Owner-Key": (root / "owner.key").read_text().strip(),
})
result = json.load(urlopen(request, timeout=20))
assert {item["role"]: (item["uid"], item["relay_uid"]) for item in result["roles"]} == {
    "manager": (10002, 10001), "codex": (10003, 10001), "dispatch": (10004, 10001),
}
assert all(item["enabled"] is False for item in result["roles"])
print("Container peer and all three disabled role identities verified")
PY
for role in manager codex dispatch; do
  sudo -u "agentrelay-$role" test ! -r /etc/agentrelay/relay.key
  sudo -u "agentrelay-$role" test ! -r /etc/agentrelay/owner.key
  sudo -u "agentrelay-$role" test ! -w /run/docker.sock
  for other in manager codex dispatch; do
    if test "$role" != "$other"; then
      sudo -u "agentrelay-$role" test ! -r "/etc/agentrelay/$other.json"
      sudo -u "agentrelay-$role" test ! -x "/var/lib/agentrelay-$other"
    fi
  done
done
"${compose_sim[@]}" up -d --wait --wait-timeout 90 relay
```

Role-check blocks orchestration and reports only peer identities. The last
command restores simulation on the same volume and loopback port. Any failed
identity or permissions check blocks the live pilot.

## 4. Roll back to Phase 1

Use the backup directory from step 1. Stop the new relay. Import into a new
volume so the Phase 2A volume and backup both remain available.

```bash
relay_project=$(cat "$backup_dir/project")
relay_image=$(cat "$backup_dir/image")
docker compose -p "$relay_project" stop relay
restore_volume=$(docker volume create "${relay_project}_data_restore_$(date -u +%s)")
docker run --rm --network none --user 0:0 --entrypoint /bin/tar \
  --mount "type=volume,source=$restore_volume,target=/data" \
  --mount "type=bind,source=$backup_dir,target=/backup,readonly" \
  "$relay_image" -xzf /backup/relay-data.tgz -C /data
cat > "$backup_dir/rollback.compose.yaml" <<YAML
volumes:
  data:
    external: true
    name: $restore_volume
YAML
git switch --detach "$(cat "$backup_dir/commit")"
docker compose -p "$relay_project" -f compose.yaml -f "$backup_dir/rollback.compose.yaml" up -d --build relay
tailscale serve status --json | cmp - "$backup_dir/tailscale-serve.json"
```

Use the existing Phase 1 relay key source for this command, including the
original `.env` or exported key if applicable. Confirm the app in **Mock**
mode. Avoid `down --volumes` or pruning either volume.

## 5. Later disposable-repository pilots

After the independent reviews, provider terms, tested GitHub rulesets, verified
ARM64 isolation and separate owner authorization, follow the
[sequential provider pilot checklist](../docs/claude-trigger.md). Qualify one
provider at a time. Restrict the pilot registry to its agent and disposable
repositories. Verify the official ARM64 CLI release hash with a trusted
distribution source, install it root-owned under `/opt/agentrelay/bin/codex`,
and use official interactive ChatGPT sign-in separately under the manager role
and the Codex role, with `cli_auth_credentials_store="file"`. Keep the other
worker disabled. Set each enabled role's reviewed root-owned JSON configuration
with its UID, binary SHA-256, private home, and exact projects or environments.
A live GitHub-triggered adapter additionally requires the reviewed
pointer-only App trigger and protected refs. Keep owner and relay keys
separate from every provider credential.

Create two GitHub Apps. **Target reader** has Contents, Pull requests and
Checks read-only, with Metadata read implicit. Install it only on the
disposable target repositories. **Dispatcher** has Contents and Pull requests
write only on the private dispatch repository, plus implicit Metadata read.
Keep App private keys root-owned at mode 0600. Mint separate short-lived
installation tokens only after approval:

```bash
read -rp 'Target reader App ID: ' reader_app
read -rp 'Target reader installation ID: ' reader_installation
read -rp 'Disposable target repository ID: ' target_repo
sudo python3 deploy/mint-github-token.py --scope reader --app "$reader_app" \
  --installation "$reader_installation" --repo "$target_repo" \
  --key /etc/agentrelay/target-reader.pem --output /etc/agentrelay/github-read.token --group 10001

read -rp 'Dispatcher App ID: ' dispatch_app
read -rp 'Dispatcher installation ID: ' dispatch_installation
read -rp 'Private dispatch repository ID: ' dispatch_repo
sudo python3 deploy/mint-github-token.py --scope dispatcher --app "$dispatch_app" \
  --installation "$dispatch_installation" --repo "$dispatch_repo" \
  --key /etc/agentrelay/dispatcher.pem --output /etc/agentrelay/dispatch.token --group 10004
```

The relay receives only the reader token by file mount. The dispatcher gets
its own writer token and the target reader capability through systemd
`LoadCredential=`. Never mount App signing keys or tokens into manager or
Codex roles. For the later Claude pilot, install this explicit dispatcher
override and then restart that service after setting its reviewed config:

```bash
sudo install -d -m 0755 /etc/systemd/system/agentrelay-role@dispatch.service.d
sudo tee /etc/systemd/system/agentrelay-role@dispatch.service.d/credentials.conf >/dev/null <<'UNIT'
[Service]
LoadCredential=dispatch-token:/etc/agentrelay/dispatch.token
LoadCredential=target-read-token:/etc/agentrelay/github-read.token
UNIT
sudo systemctl daemon-reload
sudo systemctl restart agentrelay-role@dispatch.service
```

The pilot project registry must use the real disposable repository numeric ID,
exact base tip, reviewed result author IDs, and check names/App IDs. Point
`AGENTRELAY_PROJECTS_FILE` at that protected registry and use
`compose.yaml`, `compose.simulation.yaml`, `compose.roles.yaml`, and finally
`compose.pilot.yaml` in that order. The last overlay requires the explicit
`AGENTRELAY_ENABLE_LIVE=owner-approved` gate and
`AGENTRELAY_GITHUB_READ_TOKEN_FILE=/etc/agentrelay/github-read.token`.
Resume paused work after rotating expired tokens only once old attempts are
reconciled. Recreate the container and restart affected role services after
atomic token rotation so each sees the new file. Before an owner-approved pilot,
use only the simulation or role-check command above.

See the [review dispositions and merge sequence](phase-2a-review.md).

## Owner-confirmed simulation

The owner completed the simulation steps at
`a9f6405594175b95ce2b5757f7e606d759511437` on Raspberry Pi 5. Compose built and
reported healthy. An Android phone over private Tailscale HTTPS submitted a
request, approved with the separate owner key, and reached **Verified
simulated evidence**. Keep this working deployment in service while preparing
the roles with the [first Codex Cloud pilot runbook](codex-first-pilot.md).
