# First Codex Cloud task on the Pi

This is a one-task, Codex-only qualification using the Phase 2A relay. It
needs no Claude credentials, Claude trigger, dispatch writer, or Phase 3 work.
The simulation remains the default approved deployment. Only the owner may
authorize the steps that use a real account or start the pilot.

## 1. Confirm the gates and verify disabled roles

**Owner actions.** Confirm this exact revision's independent review and
approve it for your Pi. Confirm the intended unattended, private subscription
usage under the applicable OpenAI terms and workspace settings. Obtain the
clearance documented in [FEASIBILITY.md](../FEASIBILITY.md) before starting a
provider. Verify outbound restrictions for the role identities under your
host policy, including the separate GitHub/App path. Leave the provider
disabled if the reviewed allowlist, systemd isolation or identity checks fail.

Use the existing simulation checkout and, after reviewing the
[backup procedure](raspberry-pi.md), fetch and switch to the full reviewed
pilot-preparation commit. Leave the running simulation container in place.
The helper installs only disabled role services. It checks kernel peer UIDs
through a one-shot Compose container with no published port and no access to
the persistent database volume. It checks credential and sibling-role access
inside the actual systemd mount namespaces, then confirms the running
simulation container is still healthy.

```bash
sudo apt-get install -y python3-venv
read -rp 'Existing Compose project name: ' relay_project
read -rp 'Full reviewed commit checked out on this Pi: ' reviewed_sha
sudo bash deploy/prepare-codex-pi.sh "$reviewed_sha" "$relay_project"
```

Expect disabled manager UID 10002, Codex UID 10003 and dispatcher UID 10004,
each with relay peer UID 10001. The Pi's physical simulation milestone did
not exercise those roles. Preserve the successful probe output with this
revision and omit secret material from review evidence.

## 2. Install and sign in with the official CLI

**Owner actions.** Verify the asset and digest against the official release
listed below. Enable device-code login for your ChatGPT account or workspace
if an admin setting requires it. Use an approved account with access to the
Codex Cloud environment. Complete each interactive device sign-in yourself.
Any login that cannot be completed with the official CLI keeps the pilot off.

```bash
set -o pipefail
codex_asset=codex-aarch64-unknown-linux-musl.tar.gz
codex_release=https://github.com/openai/codex/releases/download/rust-v0.177.4
codex_archive_sha=191243322a421a9d6004051abae7258438566b726ac748d91a10c6aaf01bfeff
codex_stage=$(mktemp -d)
curl -fL "$codex_release/$codex_asset" -o "$codex_stage/$codex_asset" &&
  printf '%s  %s\n' "$codex_archive_sha" "$codex_stage/$codex_asset" | sha256sum -c - ||
  exit 1
tar -xzf "$codex_stage/$codex_asset" -C "$codex_stage" || exit 1
sudo install -d -o root -g root -m 0755 /opt/agentrelay/bin || exit 1
sudo install -o root -g root -m 0755 "$codex_stage/${codex_asset%.tar.gz}" /opt/agentrelay/bin/codex || exit 1
test "$(/opt/agentrelay/bin/codex --version)" = 'codex-cli 0.177.4' || exit 1
codex_binary_sha=$(sha256sum /opt/agentrelay/bin/codex | cut -d' ' -f1)

for role in manager codex; do
  role_user="agentrelay-$role"
  role_home="/var/lib/$role_user"
  sudo install -d -o "$role_user" -g "$role_user" -m 0700 "$role_home/.codex" || exit 1
  sudo -u "$role_user" env -i PATH=/usr/bin:/bin HOME="$role_home" CODEX_HOME="$role_home/.codex" \
    /opt/agentrelay/bin/codex -c 'cli_auth_credentials_store="file"' \
    -c 'forced_login_method="chatgpt"' login --device-auth || exit 1
  sudo -u "$role_user" env -i PATH=/usr/bin:/bin HOME="$role_home" CODEX_HOME="$role_home/.codex" \
    /opt/agentrelay/bin/codex -c 'cli_auth_credentials_store="file"' login status || exit 1
  sudo -u "$role_user" python3 - "$role_home/.codex/auth.json" <<'PY' || exit 1
import json, os, stat, sys
path = sys.argv[1]
st = os.stat(path, follow_symlinks=False)
assert stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o077 == 0
with open(path, encoding="utf-8") as source:
    assert json.load(source).get("auth_mode") == "chatgpt"
print("Private official ChatGPT file-mode login verified locally")
PY
done
```

