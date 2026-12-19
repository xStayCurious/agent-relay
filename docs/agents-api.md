# Multi-provider agents: backend contract (v1)

Status: **v1, implemented at the backend** on `feat/20-canonical-projects` (see `server/test_multi_provider.py`).
Owned by Claude (backend). Codex (Android) builds against it.
Every route is under the relay's owner key, like the rest of `/projects`. All additions are
additive: existing fields keep their meaning, so the current APK keeps working.

Conventions:
- `null` means **not known or not reported**. `0` means a real reported zero. The frontend must not show `null` as zero.
- Times are Unix seconds (float). Durations are seconds.
- `provider` is `"codex"` or `"claude"`.
- `role` is one of `manager`, `worker` (shown as Developer), `troubleshooter` or `reviewer`. A `specialist` seat is reserved and not scheduled yet.

## Providers: `GET /projects/providers`

```json
{"providers": [
  {"id": "codex", "label": "Codex", "enabled": true, "execution": "cloud",
   "roles": ["manager", "worker", "troubleshooter", "reviewer"],
   "delivery": ["relay", "push"],
   "capabilities": {"model": true, "effort": false, "confirmed_model": "reroute_only",
                    "usage": "thread_totals", "quota": "query", "resume_model_change": false},
   "notes": ["Reasoning effort is rejected by codex exec --cloud 0.177.4."],
   "quota": {"available": true, "checked_at": 1765700000.0, "windows": [
     {"limit": "codex", "window": "primary", "used_percent": 42, "window_minutes": 300, "resets_at": 1765710000}]},
   "health": {"state": "ok", "since": null, "reason": null}},
  {"id": "claude", "label": "Claude", "enabled": true, "execution": "local_cli",
   "roles": ["manager", "worker", "troubleshooter", "reviewer"], "delivery": ["relay"],
   "capabilities": {"model": true, "effort": true, "confirmed_model": "reported",
                    "usage": "per_turn", "quota": "observed", "resume_model_change": true},
   "notes": ["Runs claude -p on the Pi with no tools. Quota is what the last turn reported."],
   "quota": {"available": false, "reason": "No Claude turn has reported rate limits yet."},
   "health": {"state": "exhausted", "since": 1765700000.0, "reason": "five_hour limit reached", "resets_at": 1765710000}}
]}
```

- `execution`: `cloud` means a provider-hosted Cloud thread. `local_cli` means the official CLI runs on the Pi under its role account. Label these differently in the UI.
- `quota.windows[]` has no duplicates. `used_percent` is 0–100 or `null`. For Claude, `status` is `allowed`, `allowed_warning` or `rejected`, and `observed_at` shows when it was seen.
- `health.state` is `ok`, `exhausted`, `signed_out`, `unavailable` or `unknown`. Health is the relay's in-memory view since its last start; it changes only on a real provider answer or refusal, and `unknown` means a pause window has passed and the next turn re-checks.
- `GET /projects/usage` also gains `providers: {codex: quota, claude: quota}` in the same shape.

## Model catalogs: `GET /projects/providers/{provider}/models[?refresh=true]`

Each provider has its own catalog; one provider's models are never listed under the other.

```json
{"provider": "claude", "source": "discovered", "fetched_at": 1765800000.0, "stale": false, "error": null,
 "account": {"subscription": "max", "api_provider": "firstParty"},
 "effort_supported": true, "manual_entry": true, "next_cursor": null,
 "default_note": "Model left unset: the provider's own default is used and named after the first turn.",
 "models": [{"id": "opus", "title": "Opus", "description": "For complex work and everyday tasks",
             "resolved": "claude-opus-5-5", "family": "Opus", "efforts": ["low","medium","high","xhigh","max"],
             "default_effort": null, "is_default": false, "provider": "claude", "source": "discovered",
             "tier": "capable", "verified": {"at": 1765800100.0, "confirmed": "claude-opus-5-5"}}]}
```

