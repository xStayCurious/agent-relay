# Architecture audit and proposed changes

**Recommendation.** Keep one Projects scheduler and one SQLite writer. First measure how often a user can perform the requested action. Then compare native execution with relay editing. Adding more parallel workers before this check could produce more green builds of the wrong thing.

## Implementation at e266b93

This audit covers [PR #24](https://github.com/xStayCurious/agent-relay/pull/24) on 2026-12-19. The mock on main and the [Phase 2A design](../ARCHITECTURE.md) have different execution paths. In particular, the leases in [dispatch.py](../server/dispatch.py) are not evidence of a lease for every Projects side effect.

```mermaid
flowchart LR
  A[Android] -->|private HTTPS| R[FastAPI Direct]
  R --> P[Projects Autopilot]
  P <--> D[(SQLite)]
  P -->|role socket| C[Codex CLI to Cloud]
  P -->|role socket| L[Local Claude without tools]
  C -->|push mode only| B[Task branch]
  P -->|relay edits| B
  B --> G[GitHub PR and Actions]
  G -->|SHA and artifacts| P
  P -->|build record| A
```

| Boundary | Source finding | Consequence |
|---|---|---|
| Deployment | [runtime](../server/runtime.py), [Direct overlay](../compose.direct.yaml) and [Projects overlay](../compose.projects.yaml) select live mode, separate relay and owner keys, read-only mounts and GitHub secret. [Host roles](../deploy/systemd/agentrelay-role@.service) use distinct users and resource controls. | A missing socket, token scope or Cloud environment is a configuration problem. Resolve it before spending model turns. |
| Android | [CommandCenter](../android/app/src/main/java/org/agentrelay/CommandCenter.kt) refreshes project views and renders agents, quota and actions. [AppUpdates](../android/app/src/main/java/org/agentrelay/AppUpdates.kt) checks release identity, version and signer. | Display freshness and command acknowledgement independently. Review the foreground fix in #27 separately. Preserve update identity. |
| State | [Autopilot](../server/autopilot.py) stores project JSON and separate events, turns, settings and commands. In save, a project update and command deletion can share a transaction. run schedules per-project steps with serialized provider lanes. | Whole-project replacement depends on single-writer ordering. More concurrent writers could lose updates. External calls cannot share the SQLite transaction. |
| Work selection | step_running finishes active CI, fixes or merge and respects review before ready work. next_task prefers dependency-ready feedback. apply_feedback can amend or supersede and expire approvals. | Historical starvation has fixes. Safe-boundary delay remains possible. Show the exact blocker and allow immediate stop versus queued redirection. Never silently cancel a publish. |
| Execution | [Codex](../server/codex_cli.py) can target Cloud. [Claude](../server/claude_local.py) disables tools and rejects unexpected tools. work supports Codex push. gather_context exchanges bounded JSON for both providers. | Relay edit turns a file lookup or correction into another round trip. Local Claude cannot build through this interface. Raising model effort cannot supply a missing checkout. |
| Evidence | expects_code uses kind or a title heuristic. gather_context and publish guard against docs-only delivery. passed records ci_only, merged marks done, apply_acceptance separately stamps an artifact-bearing build by run, attempt and SHA. | File type alone misses an unwired implementation. An accepted build and a finished backlog answer different questions. |
| Recovery | reconcile recognizes operations by text and saved reply. recover respects Retry-After or increasing delays within a recovery window. manager_due varies with preset. | Reuse saved results. Replace string-based recovery classification incrementally. Avoid manager reviews when dependencies and evidence already determine the next action. |

## Target, proposed

```mermaid
flowchart TD
  O[Owner objective and evidence policy] --> Q[Projects scheduler and SQLite journal]
  Q -->|one scoped attempt| W{Execution adapter}
  W --> E[Relay edit]
  W --> N[Isolated checkout or hosted job]
  E --> V[Trusted diff and provenance verifier]
  N --> V
  V --> G[Scoped GitHub publisher and CI]
  G --> F[Artifact and behavior checks]
  F -->|receipt or explicit blocker| Q
  Q --> U[Android timeline and approval inbox]
  U --> O
```

Keep these as modules in the same service except for privileged execution and upgrades. Split policy, scheduling, context, evidence and recovery out of Autopilot one tested seam at a time. Preserve [API v1](agents-api.md). A provider proposes edits or produces an isolated branch. Only trusted code accepts evidence, publishes to an approved target and enforces review. Keep Direct chat independently usable.

### From objective to acceptance

1. Version the full owner request and its tests. Tag work as implementation, documentation or investigation. Group small steps into a single visible interaction. Schedule by dependencies and disjoint write sets. One owner per attempt, children inherit narrower scopes and budgets. Serial integration rechecks the base after every merge.
2. Queue feedback with a client request ID, target revision and intent (guide, expedite, redirect, investigate or replan). Preview affected tasks and approvals. At a checkpoint apply amend, defer, split, replace or reopen atomically. Reject stale decisions. Deduplicate repeated submissions, preserve prior evidence and show the next eligible task.
3. Record assigned, running, diff, commit, CI, artifact, behavior, owner decision and completion independently. Require criterion-specific evidence against repository ID, revision, task, head, workflow, run attempt and artifact digest. Invalidate on change. Keep legacy done records visible with unknown acceptance. Never infer a past pass.
4. Rapid prototypes may stop at clearly labeled build-only evidence. Balanced work needs the requested interaction. Production also needs explicit review, negative and rollback tests. For Android use the [pilot](performance-benchmarks.md). For web use an isolated preview with responsive screenshots, interactions and console checks. For infrastructure validate configuration, connectivity, health and tested rollback in staging.
5. Derive Android's board, agent tree and timeline from the same attempt IDs. Show last refresh, elapsed state, provider, usage coverage, branch, PR, build and evidence gaps. A queued request remains pending until server confirmation. Show cause, attempted recovery, next retry and the effect of each owner action. Never animate a stale worker as active.

### Failure handling

| Signal | Safe transition and test |
|---|---|
| Restart, lost response, duplicate dispatch | Commit operation ID, intent hash, revision and fencing generation before I/O. Reconcile by external ID and exact branch, PR or merge state. Reject stale writers. Inject failure before and after each operation and assert one effect. Lease expiry alone cannot authorize replay. |
| Changed base or workflow | Refresh untouched reads automatically. Recompute diff and CI on a new approved base only within explicit policy. Require new approval for changed workflow, scope, repository identity or decision digest. Quarantine foreign heads. |
| Timeout, CI delay or rate limit | Poll existing run with bounded jitter and deadline. Open a provider circuit after repeated transient errors, then allow one probe. Preserve work on cancellation until confirmed stopped. Unknown writes require reconciliation before failover. |
| Repeated error | Compare normalized cause, head and attempted fix. Retrieve missing evidence once, then change approach or pause. See [routing](model-routing.md). |
| Failed upgrade | Use [host recovery](../deploy/upgrade-existing.sh) and inventory checks. Keep a protected snapshot. Roll back only to a schema-compatible reader. Reconcile outstanding writes before selective resume. |

Rotate ready projects within each provider, reserve the next available slot for aged work and cap simultaneous builds separately. Start with one writer per project. Allow parallel independent changes only after overlap, starvation, cancellation and restart tests pass. See [ADRs](../DECISIONS.md), [security](security-architecture.md) and [implementation sequence](roadmap.md).