Open only the URL that the official CLI prints. Keep device codes and
`auth.json` inside the local workflow. No token copying, API key, or
standalone inference credential is needed. Tagged source confirms device auth,
file-mode configuration, and the saved-environment Cloud launch. The adapter
passes the documented Git-check override because the isolated role runs
outside a local checkout. The approved environment ID, not the local working
directory, selects the cloud repository. Local status does not prove live
Cloud authorization. [Official release](https://github.com/openai/codex/releases/tag/rust-v0.177.4) · [Official auth guide](https://developers.openai.com/codex/auth) · [Pinned Cloud CLI rules](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/utils/cli/src/cloud_options.rs)

## 3. Create one disposable GitHub repository and environment

**Owner actions.** Create a private repository in an approved disposable
account or organization. It needs only `README.md` and a workflow such as
the sample below. Protect `main` from direct pushes by the Cloud identity.
Require reviews and the check, and verify that the Cloud integration cannot
push elsewhere. Keep the base tip fixed until the pilot result is verified.

```yaml
name: Pilot
on: [push, pull_request]
permissions:
  contents: read
jobs:
  pilot-readme:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v5
      - run: test -s README.md
```

Connect only this repository to a saved [Codex Cloud environment](https://chatgpt.com/codex).
Use the official UI to determine the environment ID. Review network access
and secrets for that environment, use only the intended workspace, and record
the numeric repository ID, exact `main` tip, authorized result author ID and
the check's display name and GitHub App ID. The authenticated GitHub CLI
commands below are optional convenience on your owner workstation. Its
credential stays on that workstation.

```bash
read -rp 'Disposable owner/repository: ' pilot_repo
gh api "repos/$pilot_repo" --jq '.id'
gh api "repos/$pilot_repo/git/ref/heads/main" --jq '.object.sha'
gh api user --jq '.id'
read -rp 'Pinned main SHA: ' pilot_base
gh api "repos/$pilot_repo/commits/$pilot_base/check-runs" \
  --jq '.check_runs[] | [.name, .app.id, .head_sha, .conclusion] | @tsv'
```

**Owner actions.** Install a **Target reader** GitHub App only on that
repository with Contents, Pull requests and Checks read-only plus implicit
Metadata read. Secure its PEM on the Pi as root at mode 0600. Mint the scoped
short-lived token shortly before the pilot using the
[reader commands](raspberry-pi.md#5-later-disposable-repository-pilots).
Skip every Dispatcher token and Claude credential step. Verify the expected
Cloud account, App permissions and branch restrictions on the disposable
repository before starting the relay.

## 4. Stage Codex-only configuration and start only after clearance

In the same Pi shell, record the reviewed identifiers. The following writes a
separate registry. It preserves the simulation registry and both existing
Android keys. It also creates the two staged, disabled role configs.

```bash
read -rp 'Disposable lowercase owner/repository: ' pilot_repo
read -rp 'Numeric repository ID: ' pilot_repo_id
read -rp 'Pinned main SHA: ' pilot_base
read -rp 'Allowed result author numeric ID: ' pilot_author
read -rp 'Required check display name: ' pilot_check
read -rp 'Required check GitHub App numeric ID: ' pilot_check_app
read -rp 'Saved Codex Cloud environment ID: ' pilot_env
sudo python3 - "$pilot_repo" "$pilot_repo_id" "$pilot_base" "$pilot_author" "$pilot_check" \
  "$pilot_check_app" "$pilot_env" "$codex_binary_sha" <<'PY' || exit 1
import json, os, re, sys, tempfile
from pathlib import Path

repo, rid, base, author, check, app, env, binary_hash = sys.argv[1:]
assert re.fullmatch(r"[a-z0-9-]+/[a-z0-9_.-]+", repo)
assert re.fullmatch(r"[a-f0-9]{40}", base) and re.fullmatch(r"[a-f0-9]{64}", binary_hash)
assert re.fullmatch(r"[A-Za-z0-9_-]{1,128}", env)
assert int(rid) > 0 and int(author) > 0 and int(app) > 0 and check.strip()
root = Path("/etc/agentrelay")

def install(path, value, gid, mode):
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
        try:
            f.write((json.dumps(value, indent=2) + "\n").encode())
            f.flush()
            os.fchown(f.fileno(), 0, gid)
            os.fchmod(f.fileno(), mode)
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)

assert all(json.loads((root / f"{role}.json").read_text())["enable_live"] is False
           for role in ("manager", "codex", "dispatch"))
install(root / "projects.codex-pilot.json", {"projects": {repo: {
    "repository_id": int(rid), "base_branch": "main", "base_sha": base,
    "allowed_roots": ["README.md"], "agents": ["codex"],
    "required_checks": {check: int(app)}, "result_author_ids": [int(author)],
}}}, 10001, 0o440)
for role, uid, extra in [
    ("manager", 10002, {"projects": {repo: {"allowed_roots": ["README.md"], "agents": ["codex"]}}}),
    ("codex", 10003, {"environments": {rid: env}}),
]:
    path = root / f"{role}.json"
    current = json.loads(path.read_text())
    install(path, {**current, **extra, "binary_sha256": binary_hash, "enable_live": False}, uid, 0o640)
PY
```

**Owner decision.** Verify the proposed configuration, installed role proof,
account permissions, terms and disposable repository scope. Continue only if
you approve **one live Codex Cloud task**. The following activation runs
during a short maintenance window on the same loopback listener. It leaves
the simulation database on its original volume and Tailscale Serve intact.

```bash
read -rp 'Type owner-approved to permit one live Codex pilot: ' pilot_approval
test "$pilot_approval" = owner-approved || exit 1
sudo python3 - <<'PY' || exit 1
import json
from pathlib import Path
cfg = Path("/etc/agentrelay")
assert json.loads((cfg / "dispatch.json").read_text())["enable_live"] is False
for role in ("manager", "codex"):
    path = cfg / f"{role}.json"
    data = json.loads(path.read_text())
    assert data["enable_live"] is False
    data["enable_live"] = True
    path.write_text(json.dumps(data, indent=2) + "\n")
PY
sudo systemctl restart agentrelay-role@manager.service agentrelay-role@codex.service || exit 1
export AGENTRELAY_RELAY_KEY_FILE=/etc/agentrelay/relay.key
export AGENTRELAY_OWNER_KEY_FILE=/etc/agentrelay/owner.key
export AGENTRELAY_PROJECTS_FILE=/etc/agentrelay/projects.codex-pilot.json
export AGENTRELAY_GITHUB_READ_TOKEN_FILE=/etc/agentrelay/github-read.token
export AGENTRELAY_ENABLE_LIVE="$pilot_approval"
pilot_volume=$(docker volume create "${relay_project}_codex_pilot_$(date -u +%s)")
pilot_overlay=$(mktemp /tmp/agentrelay-pilot-compose.XXXXXXXX.yaml)
cat > "$pilot_overlay" <<YAML
volumes:
  data:
    external: true
    name: $pilot_volume
YAML
docker compose -p "$relay_project" -f compose.yaml -f compose.simulation.yaml \
  -f compose.roles.yaml -f compose.pilot.yaml -f "$pilot_overlay" \
  up -d --build --wait --wait-timeout 90 relay
```

If activation fails, run the restoration commands below before another attempt.

## 5. Submit, verify, and restore

**Owner actions.** Use the local helper for the first request so you retain
its plan ID for evidence verification, including on an older APK. Read the
full plan and enter its exact digest only if it requests one Codex task,
changes only `README.md`, and opens a PR without merging. The helper refuses
a plan outside those constraints and requires an interactive confirmation.
Keep the printed plan ID.

```bash
sudo python3 deploy/codex-pilot-request.py propose "$pilot_repo"
read -rp 'Printed plan ID: ' pilot_plan
sudo python3 deploy/codex-pilot-request.py status "$pilot_plan"
```

If you lose the proposal response, use the same ID with
`propose "$pilot_repo" "$pilot_plan"`. After approval, use **status** rather
than submitting again. If the relay reports uncertainty, inspect the existing
Cloud thread and GitHub. Verify a result on the original attempt if it exists.
Preserve the thread ID, plan ID and logs on failure. A timeout is not permission
to launch a replacement.

Once the single authorized result PR has the exact approved scope and the
required green check, independently review it without merging. Verify the
same PR through AgentRelay:

```bash
read -rp 'Result PR number: ' pilot_pr
sudo python3 deploy/codex-pilot-request.py verify "$pilot_plan" "$pilot_pr"
sudo python3 deploy/codex-pilot-request.py status "$pilot_plan"
```

Success requires an observed Cloud thread, an independently checked PR and
a relay result with its pinned head SHA. An acknowledgement alone is
insufficient. Record sanitized IDs, checks and disposition. A result marked
`unknown` without verified evidence stays unresolved.

**Owner actions.** Pause/reconcile any in-flight work first. Disable manager
and Codex roles, retain the pilot volume for evidence, and restore the existing
simulation. Revoke or let the reader token expire per the approved procedure.
Verify simulation on the same Android hostname after this step.

```bash
docker compose -p "$relay_project" -f compose.yaml stop relay
sudo systemctl stop agentrelay-role@manager.service agentrelay-role@codex.service
sudo python3 - <<'PY'
import json
from pathlib import Path
for role in ("manager", "codex"):
    path = Path("/etc/agentrelay") / f"{role}.json"
    data = json.loads(path.read_text())
    data["enable_live"] = False
    path.write_text(json.dumps(data, indent=2) + "\n")
PY
unset AGENTRELAY_ENABLE_LIVE AGENTRELAY_GITHUB_READ_TOKEN_FILE
export AGENTRELAY_PROJECTS_FILE=/etc/agentrelay/projects.simulation.json
docker compose -p "$relay_project" -f compose.yaml -f compose.simulation.yaml \
  up -d --wait --wait-timeout 90 relay
tailscale serve status
```
