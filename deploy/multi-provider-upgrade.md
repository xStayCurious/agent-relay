# Multi-provider upgrade (Codex + Claude agents)

This upgrades a Pi that already runs Projects (see [projects-autopilot.md](projects-autopilot.md)). It keeps:
- the data volume (Direct profiles, chats and projects);
- `/etc/agentrelay`, with the relay and owner keys and the GitHub token;
- the Codex and Claude sign-ins in `/var/lib/agentrelay-{codex,claude}`;
- Tailscale Serve.

Stored projects migrate in place: names, task titles, and "not recorded" for usage from before tracking. Run every block in one shell on the Pi.

**Already upgraded to an earlier commit of this branch?** Run steps 0, 1 and 2, then `sudo systemctl restart
agentrelay-role@claude.service`, then step 4. The Claude CLI and its sign-in (step 3) stay as they are. The role files
carry Claude model discovery; without them the app lists only Claude's documented aliases. Step 4 also installs PyYAML
in the relay image, which the repository check uses to read workflow triggers.

**Upgrading for the resilience fixes (GitHub recovery, time budgets, model checks):**
1. Pause the project.
2. Run step 1.
3. Rebuild the relay with step 4.
4. Install the APK.
5. Resume.

Role files, the Claude CLI and sign-ins are unchanged. A project's earlier time shows as untracked and does not count
against its budget, so a project paused at its time limit can continue. Set **Agent minutes** in the project's
Settings to cap provider execution separately. If a Claude role is held for a model mismatch, change its model in
Settings or tap **Resume** to accept the model that ran.

**Projects blocked by "GitHub 403 on GET …/check-runs … checks=read":** rebuild the relay (step 1, then step 4); no
APK or token change is needed. At start the relay resumes each project blocked only by that error. The failed run
counts once, its failure details come from the Actions jobs and logs, and the fixing turn starts from them. Earlier
tasks, merged work and sessions are kept.

**Agents could not see the files they needed (documentation-only tasks):** rebuild the relay (step 1, then step 4) and
install the matching APK. At start, the relay reads (only reads) the merged pull requests of completed tasks. Tasks
that merged documentation only show under **Completed without implementation**; tap **Reopen** on each. See
[docs/repository-context.md](../docs/repository-context.md).

**Existing repositories:** the Projects token needs, for each repository the relay works in:
- Contents: Read and write;
- Pull requests: Read and write;
- Issues: Read and write;
- Actions: Read (CI runs, jobs, logs and artifacts);
- Metadata: Read.

No Checks permission is needed; fine-grained tokens cannot have one.

Adding the AgentRelay workflow also needs Workflows: Read and write; skip it if you add workflows yourself. A
fine-grained token sees only the repositories listed under its Repository access. After the upgrade, open a blocked
existing-repository project and tap **Re-check repository**.

## 0. Let the live project reach a quiet point

In the app, tap **Pause** on the running project and wait until it shows **Paused**. A relay restart during a Codex
turn would freeze that project for inspection (safe, but it needs your Retry).

## 1. Back up and check out

