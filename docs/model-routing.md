# Model and quota policy

## Implemented on PR #24

Use the [API contract](agents-api.md) for fields and [Autopilot](../server/autopilot.py) for behavior. effective combines project and global settings with presets. agent_for resolves the seat, escalation and overrides. turn validates compatibility and opens a new thread on provider or model change. Teams are configurable. Historic PR assignments do not define permanent roles.

| Projects path | Selection and evidence | Metering |
|---|---|---|
| [Codex Cloud](../server/codex_cli.py) | Model flag on a new thread. Resume retains the thread choice. No effort flag in this path. A reroute is evidence of a different model. Success alone cannot confirm the requested one. | Thread counters need deltas. Quota is queried and cached for five minutes. |
| [Claude local](../server/claude_local.py) | CLI receives model and supported effort. Store reported model separately. Passing a flag proves transmission only. Projects starts a fresh session on model change even if the provider can resume. | Per-turn usage and observed rate-limit events. Absence of events leaves the window unknown. |

budget_reason checks reported input plus output, turns, agent hours, provider caps and the highest known quota percentage. The default budget fields are unset. problem retries definite interruptions or provider errors before marking unavailable on the third failure. unavailable checks configured fallback, provider health and a two-transfer limit. It can pause, request approval or transfer. A rejected model blocks. A healthy alternative can still lack the delivery capability, particularly Claude on a push project.

## Proposed policy for ADR 0002

1. Resolve explicit owner settings first. Filter by account authorization, data locality, environment, execution method, tools, context size, role and supported effort. Query official catalogs where available. Cache with version and age. Require confirmation for unverified entries. Keep requested, resolved, sent and provider-reported values separate for both model and effort.
2. Reserve from the tightest remaining global, project, provider, role and task cap atomically. Include pending work, CI and wall time. Release reservations on reconciliation. Do not treat stale usage as spare capacity. If hard ceilings cannot be verified, stop at a conservative turn limit and ask before extending.
3. For eligible candidates choose the cheapest proven tier by accepted results per hour and interventions on comparable fixtures. Use economical models for routine edits, tests, docs and bounded diagnosis. Reserve frontier review for isolation, migrations, cross-system invariants or a demonstrated design conflict. Return to the cheaper tier after the hard decision. Prefer deterministic scheduling over another manager turn.
4. On missing context retrieve named sources. On compiler failure supply the first cause and relevant files. On malformed output allow one schema repair. On a repeated identical failure replan once, then stop. Escalate only with a recorded changed hypothesis. Credentials require owner recovery. Never move data between providers to evade authorization.
5. On confirmed quota exhaustion show reset time and source. Wait or transfer only under policy to an unused eligible seat. Reconcile the old attempt first. Send objective, verified state, failed approaches and evidence references in a new session. Never transfer provider credentials or hidden history. Test exhausted fallback, stale windows, counter resets, mismatched models and unknown outcomes with [provider tests](../server/test_provider_models.py).
