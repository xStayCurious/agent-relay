# Resume here

## Stabilization checkpoint · feat/20-canonical-projects · PR #24

Based on 1961656. See git log -1 for the current tip. server/autopilot.py now archives old attempt bindings
on reopen, requests approval on changed unpublished bases or CI definitions, checks published PRs before
correction, binds merge approval to build evidence, and consumes commands with state persistence. A stored
publication can be reconciled without another provider turn. Independent ready tasks can pass a failure.
Android CommandCenter and Diagnostics expose source lists, a restricted copy report and owner device checks.
Focused server tests cover branch movement, correction and acceptance. Android CI and physical testing pending.

Pegs and Jokers main 31e03ba still shows BuildInfoScreen. #15 added a controller. #16 uses build-type
manifest overrides to launch a different activity because the worker lacked MainActivity. Inspect failing CI
and adapt #3's entry point via the existing project only. No game writes, live provider calls or Pi changes.
Next check CI, complete updates and run the phone acceptance steps below when available.


## Repository file eligibility hotfix · PR #24 (December 18, 2026)

0.9.3 blocked Pegs and Jokers with "Expected a small regular source file". `readable()` offered executable files
(`100755`, such as `gradlew`), but `GitHub.source()` accepted only `100644`, and one failed read aborted the step.
Searches also gathered blobs without handling per-file errors.

Fix (backend only; the 0.9.3 APK is unchanged). Tested in `server/test_source_files.py`:
- **One rule:** `unavailable(path, item)` is used by the index, the files shown first, reads, searches and edits.
  It allows regular and executable text blobs up to 128 KiB. It refuses symlinks, submodules, binary types and
  protected paths. Undecodable blobs raise `SourceUnavailable` with the path.
- **Reporting:** unavailable files are reported to the agent by path and reason, and the agent carries on. A search
  skips unreadable files and lists them.
- **Modes:** commits keep an edited file's executable mode, and new files are `100644`.
- **Recovery:** at start, projects blocked with that reason resume. The interrupted attempt is uncounted, its task
  returns to todo or fixing, and nothing else changes. Any step error with no GitHub write leaves the task runnable
  instead of stuck as "working".

## Repository context for agents · PR #24 (December 18, 2026)

