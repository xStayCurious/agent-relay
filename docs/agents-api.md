# Multi-provider agents: backend contract (v1)

Status: **draft for frontend work**, owned by Claude (backend). Codex (Android) builds against it.
Every route is under the relay's owner key, like the rest of `/projects`. All additions are
additive: existing fields keep their meaning, so the current APK keeps working.

Conventions:
- `null` means **not known or not reported**. `0` means a real reported zero. The frontend must not show `null` as zero.
- Times are Unix seconds (float). Durations are seconds.
- `provider` is `"codex"` or `"claude"`.
- `role` is one of `manager`, `worker` (shown as Developer), `troubleshooter`, `reviewer` or `specialist`.

## Providers: `GET /projects/providers`

```json
{"providers": [
  {"id": "codex", "label": "Codex", "enabled": true, "execution": "cloud",
   "roles": ["manager", "worker", "troubleshooter", "reviewer", "specialist"],
   "delivery": ["relay", "push"],
   "capabilities": {"model": true, "effort": false, "confirmed_model": "reroute_only",
                    "usage": "thread_totals", "quota": "query", "resume_model_change": false},
   "notes": ["Reasoning effort is rejected by codex exec --cloud 0.177.4."],
   "quota": {"available": true, "checked_at": 1765700000.0, "windows": [
     {"limit": "codex", "window": "primary", "used_percent": 42, "window_minutes": 300, "resets_at": 1765710000}]},
   "health": {"state": "ok", "since": null, "reason": null}},
  {"id": "claude", "label": "Claude", "enabled": true, "execution": "local_cli",
   "roles": ["manager", "worker", "troubleshooter", "reviewer", "specialist"], "delivery": ["relay"],
   "capabilities": {"model": true, "effort": true, "confirmed_model": "reported",
                    "usage": "per_turn", "quota": "observed", "resume_model_change": true},
   "notes": ["Runs claude -p on the Pi with no tools. Quota is what the last turn reported."],
   "quota": {"available": false, "reason": "No Claude turn has reported rate limits yet."},
   "health": {"state": "exhausted", "since": 1765700000.0, "reason": "five_hour limit reached", "resets_at": 1765710000}}
]}
```

- `execution`: `cloud` means a provider-hosted Cloud thread. `local_cli` means the official CLI runs on the Pi under its role account. Label these differently in the UI.
- `quota.windows[]` has no duplicates. `used_percent` is 0–100 or `null`. For Claude, `status` is `allowed`, `allowed_warning` or `rejected`, and `observed_at` shows when it was seen.
- `health.state` is `ok`, `exhausted`, `signed_out`, `unavailable` or `unknown`.

## Model catalogs: `GET /projects/providers/{provider}/models`

```json
{"models": [{"id": "sonnet", "title": "Sonnet (latest)", "kind": "alias", "efforts": ["low","medium","high","xhigh","max"],
             "default_effort": null, "is_default": false}],
 "source": "documented_aliases"}
```

- For Codex, `source` is `"provider"` (the `model/list` catalog).
- For Claude, `source` is `"documented_aliases"`: the CLI has no listing command. A full model ID is also accepted as manual entry.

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
                         "instructions": "Prefer small diffs.", "fallback": {"provider": "codex", "model": null},
                         "max_turns": 40, "max_tokens": null}},
   "failover": "ask"}
 ]}
```

`AgentSpec` fields, all optional:
- `provider`, `model`, `effort`;
- `instructions` (at most 2000 characters);
- `fallback` `{provider, model}`;
- `max_turns`, `max_tokens`;
- `enabled` (`false` disables the specialist slot).

Builtin teams:
- `codex`
- `codex-claude-review`
- `claude-codex-review` (Claude develops, Codex reviews)
- `codex-manager-claude-dev`
- `claude-manager-codex-dev`
- `claude`

`status` is `experimental` for any team where Claude manages or writes code, until the first live pilot passes.

`failover` is one of:
- `off`: pause;
- `ask` (the default): an owner approval of kind `failover`;
- `automatic`: reassign to the fallback, with transferred context, at most twice per task.

## Project policy

`POST /projects` and `POST /projects/{id}/policy` accept these keys in `config`, in addition to the existing ones:
- `team`: a team ID;
- `agents`: `{role: AgentSpec}`, which overrides the team;
- `failover`.

The existing `models` and `efforts` stay valid and map onto `agents[role].model` and `agents[role].effort`.

`effective` (in detail and activity) gains `agents`:

```json
{"agents": {"worker": {"provider": "claude", "provider_source": "team", "model": "sonnet", "source": "project",
                       "effort": "medium", "effort_applied": true, "instructions": "…",
                       "fallback": {"provider": "codex", "model": null}}},
 "team": "my-team", "failover": "ask"}
```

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
- `active` is a list, ready for concurrency. Today at most one entry per provider lane.

## Activity and events

Each `GET /projects/{id}` event, and each `GET /projects/{id}/activity` turn, gains these fields:
- `provider`
- `agent`: the agent ID

New event kinds: `agent` (created), `delegate`, `failover`, `provider` (health change), `rename`. Existing kinds are unchanged.

## Project fields

- `name`: a short editable label. `POST /projects/{id}/rename` with `{"name": "…"}` (1–60 characters) returns 202. The repository name is unchanged.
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
