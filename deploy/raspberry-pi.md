# Raspberry Pi 5 upgrade

The owner verified the Phase 1 server on a Pi 5 with Ubuntu 24.04 ARM64.
Docker Compose built and started the relay, Tailscale Serve provided private
HTTPS, and the earlier Phase 2A Android debug APK authenticated and observed
a Phase 1 mock task progress through queued, running and completed. The
Phase 2A server and live providers still require host verification.

## Mock-only upgrade after review and owner approval

Run these commands in the existing Phase 1 checkout on the Pi, using the same
Compose project and the existing private key source. Keep any existing
`COMPOSE_PROJECT_NAME` or `-p` argument identical for every command. Leave
the Tailscale configuration and Serve listener in place.

```sh
git status --short --branch
docker compose ps
relay_container=$(docker compose ps -q relay)
relay_volume=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$relay_container")
test -n "$relay_volume"
docker volume inspect "$relay_volume" --format '{{.Name}}'
tailscale serve status
previous_commit=$(git rev-parse HEAD)
printf 'Rollback commit: %s\n' "$previous_commit"
```

Stop only the relay and make a backup of the full volume, including WAL files.
Keep the backup private and verify the archive before the upgrade. The commands
assume the Phase 1 Compose image is present in the local Docker cache.

```sh
backup_dir="$PWD/relay-backup-$(date -u +%Y%m%dT%H%M%SZ)"
install -d -m 700 "$backup_dir"
relay_image=$(docker inspect --format '{{.Image}}' "$relay_container")
docker compose stop relay
docker run --rm --user 0:0 --entrypoint /bin/tar \
  --mount "type=volume,source=$relay_volume,target=/data,readonly" \
  --mount "type=bind,source=$backup_dir,target=/backup" \
  "$relay_image" -czf /backup/relay-data.tgz -C /data .
sudo chown "$(id -u):$(id -g)" "$backup_dir/relay-data.tgz"
chmod 600 "$backup_dir/relay-data.tgz"
tar -tzf "$backup_dir/relay-data.tgz"
git fetch origin main
git merge --ff-only origin/main
docker compose up -d --build --wait --wait-timeout 90 relay
curl --fail --silent --show-error -o /dev/null http://127.0.0.1:8765/live
tailscale serve status
```

Confirm the running container still mounts `$relay_volume` at `/data`. On the
phone, use the existing private hostname and relay key in **Mock** mode, submit
a new mock request, confirm all three statuses, and reconnect to a known task.
Keep the backup and rollback commit until both checks pass. Avoid
`docker compose down --volumes`, volume pruning, and changing the Serve target.
If the build fails, stop any newly created relay and inspect logs. Restore the
archive into a **new** named volume before rollback if data restoration is
needed, then override only the data volume mapping and keep the original for
diagnosis. Run the prior reviewed commit against the restored copy.

## Future isolated provider services

The default Compose and app factory are mock-only. The example systemd socket
units in `deploy/systemd` are for a separately reviewed provider pilot. Do not
install or start these units during the mock upgrade.

- Reserve a Linux user and group each for `agentrelay`, `agentrelay-manager`,
  `agentrelay-codex` and `agentrelay-dispatch`. Give each role its own private state and working
  directory. Use a root-owned application tree and pinned release binaries.
- Role config lives in `/etc/agentrelay/{manager,codex,dispatch}.json` and is root-owned.
  Configure `role_uid`, `relay_uid` and `enable_live: false` for every role.
  The manager and Codex roles also require `binary`, `binary_sha256`, `home`
  and `cwd`. Manager `projects` holds the allowlisted
  context for each project. Codex `environments` maps numeric repository IDs
  to saved environments. The relay can use `PlannerClient` and `CodexClient`
  from `server/role_ipc.py` after running under the designated relay UID.
  Use `ClaudeClient` for both the publisher and Claude adapter. Its dispatcher
  service reads a protected dispatch-repository ID and branch, App bot ID,
  and a map of numeric repository IDs to names. Supply `dispatch-token` and
  `target-read-token` through a root-owned systemd drop-in with
  `LoadCredential=` only on the dispatch service. Use scoped, short-lived
  installation tokens and rotate the service before expiry during qualification.
- For a later approved pilot, perform official interactive sign-in under each
  role and verify local ChatGPT file-mode auth. Keep login, relay database,
  GitHub credentials, owner capability and Docker access in separate privilege
  domains. A scoped App installation credential is needed for the dispatch writer.
- Independently prove role UIDs cannot read the other role's login directory,
  the relay database or environment, its owner key, the Docker socket, or
  developer configuration. Prove a non-relay UID cannot make IPC calls. Test
  against the installed ARM64 system, including the actual mounts and groups.
  Scope egress on the pilot host. The sample units provide filesystem, process
  and UID isolation, with the role boundary checked at the Unix socket.

Keep `/etc/agentrelay` root-owned and grant each role access only to its own
config. Use mode `0640` with a role-specific group. Configure GitHub write and
read grants with distinct scoped App installation tokens. The owner-operation
and merge sequence is in [the review disposition](phase-2a-review.md).