Run the backup block from [the Pi guide](raspberry-pi.md#1-back-up-phase-1) and keep the shell open. It stops the relay and
sets `$relay_project` and `$backup_dir`. Then check out the reviewed commit:

```bash
read -rp 'Full reviewed commit SHA: ' release_commit
[[ "$release_commit" =~ ^[0-9a-f]{40}$ ]] || exit 1
git fetch origin feat/20-canonical-projects && git checkout --detach "$release_commit" || exit 1
```

## 2. Role files and the Claude unit drop-in

```bash
sudo install -o root -g root -m 0644 server/{codex_cli,claude_local,direct,role_ipc,dispatch_contract}.py /opt/agentrelay/server/
sudo install -D -m 0644 deploy/systemd/claude-role.conf \
  /etc/systemd/system/agentrelay-role@claude.service.d/claude-role.conf
sudo systemctl daemon-reload
sudo systemctl restart agentrelay-role@codex.service
```

The drop-in gives the Claude role the same upstream-DNS binding as Codex, because the role blocks the 127.0.0.53 stub.
It also raises the role's memory limit for project turns. The role keeps every other restriction:
- user `agentrelay-claude`;
- `ProtectSystem=strict`;
- `ProtectHome`;
- no capabilities;
- no access to the relay's data, Docker or Tailscale addresses.

## 3. Claude Code CLI 2.1.347 (ARM64, official npm package)

The relay needs 2.1.347 or later: it uses `--tools ""`, `--effort` and the stream-json `rate_limit_event`. The
`linux-arm64` package is Anthropic's glibc build for Ubuntu on the Pi.

The block below:
- verifies the registry's SHA-512 integrity and the SHA-256 of the executable;
- keeps the previous binary for rollback;
- re-pins `binary_sha256` in `/etc/agentrelay/claude.json`. The role refuses an unpinned executable.

The sign-in in `/var/lib/agentrelay-claude` is untouched.

```bash
ver=2.1.347
want_tgz=w43y3GcHNgd0OBGfg5jZHyIqlvEqriCvQ7ky4wiI7H6NAra3kyedCJiqA2iHD5h4NSkMhxoqkFnuzlOZbzglOw==
want_bin=de4bc35db98b4fe09ebfb22ef405aa2f713b6fb51789540b82af90d765c34874
work=$(mktemp -d) && cd "$work" || exit 1
curl -fsSLo claude.tgz "https://registry.npmjs.org/@anthropic-ai/claude-code-linux-arm64/-/claude-code-linux-arm64-$ver.tgz"
test "$(openssl dgst -sha512 -binary claude.tgz | base64 -w0)" = "$want_tgz" || exit 1
tar -xzf claude.tgz package/claude
test "$(sha256sum package/claude | cut -d' ' -f1)" = "$want_bin" || exit 1
sudo test -e /opt/agentrelay/bin/claude && sudo cp -p /opt/agentrelay/bin/claude "$backup_dir/claude.previous"
sudo install -d -o root -g root -m 0755 /opt/agentrelay/bin
sudo install -o root -g root -m 0755 package/claude /opt/agentrelay/bin/claude
cd - >/dev/null && rm -rf "$work"
sudo python3 - "$want_bin" <<'PY'
import json, sys
from pathlib import Path
path = Path("/etc/agentrelay/claude.json")
data = json.loads(path.read_text())
data.update(binary="/opt/agentrelay/bin/claude", binary_sha256=sys.argv[1], enable_live=True, enable_direct=True)
path.write_text(json.dumps(data, indent=2) + "\n")
PY
sudo -u agentrelay-claude env HOME=/var/lib/agentrelay-claude /opt/agentrelay/bin/claude --version
```

**Subscription, never API billing.** Check the sign-in as the role:

```bash
sudo -u agentrelay-claude env HOME=/var/lib/agentrelay-claude /opt/agentrelay/bin/claude auth status --json
```

It must show `"loggedIn": true`, `"authMethod": "claude.ai"` and `"apiProvider": "firstParty"`. If it does not, run
`sudo -u agentrelay-claude env HOME=/var/lib/agentrelay-claude /opt/agentrelay/bin/claude auth login --claudeai`
and complete it in your browser.

The relay enforces this on every project turn, in three ways:
- **Before the turn:** the role checks the status above and refuses the turn otherwise.
- **Environment:** the CLI runs with only `HOME`, `PATH`, `LANG` and two switches that disable self-update and telemetry. An inherited `ANTHROPIC_API_KEY` can never reach it.
- **During the turn:** the role aborts if the CLI reports any API-key credential source. This includes a key or `apiKeyHelper` placed in the role's own `~/.claude/settings.json`, and the abort happens before any model request.

Do not create such settings there.

```bash
sudo systemctl enable --now agentrelay-role@claude.socket
sudo systemctl restart agentrelay-role@claude.service
stat -c '%U:%G %a' /run/agentrelay-claude.sock   # expect agentrelay:agentrelay 660
```

## 4. Rebuild the relay with both providers

```bash
export AGENTRELAY_RELAY_KEY_FILE=/etc/agentrelay/relay.key
export AGENTRELAY_OWNER_KEY_FILE=/etc/agentrelay/owner.key
export AGENTRELAY_PROJECTS_GITHUB_TOKEN_FILE=/etc/agentrelay/projects-github.token
export AGENTRELAY_ENABLE_LIVE=owner-approved
export AGENTRELAY_DIRECT_PROVIDERS=codex,claude
overlays=(-f compose.yaml -f compose.direct.yaml -f compose.direct.claude.yaml -f compose.projects.yaml)
docker compose -p "$relay_project" "${overlays[@]}" up -d --build --wait relay
curl -f -o /dev/null http://127.0.0.1:8765/live
tailscale serve status
```

`compose.direct.claude.yaml` mounts `/run/agentrelay-claude.sock` read-only into the relay. At start, the relay checks
that the socket is owned by UID 10001 and that the role answers with its own UID (10005).

Install the APK from the same commit. Then check in the app:
- **Resources tab:** Claude shows as **CLI on relay host**, with health `ok` or no quota yet.
- **Settings tab:** shows the development teams. Under **Agents**, set a role to Claude and tap **Choose**: the list
  says "discovered by the Claude role" and shows only Claude models (Codex models appear only under Codex).
- **Saved Codex-era settings:** a role that shows **Needs correction** pairs a model with the wrong provider. Choose a
  model from that provider, or switch the provider back, and save. Projects with such a role pause as **Blocked** rather
  than sending it.
- **Paused project:** resume it. It keeps its Codex team, its threads, and any token history marked "not recorded".

## 5. First mixed-provider project (recommended settings)

1. **New project:** a small Python CLI with pytest tests (fast, predictable CI), a private repository, and **Relay edits**.
   - Planning: **Essential questions**.
   - Autonomy: **Approve every task**.
   - Limits: 6 iterations, 3 hours.
2. **Team:** **Codex builds, Claude reviews** (`codex-claude-review`). This is the smallest Claude seat: Claude only reads the verified diff and approves or requests changes. In the Settings tab, set **Reviewer before merge** on; the Rapid preset leaves it off.
3. **Claude reviewer** (Settings tab → **Agents** → Reviewer → Claude):
   - Model `sonnet` from the Claude list, effort `medium`.
   - Fallback **Codex**.
   - Failover **Ask before failover**.
4. **Resource budgets** (Settings tab):
   - **Claude turns:** 30.
   - **Pause at quota %:** 90.
5. **Watch the Agents tab:**
   - The reviewer node is Claude, labelled **CLI on relay**, with a confirmed model and tokens after its first turn.
   - The Resources tab shows Claude's five-hour window once a turn has reported it.
6. **When that passes, repeat with Claude builds, Codex reviews** (`claude-codex-review`). Claude then writes the edits, and the relay still applies and verifies them.

## Logs and rollback

- Claude role: `sudo journalctl -u agentrelay-role@claude.service -n 40 --no-pager`
- Relay: `docker compose -p "$relay_project" logs --tail 80 relay`

To roll back:
1. Check out `$(cat "$backup_dir/commit")` and reinstall its role files with the step 2 command.
2. Remove the drop-in, then run `sudo systemctl daemon-reload`.
3. If you replaced the CLI, restore `$backup_dir/claude.previous` to `/opt/agentrelay/bin/claude`, and its pin from `$backup_dir/agentrelay-config.tgz`.
4. Restart with your previous overlays.

The added SQLite columns and fields are ignored by older builds.