Pegs and Jokers `ab980d0` (PR #13) and PR #14 merged status documents as completed tasks. The relay
showed workers a ranked handful of files and a path list clipped to 2,500 characters, which hid `MainActivity.kt`,
and workers could edit only shown files. The full design is in [docs/repository-context.md](docs/repository-context.md).

Fix (`server/autopilot.py`, tested in `server/test_repository_context.py` with a Pegs-shaped fake repository; no live
run yet):
- **Context rounds:** relay delivery sends a compact index of every authorized file. The worker can reply
  `need_context` (read, search, list) and is answered in the same thread from the pinned commit. Rounds are not
  attempts. `blocked` results show existing missing files, or replan once, then wait for the owner.
- **Documentation gate:** a `code` task cannot complete with documentation only. A docs-only delivery is refused in
  the thread before any commit, and push delivery refuses a docs-only commit before opening a pull request.
- **Configuration:** context limits (`max_files`, `max_source_chars`, `max_rounds`, `round_chars`, `index_chars`)
  merge per field over the preset.
- **Recovery:** at start, each project is audited once, read-only, for completed code tasks whose merged PR changed
  documentation only (`docs_only`). The owner Reopens them, and the merged PR stays in `merged_prs`.
- **Not implemented:** an isolated Claude Code workspace. It needs a Pi role sandbox change, so owner authorization
  and a live check come first. Codex Cloud push delivery already exists for Codex-only teams.

## Feedback starvation hotfix · PR #24 (December 17, 2026)

Owner report from Pegs and Jokers: t17 kept failing even after owner feedback was queued. Cause: feedback was
inserted before the first *todo* task, Resume turned failed tasks back into todo ahead of it, and Resume kept the
attempt counter, so one more bad reply failed the task before the feedback ever ran.

Fix (`server/autopilot.py`, tested in `server/test_feedback_recovery.py`, fakes only, no live run):
- **Scheduling:** `next_task()` serves owner feedback before the ordinary backlog at safe boundaries (no task in
  flight). `upcoming()` is reported as `next` and drives the Android "Current objective".
- **Per-task recovery:** `POST /projects/{id}/control` takes `{"action": "retry"|"skip"|"replan", "task": "t17"}`
  for a failed or skipped task. Owner Skip releases dependents. Replan asks the manager to split the task into 2–4
  chained tasks that inherit its dependencies; the original becomes `superseded`, and its dependents wait for all
  replacements. Dependency lists are never rewritten.
- **Targeted feedback:** `POST /projects/{id}/feedback` takes `{"text", "task", "mode": "amend"|"supersede"}`.
  Amend adds guidance to the task and runs it next; an open PR is revised rather than replaced. Supersede creates a
  feedback task that replaces it.
- **Diagnosis:** each failed attempt is kept in `task.history` and `last_failure` (reply, ci, review, merge or
  replan) and given to the next attempt, which is told not to repeat it. An identical unusable reply fails the task
  at once instead of being retried. Resume and Retry reset the counters but keep the history.
- **Upgrade:** `diagnose_stored()` rebuilds the diagnosis of failed tasks from the timeline and names the exact
  failure in the blocked reason. Nothing runs until the owner chooses, and queued feedback tasks and completed work
  are kept.

## Self-development roadmap · Phase 1 permanent signing (December 16, 2026)

Owner direction: permanent signing, then an in-app update center, a deployment supervisor and AgentRelay Studio
(phases 2–4). The long-term roadmap is kept in [docs/roadmap.md](docs/roadmap.md).

Phase 1 is done on `feat/20-canonical-projects`:
- `android/release/{sign,verify,compare}.sh` and `.github/workflows/android-release.yml`. Unsigned build, then
  signing in the `android-release` environment, then publishing to GitHub Releases as `android-b<code>`.
- Version codes are the last tag plus one, starting at 100.
- Debug builds are now `org.agentrelay.dev` ("AgentRelay Dev").
- CI verification uses a throwaway key on every push: 100 → 101 compatible; a foreign key, a downgrade, a pin
  mismatch and a debug APK are refused.
- Real-key releases wait for the owner's setup in [docs/android-signing.md](docs/android-signing.md). No live
  install has been verified yet.

## Fine-grained token CI diagnostics · PR #24 (December 16, 2026)

CI failure details now come from the Actions jobs and logs APIs. The Checks API, which fine-grained tokens cannot be
granted, is optional and degrades quietly. Pass or fail still comes only from the exact-SHA workflow run. Projects
blocked by the old `check-runs` 403 resume at relay start, and the failed run is counted once. This is a backend-only
change with no new APK, tested in `server/test_resilience.py`.

## Pegs and Jokers resilience · PR #24 (December 15, 2026)

Fixes from physical testing, tested with fakes (`server/test_resilience.py`, full suite green); no live run:
- **GitHub outages:** classified, sanitized errors; bounded GET retries with jitter; Retry-After and rate-limit
  headers; blob cache by repository and SHA; automatic project recovery with `retry_at`; and reconciliation of
  interrupted writes, with no repeated agent turns.
- **Time:** per-state buckets; independent development-hours and agent-minutes budgets. Paused time, time waiting for
  the owner and recovery time are not counted. Older projects count only from the upgrade.
- **Models:** the sonnet → opus display had three possible causes: Claude resumed the old session after a model
  change; a stale confirmed model was shown next to the new request; or a provider fallback. Every model change now
  starts a new session. Claude mismatches and fallbacks hold the role until the owner decides. The graph shows the
  next model separately.
- **Status:** `activity` separates the owner, recovery, agent, CI and blocked states. Android shows
  "Waiting on you" only for `owner`.

## Multi-provider agents · issue #25 (December 15, 2026)

Roles by owner direction: Claude is lead backend engineer with final integration authority on
`feat/20-canonical-projects` (PR #24). Codex owns Android (`android/**`) on `feat/25-android-agents`,
which Claude merges. The contract is [docs/agents-api.md](docs/agents-api.md); propose changes in #25.

Done (backend, tested with fakes; no live provider run):
- `server/claude_local.py`: tool-free `claude -p` project lane in the Claude role (stream-json; refuses tools,
  MCP servers and API-key sources; reported model, per-turn usage, rate-limit events).
- `server/autopilot.py`:
  - per-role agent seats (provider, model, effort, instructions, fallback) from project, team and global settings;
  - builtin and custom teams;
  - provider health and failover (off, ask, automatic; at most 2 per task);
  - interrupted Claude turns are released, not frozen;
  - the agent graph route, rename, task-title cleanup, usage coverage and per-provider usage;
  - concurrent projects across providers, with one turn per provider lane.
- `server/test_multi_provider.py`:
  - Claude develops and Codex reviews;
  - quota failover with owner approval;
  - stream refusal rules;
  - concurrency;
  - a CLI argv test.

Integrated (December 15): Codex's PR #26 (`2843e8c`, Android only) is merged into the canonical branch.

Reconciled against the backend:
- dropped the unscheduled `specialist` seat and the per-role turn and token fields, which the backend rejects;
- the team list now round-trips from GET to PUT;
- added the failover approval label, and starting/legacy flags for agents;
- added per-provider turn budgets in Policy.

Existing-repository onboarding (owner report: `xStayCurious/pegs-and-jokers` failed with "GitHub 404: Not Found"):
- Cause: the task loop read `.github/workflows/build.yml` (only relay-created repositories have it), required the
  default branch to be `main`, and required the repository's visibility to match the new-project switch.
- Fix: `server/repo_check.py` runs a read-only check before planning; the repository's own CI is adopted, or an
  owner-approved `agentrelay.yml` is added (a PR on protected branches); the default branch is used throughout. Errors
  name the GitHub operation. Re-check repository or Resume recovers existing projects without recreating them.
  Tests: `server/test_repo_onboarding.py`.
- The Claude manager used `claude-opus-5-5` because no seat or team sets a model: `claude -p` without `--model` uses
  Claude Code's default for the signed-in account. Seats now show `expected_model`, and new projects preview it.
- Not verified live: the owner's token permissions and pegs-and-jokers' workflows are unknown here.

Provider-specific model configuration (owner report on the d1e40a4 APK: a Claude role still listed Codex models):
- Cause: global and project settings and the new-project screen used the Codex-only Direct catalog for every role.
- Backend: one catalog per provider. Claude's comes from the CLI's `initialize` control request (models, resolved IDs,
  per-model efforts; no model call), Codex's from `model/list`; stale and documented-alias fallbacks are labelled.
  Settings, teams, policies and new projects refuse cross-provider models and unlisted Claude efforts (422); dispatch
  blocks a stale stored mismatch instead of sending it; a provider-rejected model blocks without substitution.
  Global `agents` now outrank the default team (a project-picked team still outranks them). Tests:
  `server/test_provider_models.py`.
- Android: `ModelPicker.kt` (`SeatEditor`, `ProviderModelPicker`) in global defaults, project settings, reusable teams
  and new projects; escalation names its provider. Direct Claude profiles were already provider-correct (model set in Claude).
- Not verified on a device or against live providers.

The Claude role now runs with self-update and telemetry off. The Pi procedure is [deploy/multi-provider-upgrade.md](deploy/multi-provider-upgrade.md): Claude CLI 2.1.347 for ARM64 from npm, hash-pinned, plus a DNS and memory drop-in.

Next:
1. The owner runs the upgrade and the first mixed pilot. This is the gate before parallel tasks within a project.
2. The owner runs the first mixed pilot. Use the `codex-claude-review` team on a disposable repository: it is the smallest Claude seat. Then try `claude-codex-review`.
3. Run tasks in parallel inside one project. This needs per-task flight and active records, base-moved handling, and file ownership. Not started.
4. Claude Cloud via GitHub completion reports stays out of scope: there is no result channel, see FEASIBILITY.md.

## Canonical Projects integration · issues #20 and #21

Branch `feat/20-canonical-projects`, latest implementation `6db5df9` on consolidation
`5818cfe`. Use `git log -1 --oneline` for the tip including this handoff. Base is
#19 at 95c8713. #22 and #23 are superseded. Do not separately merge them or bring
back project_pilot.py. No merge without owner approval.

- Kept Claude's #23 adaptive interviews, plan, backlog, issue/PR creation, CI fixes,
  feedback and Android Projects so there is one API and one SQLite worker.
- Ported #22 safeguards into server/autopilot.py. Tasks depend on earlier task IDs.
  Check repo, workflow, parent, attempt marker, branch, PR, exact push run and
  artifact before SHA-bound squash. A lost turn or write freezes for inspection.
- server/role_ipc.py and server/codex_cli.py give Projects a separate bounded lane
  with same-session exclusion, 30 minute CLI, 32,768 characters and 128 KiB reply.
  Direct stays compatible. Projects.kt displays dependencies, acceptance, evidence,
  uncertainty and code delivery. Default relay edits use pinned source snippets and
  exact replacements, avoiding manual Cloud environments. Optional push consumes a
  structured commit report and requires an already authorized environment.
- server/test_autopilot.py exercises the default lifecycle, CI repair and limits.
  Local targeted Projects + Direct tests passed (15). No live autonomous run.

### Ownership (December 14, 2026)

Claude holds integration ownership by owner direction. Codex is out of quota.
Step 1 is done on `55cfa4d`:
- Uncertain projects can now be resolved by the owner (Retry, Skip task or Stop).
- Unusable relay-edit replies retry instead of freezing the project.
- Repository creation and merge retries are idempotent.
- Unknown manager dependencies are dropped instead of halting the loop.
- Negative provenance is tested.

Step 2 is done: deploy/projects-autopilot.md has been rewritten. Steps 3 and 4 follow.

Later on the same branch (Claude): `add72ba` adds per-role model policies, usage accounting, budgets, escalation
and context limits. `0ffdf48` adds the Android command-center redesign (tabs, agent tree, task board, timeline,
resources). The live pilot runs on the earlier deployment; nothing on the Pi was changed.

### Next actions in order

1. Finish approval/restart edge checks, validate long turns and negative provenance.
2. Replace the stale setup in deploy/projects-autopilot.md with the Pi upgrade,
   UID 10001 secret access, role update, scoped GitHub options and first pilot.
3. Open one PR against feat/android-discovery, confirm Android and server CI,
   link the one matching APK and notify #21. Preserve Direct and Tailscale.
4. Owner runs a private disposable project. Direct push capability is unverified,
   no documented headless environment creation. Existing projects need main
   and .github/workflows/build.yml with matching push artifacts. No migration
   from #22's experimental tables. Ambiguous operations require manual inspection.

Resume in the existing checkout after checking for local changes.

```bash
git status -sb
git fetch origin feat/20-canonical-projects
git switch feat/20-canonical-projects
git pull --ff-only origin feat/20-canonical-projects
git log -3 --oneline
gh issue view 21 --comments
.venv/bin/python -m pytest -q server/test_autopilot.py server/test_direct.py
gh run list --branch feat/20-canonical-projects --limit 3
```

Earlier handoffs below are historical.

## Owner-confirmed live Codex Direct

On December 14, 2026, the owner confirmed live Codex Cloud creation and
continuation from the Android app through the Pi relay. After closing and
reopening AgentRelay, the owner switched between two existing conversations.
Each returned its own historical context and retained its original UUID.
The next physical check is the Claude Cloud account and follow-up flow.

The Phase 1 relay merged at `6c7a27a`. The reviewed Phase 2A stack contains
the shared contract and approved-text validation in [#3](https://github.com/xStayCurious/agent-relay/pull/3),
the Claude adapter in [#6](https://github.com/xStayCurious/agent-relay/pull/6),
and the packaged simulation, relay role wiring, and Android updates in
[#5](https://github.com/xStayCurious/agent-relay/pull/5). The integration branch
contains Claude's exact commits for combined CI. Claude retains the
three paths in [issue #2](https://github.com/xStayCurious/agent-relay/issues/2).

The v1 compatibility test now passes with Claude's branch. The independent
#6 review found two separate fail-closed edge cases. See the [review and merge
sequence](deploy/phase-2a-review.md). Keep provider execution disabled.

## Owner deployment evidence

The owner verified merged Phase 1 on Raspberry Pi 5, Ubuntu 24.04 ARM64.
Docker Compose built and started the relay, Tailscale Serve supplied private
HTTPS, and the earlier Phase 2A Android APK authenticated and observed a
Phase 1 mock task reach queued, running and completed. Orchestration routes
require the Phase 2A server. Follow the [Pi simulation upgrade and rollback](deploy/raspberry-pi.md)
to preserve the existing volume and Serve listener. The owner has verified
Phase 2A simulation on the Pi. Live provider authorization is still pending.

## Owner-confirmed Phase 2A physical deployment

The owner deployed exact commit
`a9f6405594175b95ce2b5757f7e606d759511437` to Raspberry Pi 5 using the simulation
Compose overlay. The container built and became healthy. An Android phone
over private Tailscale HTTPS submitted an orchestration request, approved the
plan with the separate owner key, and displayed **Verified simulated evidence**.
This verifies the physical simulation deployment and phone-to-relay workflow.
Installed provider role isolation, real authentication, and live results still
require their dedicated checks.

Next is the [one-task Codex Cloud pilot](deploy/codex-first-pilot.md).
Use the provider-free Pi preparation script while leaving the working
simulation running. PR #6's two adapter findings remain open on its reviewed
head; the Codex-only pilot keeps that dispatcher disabled. Phase 3's isolated
proposal is independent of this pilot. See issue #7 for the versioned contract
handoff.
