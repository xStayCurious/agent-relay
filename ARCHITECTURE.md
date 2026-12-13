# Architecture

Android Compose → Tailscale Serve HTTPS → loopback FastAPI → SQLite volume. The worker reads outstanding work from SQLite. A sibling lock file under the same local volume enforces one relay process per database path. Short SQLite transactions atomically claim work and record attempts and events. Recovery uses capped backoff and degraded health during database outages. A writable database and the same single-worker model are required for the private pilot.

## Manager and privilege boundaries

SQLite is authoritative for approved tasks, attempts, events, policy decisions and project summaries. Rebuild a compact project state packet for every manager turn. A resumed conversation is optional. Store provider session references separately by account, project and attempt, and discard them on expiry or mismatch. Feed the local official Codex CLI a sanitized task packet and a read-only checkout. Validate its schema-constrained proposal as untrusted data and require independent dispatcher authorization.

| Identity | Access |
| --- | --- |
| Relay | Runtime SQLite and phone-facing bearer. No provider home or target write credentials. |
| Manager | Private Codex login for its supported local CLI flow, curated context and read-only project snapshot. No SQLite writer, dispatcher files, policy edits, provider credential files or Docker socket. |
| Deterministic dispatcher | Approved-task interface and scoped GitHub application identity. Service code and policy installed root-owned. Maintains the repository allowlist and validates task specifications. |
| Codex Cloud adapter | Separate UID and private CLI home for the owner-approved official sign-in. Fixed, version-pinned invocation and sanitized environment. No manager home, relay key or GitHub dispatcher credential. |
| Claude scheduled task | User-configured Anthropic-hosted session under a separately scoped GitHub identity. No relay-side Claude credential. |

Use filesystem or namespace confinement to hide CLI state from model-executed tools even under the manager's UID. A read-only CLI sandbox and OS user separation alone do not hide that user's login. Prove effective denial of credential reads and policy writes using the actual deployed UIDs and subprocess confinement. Give the manager only a proposal channel. Deny it relay-network access, including the local listener, in a colocated deployment. Use a permissions-controlled Unix socket with a trusted proxy or a dedicated network namespace for the relay path after verifying the chosen Tailscale integration.

Checkouts come from an explicit server-side registry keyed by numeric GitHub repo ID. Resolve registered paths under a protected root, reject missing targets and symlink escapes, and keep parent directories immutable to workers to prevent check/use races. Project syntax validation does not authorize access.

## Phase 2A execution

SQLite grants each claim a 300-second lease and assigns each attempt a stable
UUID. A worker uses an ownership token specific to each claim. Unfenced claims
can be reclaimed. The relay writes a submission fence before invoking an
external adapter. On expiry or restart a fenced attempt becomes unknown,
retaining any recorded external reference. A provider acknowledgement means
submitted. Read-only reconciliation or independently verified GitHub results can
resolve uncertainty. The worker never dispatches an unknown attempt again.
Docker probes unauthenticated `GET /live`, which returns an empty 204 or 503.

An owner can propose a plan with `POST /plans` using the request shape in
CONTRACTS.md. The official local Codex CLI returns structured output with shell, exec, hooks,
apps and subagent tools disabled. The server
independently validates project identity, assignments, file scopes, dependency
order and schema. The bearer-authenticated owner approves the returned digest
at `POST /plans/{id}/approve/{digest}`. Approval is atomic and replay-safe.
A changed registry revision blocks queued dispatch. Dependents wait for
verified prerequisite PRs and receive their pinned head SHAs. Work uses a pinned project base
and integration remains an owner action. Testing requirements and acceptance
criteria are textual instructions for workers and reviewers.

The relay exposes execution state at `GET /executions/{task}/{attempt_uuid}`.
`POST .../reconcile` uses only a read-only provider operation.
`POST .../verify/{pr_number}` verifies repository IDs, pinned ancestry, author,
branch and exact head, scope including renames, and required check names and
GitHub App IDs before persisting a result. Review and merge remain with the owner
and must use the recorded SHA. `POST .../follow-ups/{operation_uuid}` with a
JSON prompt sends an owner instruction to an existing submitted Codex thread.
The operation UUID is durable and replay-safe. Uncertain outcomes require
owner inspection and block later follow-ups on that thread. Inspect the same
thread in the official Cloud UI or verify its result through GitHub. CLI resume
submits a new turn, so the relay never uses it as a status lookup.

The default app factory, container and Android flow remain mock-only. Dependency
injection into `create_app` is the Phase 2A integration boundary for registered
projects, an isolated manager, provider adapters and a read-only GitHub identity.
An owner-operated Pi deployment must first prove the OS confinement and provider
gates in FEASIBILITY.md. Neither the Android client nor a runtime request can
enable a provider or set registry policy.

## Claude GitHub-trigger adapter

The adapter contract and ownership are recorded in CONTRACTS.md and issue #2.
Use one App-authored pointer-only PR per attempt in a private dispatch repo.
Configure `pull_request.opened` alone with narrowly scoped author and ref
filters. Protect the spec ref and dispatch branches. Reconcile read-only by
deterministic attempt identity. A duplicate event may create multiple provider
sessions and an event may be dropped. Hosted execution must independently
enforce the trusted attempt claim before target writes. Result acceptance uses
the same pinned GitHub evidence as Codex. Issue #2 owns the simulator-first
implementation and the live gate remains closed.

## Integration controls

The separate owner key is required in addition to the relay bearer for plan
decisions, verification, follow-up, recovery and dependent base binding.
SQLite records plan decisions, explicit attempt replacement with attested
evidence, and base binding. Replacing an unknown attempt preserves the original
audit record and dispatch reference and assigns a new result branch and
attempt UUID. The Android client displays the approved scope and task states.
It encrypts optionally saved credentials with an Android Keystore key.

Dependent tasks stay blocked after their prerequisites are verified. The
owner integrates the prerequisite commits using a merge that preserves their
SHAs and authorizes the exact new protected-branch tip. The relay verifies
ancestry of every prerequisite and the original base before computing a new
digest. If integration rewrites commits, create a fresh plan rather than
asserting ancestry. Review the exact result and rerun trusted CI independently:
a green status can include tests modified by the worker.

The optional private role sockets use distinct UIDs, separate homes, peer
credential checks and root-owned hash-pinned binaries. The shipped factory
does not start or connect a live role. Deployment verification is a separate
gate. See the [Raspberry Pi procedure](deploy/raspberry-pi.md).

## Deployment modes

`factory()` defaults to the Phase 1-compatible mock. The explicit simulation
overlay reads a protected project registry and separate key files, serves
the orchestration routes, and constructs deterministic local providers.
Result and prerequisite verification use synthetic repository data, and plan
snapshots label the evidence as simulated. SQLite binds a plan to its runtime
mode so a simulation plan cannot be claimed by a live worker.

The role-check overlay mounts only the three Unix sockets. It requires the
fixed Linux peer UIDs and verifies that all three roles are disabled. The
separate owner-gated pilot overlay wires the role clients, the GitHub
specification publisher through the dispatcher, and a repository-allowlisted
read-only GitHub App installation credential. Only the enabled roles in the
pilot registry may start. Keep pilot credentials and activation flags out of
simulation and default Compose deployments.