- Codex: discovered by the Codex role's `model/list`. Claude: discovered by the Claude role through the CLI's
  `initialize` control request (the list the Agent SDK's `supportedModels()` returns, with per-model effort levels);
  no model request is made.
- Row `source`: `discovered`, `documented_alias` (Claude's documented aliases, served only when Claude discovery has never
  succeeded; efforts empty, meaning unknown), or `verified` (a model that completed a turn but is not in the current list).
  A model ID the owner types in is "manual" in the app until a turn verifies it.
- `stale: true` with `error`: the role did not answer, and the last discovered list is served. Lists are cached for ten minutes.
- `tier` is the owner's own tag; the relay never ranks models or estimates cost.
  `POST /projects/providers/{provider}/tags {"model": "id", "tier": "economical"|"standard"|"capable"|null}` sets it and
  returns the catalog.
- `verified.confirmed` is the model the provider reported running (Claude: `system/init`; Codex: only on reroute).

## Validation

- `GET /projects/settings`, each team in `GET /projects/teams` (`issues: {team_id: [...]}`) and `effective` (detail)
  carry `issues: [{role, field: "model"|"fallback"|"effort"|"escalation", provider, model, message}]`.
- `POST /projects/settings`, `PUT /projects/teams`, `POST /projects/{id}/policy` and `POST /projects` answer `422` with the
  message of a new issue: a model that belongs to the other provider (known from its catalog, or a `gpt-`/`o3-`/`codex-`
  name on Claude, a `claude-` name on Codex), or a Claude effort the model does not list. Unknown manual IDs are accepted.
- An issue already stored (configured before validation) does not block other saves; dispatch refuses it, pausing the
  project as `blocked` with the message, until the owner corrects the role.
- A model the provider rejects at run time blocks the project with "No other model was substituted"; it does not count
  against provider health. An escalation model incompatible with a role's provider is skipped for that role, with a warning.
- Seats gain `effort_status`: `default` (none requested), `applied` (Claude) or `unsupported` (Codex Cloud records it only).

## Teams

`GET /projects/teams` and `PUT /projects/teams` (the PUT body is `{"teams": [...custom only], "default": "id"}`).

```json
{"default": "codex",
 "teams": [
  {"id": "codex", "name": "Codex only", "builtin": true, "status": "supported",
   "agents": {"manager": {"provider": "codex"}, "worker": {"provider": "codex"},
              "troubleshooter": {"provider": "codex"}, "reviewer": {"provider": "codex"}}},
  {"id": "codex-claude-review", "name": "Codex builds, Claude reviews", "builtin": true, "status": "supported", "agents": {}},
  {"id": "claude", "name": "Claude only", "builtin": true, "status": "experimental", "agents": {}},
  {"id": "my-team", "name": "My team", "builtin": false, "status": "experimental",
   "agents": {"worker": {"provider": "claude", "model": "sonnet", "effort": "medium",
                         "instructions": "Prefer small diffs.", "fallback": {"provider": "codex", "model": null}}},
   "failover": "ask"}
 ]}
```

`AgentSpec` fields, all optional:
- `provider`, `model`, `effort`;
- `instructions` (at most 2000 characters);
- `fallback` `{provider, model}`.

Per-provider budgets are under the existing `budgets`: `"budgets": {"providers": {"claude": {"max_tokens": 2000000, "max_turns": 50}}}`.
Reaching one makes that provider unavailable for the project, so the failover policy applies.
`escalation` gains an optional `provider`, for example a Claude troubleshooter after two Codex failures.

Builtin teams:
- `codex`
- `codex-claude-review`
- `claude-codex-review` (Claude develops, Codex reviews)
- `codex-manager-claude-dev`
- `claude-manager-codex-dev`
- `claude`

`status` is `experimental` for every team that seats Claude, until the first live pilot passes. Custom teams are
`experimental` when they seat Claude, otherwise `supported`. `PUT /projects/teams` replaces the custom list; IDs must not
reuse a builtin ID. `GET /projects/settings` also returns `teams`. A global default team can be set with
`POST /projects/settings {"team": "id"}`, or via `default` in `PUT /projects/teams`.

`failover` is one of:
- `off`: pause;
- `ask` (the default): an owner approval of kind `failover`;
- `automatic`: reassign to the fallback, with transferred context, at most twice per task (or per project for manager turns).

An approved or automatic failover is stored in `effective.overrides[role]` `{provider, model, from, why, at}` and lasts
until the owner changes `team` or `agents`.

## Project policy

`POST /projects` and `POST /projects/{id}/policy` accept these keys in `config`, in addition to the existing ones:
- `team`: a team ID;
- `agents`: `{role: AgentSpec}`, which overrides the team. Globally (`POST /projects/settings`), `agents` overrides the
  default team; a team a project picks outranks the global seats;
- `failover`.

The existing `models` and `efforts` stay valid as Codex seats. The app now writes `agents` with an explicit provider and
sends `models: null, efforts: null`, which also clears the project's legacy single `model`.

`effective` (in detail and activity) gains `agents`:

```json
{"agents": {"worker": {"provider": "claude", "provider_source": "team", "model": "sonnet", "source": "project",
                       "effort": "medium", "effort_applied": true, "instructions": "…",
                       "fallback": {"provider": "codex", "model": null}}},
 "team": "my-team", "failover": "ask"}
```

## Existing repositories

A project created with `repository` starts in `checking_repo`, before any manager turn:
- Read-only checks: the token (`GET /user`), identity, visibility, archive state and the account's role (`GET /repos/{r}`),
  the default branch head, the file tree (build detection: android, node, python, generic), and every active workflow
  in `.github/workflows` with its triggers.
- The CI gate is the first workflow that runs on push to `agent/**` branches or on pull requests into the default
  branch; its artifacts are optional. Without one, an `add_workflow` approval proposes
  `.github/workflows/agentrelay.yml` (status `adding_ci` once approved). A protected branch gets a pull request instead.
- `project.repo_check`: `{ok, problems: [{code, operation, message, fix, blocking}], warnings, login, full_name, private,
  default_branch, permissions, build, markers, files, top, workflows: [{path, state, events, push, pull_request,
  paths_filtered, eligible, reason}], workflow, suggested_workflow: {path, build, summary, content}}`.
  Problem codes: `token_invalid`, `token_forbidden`, `repo_inaccessible`, `repo_moved`, `archived`, `no_write_role`,
  `branch_missing`, `tree_too_large`, `actions_unreadable`, `github_unreachable`.
- `project.base_branch` (work, PRs and merges target it) and `project.ci` `{path, source, artifact}`.
- `POST /projects/{id}/control {"action": "recheck"}` repeats the check from paused, blocked, stopped, done, awaiting
  approval or needs-environment; it keeps tasks, sessions and usage. Resume does the same for projects with no CI record.
- `GET /projects/github/repository?name=owner/repo` runs the same check before a project exists.
- Every GitHub failure reads `GitHub {status} on {METHOD} {path}: {message}`, plus the permission GitHub reports the
  token lacks.

## Agent preview: `POST /projects/preview/agents`

The body is a policy (`team`, `agents`, …). The answer is `{agents, team, issues, escalation}`. Each seat carries
`expected_model`: what the requested model, or the provider default when none is set, resolves to in the provider's own
list for this relay's account. It also carries `last_confirmed`, the model a completed turn reported. `effective` seats
carry both as well.

## Agent instances: `GET /projects/{id}/agents`

These are real, recorded agent sessions only. Provider-internal subagents are never listed.

```json
{"agents": [
  {"id": "ag_1f3c…", "role": "worker", "provider": "claude", "execution": "local_cli",
   "state": "running", "session": "9a1b…", "parent": "ag_0aa2…", "children": [],
   "task": "t3", "tasks": ["t1", "t3"],
   "requested_model": "sonnet", "model_source": "team", "confirmed_model": "claude-sonnet-…", "confirmed_by": "reported",
   "requested_effort": "medium", "effort_applied": true,
   "created": 1765700000.0, "last": 1765700300.0, "turns": 3, "seconds": 410.2,
   "usage": {"input_tokens": 1200, "cached_input_tokens": 9000, "output_tokens": 800, "reasoning_output_tokens": null},
   "usage_kind": "per_turn", "reason": "assigned", "replaced_by": null}
 ],
 "assignments": [{"task": "t3", "agent": "ag_1f3c…", "at": 1765700000.0, "reason": "assigned"}],
 "edges": [{"from": "ag_0aa2…", "to": "ag_1f3c…", "kind": "delegated", "task": "t3", "at": 1765700000.0}],
 "active": ["ag_1f3c…"]}
```

- `state`:
  - `running`: a turn is in flight now.
  - `idle`: the current agent for its role, with no turn in flight.
  - `waiting`: blocked on the owner or on CI for its task.
  - `historical`: superseded, or its task is finished.
  - `failed`: its last turn was rejected or uncertain.
- `confirmed_by`:
  - `reported`: the provider named the model that answered.
  - `reroute`: Codex reported a reroute.
  - `none`: no confirmation; show the requested model or the provider default.
- `reason`: `assigned`, `escalation`, `failover`, `model_change` (a new session with transferred context) or `legacy` (from before this contract, limited data).
- `edges.kind`: `delegated` (manager to agent for a task), `failover`, `escalation` or `replaced`.
- `active` is a list, ready for concurrency. Today the engine runs one turn at a time, so it has at most one entry.
- An agent with `id` starting `pending:` is a session that is starting and has no provider ID yet.
- `overrides` repeats the current failover assignments.

## Recovery, activity, time and model checks

**GitHub failures.** Errors read `GitHub {code} on {METHOD path}: …` or `GitHub unreachable on {op}: {kind} failure, …`.
Kinds: `dns`, `tls`, `timeout`, `connection`, `rate_limit` (429, or 403 with no remaining quota; waits for Retry-After or
X-RateLimit-Reset), `server` (500–504) and `http`. Only the first six are transient.
- Reads (GET) retry inline up to 4 times with exponential backoff and jitter, waiting at most 30 s per attempt.
  Immutable blobs are cached by repository and SHA.
- A transient failure at a step keeps the project `running` and sets `recovery`:
  `{since, attempts, kind, operation, error, last_at, next_at, reconciling}`. `retry_at` is the next attempt
  (30 s doubling to 15 min, with jitter). After 6 hours the project blocks with the details.
- Writes are recorded in `flight` before they start. After a lost answer the relay reconciles first: it reuses a
  commit whose message carries the task marker and an open pull request for the branch, so nothing is duplicated
  and no new agent turn runs.

**CI evidence and failure details** use only the Actions API, which fine-grained tokens can read with Actions: Read:
- pass or fail: the run for the exact head SHA, branch, workflow path and repository (`actions/runs?head_sha=`), and
  its artifacts;
- failure details: the run attempt's jobs and failed steps, plus an excerpt of each failed job's log. The log
  redirect is followed without the token.
- Check-run annotations (Checks API) are optional, because fine-grained tokens cannot be granted Checks. They are
  tried only when the logs explain nothing, and a 401, 403 or 404 there is remembered per repository.
- Diagnostics never raise and never decide the result. Missing parts are listed as "Some CI details were
  unavailable: …". A failed run is counted once per run ID and attempt (`task.ci_counted`).
- At start, projects blocked by the earlier Checks requirement resume automatically.

Endpoint audit for fine-grained tokens:
- Every endpoint the relay calls maps to a fine-grained permission:
  - Administration (repository creation);
  - Contents (refs, trees, blobs, commits, compare, contents, merge);
  - Pull requests;
  - Issues;
  - Actions (workflows, runs, jobs, logs, artifacts);
  - Workflows (writing workflow files);
  - Metadata.
- Checks is the only one with no fine-grained permission, and it is optional.
- Commit statuses and branch-protection reads are not used: protection is detected when a direct workflow commit is
  refused.

**`activity`** (summary and detail): `{kind, label, detail, next_at}`. Kinds:
- `owner`: the only kind that means "Waiting on you"; `detail` says what is needed;
- `blocked`, `paused`, `stopped`, `done`;
- `recovering` (reconnecting to GitHub, with `next_at`), `retrying`, `queued` (provider capacity);
- `agent` (a provider turn is running), `ci` (waiting for CI or merging), `working` (relay orchestration).

**`timing`** (summary and detail), in seconds:
- `lifetime`;
- `development` = `agent_wall` + `ci` + `orchestration`, which the Max development hours (`max_hours`) budget counts;
- `agent_execution`: provider turn time from usage, which the optional `max_agent_minutes` budget counts;
- not counted: `owner`, `paused`, `recovery`, `provider_queue`, `idle`;
- `untracked`: time before tracking began on an older project; also not counted;
- `tracked_since`, `state`, `budgets {development_hours, agent_minutes}`.

Limits are checked between steps, never mid-turn, and the pause reason gives the breakdown. `POST /projects` accepts
`max_agent_minutes` (> 0). Control accepts `max_agent_minutes`, where `0` clears it; fields left out are unchanged.

**Models.**
- Any change of model for a role starts a new session with transferred context, for both providers.
- Claude turn records add `configured_model`, `confirmed_model`, `fallbacks` and
  `model_check` (`match`, `mismatch`, `fallback`, `accepted` or `unverified`).
- On a mismatch or fallback in a new session, `model_holds[role]` stops further turns for that role until the owner
  changes the model or taps Resume. Resume records the pair in `model_accepted`.
- In `GET /projects/{id}/agents`, current agents add `next_provider`, `next_model` and `next_expected_model`; `model`
  and `confirmed` describe the last turn.
- Graph state `waiting` is split into `waiting_ci` and `waiting_owner`.

## Activity and events

Each `GET /projects/{id}` event, and each `GET /projects/{id}/activity` turn, gains these fields:
- `provider`
- `agent`: the agent ID

New event kinds: `agent` (created), `delegate`, `failover`, `provider` (health change), `rename`. Existing kinds are unchanged.

## Project fields

- `name`: a short editable label, also accepted on `POST /projects`. `POST /projects/{id}/rename` with `{"name": "…"}` (1–60 characters) returns 202, and `title` follows it. The repository name is unchanged.
- New approval kind `failover`, with `value` `{role, provider, model, from, why}`. Approve or reject it like any other approval.
- Task `title` no longer repeats the task ID. Show `id` separately.
- `usage` gains:
  - `coverage`: `none`, `partial` or `full`, comparing turns with reported tokens against all turns;
  - `unmeasured_before`: a time or `null`. Turns before that time were not measured; show "not recorded", not zero.
  - `by_provider`: `{codex: {...}, claude: {...}}`, with the same keys as `usage`.

## Ownership

- **Codex:** `android/**`.
- **Claude:** `server/**`, `deploy/**`, `compose*.yaml` and `docs/agents-api.md`.
- **Shared:** `HANDOFF.md` is edited by Claude; Codex posts its handoff in the coordination issue.
- **Contract changes:** proposed in the issue first; the backend stays additive.

## Projects build acceptance

`POST /projects/{id}/acceptance` continues to accept `run`, `attempt` and `sha` from an authenticated owner. It returns 409 if the build lacks artifacts or no longer matches the task's current recorded result. A 202 queues the command. The relay checks the binding again before applying it.

New builds add a `scope` snapshot and artifact IDs. Accepted builds retain `owner_accepted_at` for existing clients and add `functional_evidence` with source `owner_attestation`, timestamp, scope, task, SHA, run, attempt and artifact IDs. The build's `verification: "ci_only"` continues to describe CI evidence. Older builds keep their existing records and do not receive reconstructed scope snapshots.
