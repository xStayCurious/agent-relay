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

## 3. Update the Codex role

Project turns use a separate role lane with a 30-minute limit. This lane is in the role code, which runs outside
the container.

```bash
sudo install -o root -g root -m 0644 server/{codex_cli,direct,role_ipc,dispatch_contract}.py /opt/agentrelay/server/
sudo systemctl restart agentrelay-role@codex.service
systemctl is-active agentrelay-role@codex.socket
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
| Actions | Read | Build runs, logs and artifacts |

Metadata is added automatically. The relay never deletes repositories, force-pushes, releases or deploys.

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
- **Concurrency:** one Codex project turn runs at a time, across all projects.
- **Migration:** projects from the earlier experimental #22 tables are not migrated.

## Roll back

Check out `$(cat "$backup_dir/commit")`, reinstall that revision's role files with the step 3 command, and
restart the relay with your previous overlays (without `compose.projects.yaml`). The Projects tables stay in
SQLite unused. To restore the data volume completely, follow the restore steps in [the Pi guide](raspberry-pi.md#4-roll-back-to-phase-1)
using `$backup_dir/relay-data.tgz`.
