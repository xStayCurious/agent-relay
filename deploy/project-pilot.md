# First project from Android

This opt-in pilot uses one GitHub owner, a trusted template, and the existing
Direct Codex Cloud account. Each approved task must produce a new push on the
project's work branch. The relay checks the task marker on the head commit, branch, ancestry, workflow file,
successful push run and a nonexpired artifact on the same commit. A green
build verifies the template's checks. The owner evaluates product acceptance.

## Prepare GitHub once

Use a disposable GitHub organization or account. Make a private **template
repository** containing the contents of [project-template](project-template),
including the hidden `.github` directory. For example, on a machine with
GitHub CLI signed in and permission to create the starter, run these commands
from this checkout. Substitute your GitHub owner.

```bash
(
  set -eu
  owner=YOUR_GITHUB_OWNER
  starter=$(mktemp -d)
  cp -R deploy/project-template/. "$starter/"
  cd "$starter"
  git init -b main
  git add .
  git commit -m "Seed static prototype build"
  gh repo create "$owner/relay-starter" --private --source=. --remote=origin --push
  gh repo edit "$owner/relay-starter" --template
)
```

The sample checks and packages a static website. For another target, supply
your own trusted template with a push workflow at
`.github/workflows/agentrelay.yml` for `agentrelay-*` branches and upload
the build as `agentrelay-build`. Use GitHub-hosted runners, read-only job
permissions, no inherited secrets and a spending limit. Protect the default
branch and workflow paths. Only grant the Codex integration access to the
disposable project. Keep merges, deployments and releases owner-controlled.

Create a short-lived [fine-grained GitHub token](https://github.com/settings/personal-access-tokens)
for the chosen owner. Creating from a template requires Administration write
and Contents read. Grant Actions read for build evidence. For the static site
pilot, choose Contents write so the relay can create a work branch and write
`site/index.html`. The token must cover
the template and newly created repositories. Use a dedicated pilot owner
because all-repositories administration access is powerful. The relay reads
this token from a file and never passes it to Codex or the phone.

## Upgrade the existing Direct Pi

Run in Bash from the new checkout with both existing role sockets active.
Keep any custom Direct key paths and legacy profile file exports. If you
already run the PR #18 discovery role, the host files are current.

```bash
(
  set -eu
  read -rp 'Existing Compose project: ' relay_project
  read -rp 'GitHub owner: ' AGENTRELAY_PROJECT_OWNER
  export AGENTRELAY_PROJECT_OWNER
  export AGENTRELAY_PROJECT_TEMPLATE="$AGENTRELAY_PROJECT_OWNER/relay-starter"
  export AGENTRELAY_PROJECT_TOKEN_FILE=/etc/agentrelay/project.github
  sudo install -o root -g 10001 -m 0640 /dev/null "$AGENTRELAY_PROJECT_TOKEN_FILE"
  read -rsp 'Fine-grained token: ' project_token
  printf '\n'
  printf '%s' "$project_token" | sudo tee "$AGENTRELAY_PROJECT_TOKEN_FILE" >/dev/null
  unset project_token
  export AGENTRELAY_RELAY_KEY_FILE="${AGENTRELAY_RELAY_KEY_FILE:-/etc/agentrelay/relay.key}"
  export AGENTRELAY_OWNER_KEY_FILE="${AGENTRELAY_OWNER_KEY_FILE:-/etc/agentrelay/owner.key}"
  export AGENTRELAY_ENABLE_LIVE=owner-approved
  export AGENTRELAY_DIRECT_PROVIDERS=codex,claude
  docker compose -p "$relay_project" -f compose.yaml -f compose.direct.yaml \
    -f compose.direct.claude.yaml -f compose.projects.yaml up -d --build --wait relay
)
```

Install the pilot APK. A CI debug signing change can prevent an in-place
update. Uninstalling removes the phone's local chat history and saved keys.
The Pi database keeps project state and known Direct session IDs.

## Try two tasks

1. In **Projects → New project**, describe a simple browser calculator.
   Specify desktop and mobile browsers and require addition and subtraction.
   Use the starter template's `site/index.html` layout. Enter one task per
   line, for example “Implement addition in site/index.html” and “Add
   subtraction and a reset button.” Save the plan with two tasks and 30 minutes.
2. Check the owner, private repository name, template and backlog. Approve
   repository creation. Wait for **Open repository**. Enable Actions for this
   repository and confirm its branch and workflow protections.
3. In Codex Cloud, create a saved environment scoped to that repository.
   Paste the environment ID and select **Static website only** for the
   supplied starter. This authorizes the relay to commit one self-contained
   HTML file per task from the Codex reply. The file must fit under 16,000
   characters. For other targets, leave the box clear and verify the environment
   can push the work branch directly. Approve the backlog. The CLI exposes
   no supported preflight here for checking that mapping. Verify it yourself.
4. The Pi runs while Android is closed. Open **Projects** to review the reply,
   CI run and **Download build** link. Sign in to GitHub in the browser.
   Unzip the starter artifact and open `index.html`. Pause and cancellation
   prevent future dispatches. The time budget limits new work, including time
   spent paused. An already submitted Cloud task can still finish.
5. If a send or creation is uncertain, inspect the recorded thread and GitHub
   manually. The relay never resubmits that operation. If a branch never
   appears, check the Codex reply and environment push permissions. The
   existing Direct CLI timeout is 120 seconds. After a CLI timeout the relay checks GitHub for the marked commit. A service interruption while submitting leaves the project in `unknown`. A failed build or missing artifact blocks the next task.

To disable the pilot, stop new work in Projects, then rebuild the same Direct
project without `compose.projects.yaml`. Revoke the pilot token in GitHub.
