# Projects on the Pi: upgrade and first autonomous run

Projects is part of the Direct relay. You describe an idea in the app. The Codex manager plans it, and you approve
the GitHub repository. Codex Cloud then works through the backlog. The relay commits each result to an `agent/…`
branch, opens a PR, waits for that exact commit's GitHub Actions build and artifact, sends failures back to Codex, and
merges according to your autonomy setting. It stops at the iteration or time limit.

This upgrade keeps your Tailscale Serve hostname, relay and owner keys, Direct profiles, chats and Codex sign-in.
It needs a working [Direct Codex deployment](direct-chat.md). Claude stays as it is.

## 1. Back up

Run the backup block from [section 1 of the Pi guide](raspberry-pi.md#1-back-up-phase-1) in your checkout. It
stops the relay, archives the data volume, `/etc/agentrelay` and the Serve configuration, and prints
`$backup_dir`. Keep that shell open, because the later steps reuse `$relay_project`.

## 2. Check out the reviewed build

Use the full commit SHA shown on the consolidated PR. Install the APK from that same commit's `AgentRelay-debug`
artifact.

```bash
read -rp 'Full reviewed commit SHA: ' release_commit
[[ "$release_commit" =~ ^[0-9a-f]{40}$ ]] || exit 1
git fetch origin feat/20-canonical-projects || exit 1
git checkout --detach "$release_commit" || exit 1
```

## 3. Update the provider roles

Project turns use a separate role lane with a 30-minute limit. This lane is in the role code, which runs outside
the container. Both roles load the same files, so install them together.

```bash
sudo install -o root -g root -m 0644 server/{codex_cli,claude_local,direct,role_ipc,dispatch_contract}.py /opt/agentrelay/server/
sudo systemctl restart agentrelay-role@codex.service
systemctl is-active agentrelay-role@codex.socket
# Only if the Claude role is installed (Direct Claude):
systemctl list-unit-files 'agentrelay-role@claude.socket' >/dev/null && sudo systemctl restart agentrelay-role@claude.service
```

Direct chat continues to work as before. A Direct message to a conversation that a project turn is using is
refused with "Conversation is busy". Other conversations are not affected.

## 4. Create the GitHub token

The relay uses one fine-grained token for repository creation, commits, PRs, issues, CI evidence and merges.
Pick the narrowest option that works for you:

- **Recommended: a dedicated organization.** Create a free GitHub organization, for example `yourname-agents`.
  Set the token's resource owner to that organization with **All repositories**. The token then cannot reach
  your personal repositories. In the organization settings, allow fine-grained personal access tokens if
  prompted. In the app, enter the organization under **GitHub account or organization**.
- **Your personal account, all repositories.** This is simpler, but the token reaches every repository you own.
- **Existing repositories only.** Choose **Only select repositories** and omit Administration. Projects can then
  only use those repositories (**Continue existing** mode). Each one needs a `main` branch and a
  `.github/workflows/build.yml` that builds on push to `agent/**` and uploads the expected artifact (`app-debug`
  for Android, `package` for Python, `build` otherwise). The simplest way is to let Projects create a disposable
  repository first.

At github.com/settings/personal-access-tokens, choose **Generate new token**, set a 30–90 day expiry, and grant
these repository permissions:

| Permission | Access | Used for |
| --- | --- | --- |
| Administration | Read and write | Creating the approved repository. Omit for existing repositories only. |
| Contents | Read and write | Agent branches, commits and squash merges |
| Pull requests | Read and write | Opening and merging task PRs |
| Issues | Read and write | One tracking issue per task |
| Workflows | Read and write | Writing `.github/workflows/build.yml` when the repository is created |
| Actions | Read | Build runs, jobs, logs and artifacts: CI verification and failure details |

Metadata is added automatically. **Checks** is not needed (fine-grained tokens cannot be granted it), nor is
Commit statuses: the relay verifies CI and reads failure details through the Actions API. If a token could read check-run
annotations, the relay adds them to failure details; without them nothing is lost, and a missing detail is never
read as a passing build. The relay never deletes repositories, force-pushes, releases or deploys.

Builds on private repositories use your GitHub Actions minutes. Keep your Actions spending limit at $0 unless you
choose otherwise.

Store the token where only root and the relay's UID 10001 can read it:

```bash
sudo install -o root -g 10001 -m 0440 /dev/null /etc/agentrelay/projects-github.token
read -rsp 'Fine-grained GitHub token: ' gh_token; printf '\n'
printf '%s\n' "$gh_token" | sudo tee /etc/agentrelay/projects-github.token >/dev/null
unset gh_token
sudo -u agentrelay-codex test ! -r /etc/agentrelay/projects-github.token && echo "Codex role cannot read it: OK"
```

## 5. Rebuild the relay

Use the same Compose project, key files and providers as your Direct deployment, and add the Projects overlay.

```bash
export AGENTRELAY_RELAY_KEY_FILE=/etc/agentrelay/relay.key
export AGENTRELAY_OWNER_KEY_FILE=/etc/agentrelay/owner.key
export AGENTRELAY_PROJECTS_GITHUB_TOKEN_FILE=/etc/agentrelay/projects-github.token
export AGENTRELAY_ENABLE_LIVE=owner-approved
export AGENTRELAY_DIRECT_PROVIDERS=codex          # or codex,claude as before
overlays=(-f compose.yaml -f compose.direct.yaml -f compose.projects.yaml)
# overlays+=(-f compose.direct.claude.yaml)       # only if Claude was enabled
docker compose -p "$relay_project" "${overlays[@]}" up -d --build --wait relay
curl -f -o /dev/null http://127.0.0.1:8765/live
tailscale serve status
```

Install the matching APK over the current app. Open the sidebar and choose **Projects**. Settings should show
the GitHub account. If it says that no token is configured, check the file mode and `AGENTRELAY_PROJECTS_GITHUB_TOKEN_FILE`.

## 6. First autonomous run

Start with a small, disposable, private project.

1. **New project**:
   - Mode **New project** and a short idea, for example "A small Python command-line tool that converts Celsius
     and Fahrenheit, with pytest tests". Python builds are the fastest and most predictable first check: the
     workflow runs the tests and always uploads a `package` artifact. Android projects work the same way, but
     Gradle builds take about 5 minutes per CI run.
   - The organization from step 4.
   - **Private repository** on.
   - Code delivery **Relay edits**.
   - Planning **Essential questions**.
   - Autonomy **Approve every task** for the first run.
   - Limits of 6 iterations and 2 hours.
2. Answer the manager's questions, then approve the repository name. The relay creates the repository with
   `README.md`, `AGENTS.md` and the build workflow, and opens one issue per task.
3. Approve each task. The task row shows Codex working, then the PR, the CI result and any fix attempts.
4. When a build is verified, the project shows its artifact link. Approve the merge. After each merge, the manager
   reviews progress and can add tasks.
5. The run ends at **Backlog complete**, or it pauses at a limit. You can raise the limit or add feedback to
   continue. **Pause** and **Stop** take effect after the current step. A running Codex turn cannot be cancelled.

Once that run works, use **Approve milestones** or **Autonomous** for later projects.

### If something goes wrong

- **Blocked:** read the reason, fix the cause (token, workflow, a PR conflict), then tap **Resume**.
- **Inspect Cloud and GitHub (uncertain):** the relay lost track of an operation, such as a Codex turn, commit or
  merge, after the operation may have started. The screen names it. Check the Codex thread and the repository,
  then choose:
  - **Retry** repeats the step. It is safe after a lost Codex turn, or after a repository creation that left the
    repository in place. The relay adopts a repository it created itself.
  - **Skip task** drops the active task.
  - **Stop** stops the project.
- **Codex role:** `sudo journalctl -u agentrelay-role@codex.service -n 40 --no-pager`
- **Relay:** `docker compose -p "$relay_project" logs --tail 80 relay`

### Known limits

- **Relay edits:** Codex receives up to 14 source files from the branch, about 32 KB in total, and returns new
  files or exact replacements. Larger repositories still work, but Codex only sees part of the source.
- **Agent push:** experimental and unverified. It needs a Codex Cloud environment with push access, created by
  hand at chatgpt.com/codex/settings/environments. No supported headless way to create one exists.
- **Concurrency:** each provider runs one project turn at a time. Projects on different providers run at the
  same time; a project waiting for a busy provider shows `waiting_for`. Tasks inside one project still run one
  after another.
- **Migration:** projects from the earlier experimental #22 tables are not migrated.

## Models, usage and budgets

Configure these in **Settings → Project defaults** (all projects) or in a project's **Settings** tab. Each of the
four agent roles has its own model: the manager, the developer (worker), the troubleshooter (CI fixes) and the
optional reviewer. A role uses the project's setting first, then your default, then the provider default.

What the installed Codex CLI (0.177.4) supports, checked against its source:

| Setting | Behaviour |
| --- | --- |
| Model | Sent with `--model` when a Cloud thread starts. Resume keeps the thread's model. If you change a model, that agent starts a new thread, carrying a summary of the work so far. |
| Reasoning effort | Not supported for Cloud: the CLI rejects the setting. Requested efforts are recorded and shown as "not applied". |
| Confirmed model | Not reported, except when the provider reroutes to another model. In that case the activity view shows the new model as confirmed. |
| Tokens | Codex reports thread totals when it has them. The relay turns these into per-turn values. Turns without a report show "—", never zero. |
| Quota | Read from the Pi's Codex sign-in (`account/rateLimits/read`, read-only) and shown in Projects and in Resources. |

Escalation switches the developer and troubleshooter to a stronger model after a set number of failures on a task.
Budgets (agent turns, reported tokens, agent hours, and a quota percentage) pause the project when reached. The
rapid preset sends fewer source files per turn and runs fewer manager reviews, and it has no reviewer. Each of these
can be changed separately.

Usage, reroute notices and quota reads need the role files from step 3 of this revision. With older role files the
app shows usage and quota as unavailable.

## Claude agents (multi-provider)

Claude can take any agent seat: manager, developer, troubleshooter or reviewer. Choose a team in Settings, or set a
role's provider for one project. Teams that seat Claude are marked experimental until your first live pilot passes.

How a Claude turn runs:

- The relay sends the turn to the existing Claude role (`agentrelay-claude`, signed in with `claude auth login`).
- The role runs the official `claude -p` locally on the Pi, in headless mode, with no built-in tools and no MCP servers. It is **not** a Claude Cloud session.
- The role refuses the turn if the CLI reports any tool, an MCP server or an API-key credential source.
- Claude returns the same JSON edits as Codex relay delivery. The relay applies them, opens the PR, waits for CI on the exact SHA and merges by your policy, exactly as for Codex.
- Claude cannot push from Cloud, so a Claude developer needs relay delivery.

What is reported for Claude:

| Setting | Behaviour |
| --- | --- |
| Model | Sent with `--model` on every turn. A resumed Claude session can change model. |
| Reasoning effort | Sent with `--effort` (low, medium, high, xhigh, max). Shown as sent; the CLI does not echo it back. |
| Confirmed model | Taken from the result's per-model usage. |
| Tokens | Reported per turn. |
| Quota | Observed in turns (`rate_limit_event`). There is no standalone query, so it is as fresh as the last Claude turn. |

**Failover.** Set a fallback for a role, for example a Claude developer that falls back to Codex. A turn can be refused because:
- the usage limit is reached;
- the CLI is signed out;
- three turns in a row failed.

In each case nothing was delivered. The project then either asks you (the default), moves the role automatically, or pauses, depending on the project's failover setting. The new provider starts a fresh session with a summary of the project. A task moves at most twice.

**Setup:**
1. Enable the Claude role as in [the Direct chat guide](direct-chat.md). Use the Claude Code CLI 2.1.347 or later; older versions may not accept `--tools ""` or `--effort`.
2. Add `claude` to `AGENTRELAY_DIRECT_PROVIDERS`, and add the `compose.direct.claude.yaml` overlay in step 5.

Claude Cloud sessions (claude.ai/code) are not used for projects. A queued Cloud message gives no completion result.

## Roll back

Check out `$(cat "$backup_dir/commit")`, reinstall that revision's role files with the step 3 command, and
restart the relay with your previous overlays (without `compose.projects.yaml`). The Projects tables stay in
SQLite unused. To restore the data volume completely, follow the restore steps in [the Pi guide](raspberry-pi.md#4-roll-back-to-phase-1)
using `$backup_dir/relay-data.tgz`.
