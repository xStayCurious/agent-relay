# Architecture decision records

Use a stable number, status, context, alternatives, rationale, consequences and a reconsideration trigger. Link evidence and any explicit [owner decision](docs/owner-decisions.md). Supersede by new record with backlinks. A documentation merge alone does not authorize implementation.

## ADR 0001 — Keep one Projects scheduler

**Status** Direction approved by the [owner](docs/owner-decisions.md#architecture-approval-and-phase-0), building on [existing behavior](docs/architecture-optimization.md). Parallel agents need consistent ownership and a durable record after restarts.

**Choice and alternatives** Keep SQLite and one scheduling authority. Add typed operation records and per-project ordering. Replacing Projects with Symphony or running Agent Orchestrator alongside it would split approval, retry and PR ownership. Provider transcripts lack authoritative GitHub state.

**Consequences** Incremental migration preserves active projects. Serialize conflicting writes and measure queue age. Reconsider a separate queue or database if measured contention persists after reducing transaction time or independent failover hosts become necessary.

## ADR 0002 — Select execution per task

**Status** Direction approved. Pilot Codex first, then qualify isolated native Claude Code. [Repository access](docs/repository-context.md) already supports relay edits and Codex push.

**Choice and alternatives** Retain bounded edits for small changes. Prefer a proven isolated checkout for cross-file build work. Reject unrestricted host shells and mandatory ACP. Full checkout access can eliminate repeated discovery, while a single adapter would exclude unsupported accounts.

**Consequences** Two methods need the same [authorization tests](docs/security-architecture.md), cancellation and evidence checks. Reconsider defaults after paired trials or changes in provider terms, tool isolation or cost.

## ADR 0003 — Separate merge and acceptance

**Status** Approved direction. Phase 0 records separate owner attestation alongside CI evidence. See the [phase 0 result](docs/performance-benchmarks.md#phase-0-regression-result). This follows the [launcher case study](docs/performance-benchmarks.md).

**Choice and alternatives** Bind an objective to explicit behavior checks and an artifact receipt. File type, CI alone and a model review each miss unwired code. Manual verification of every trivial change would waste owner time.

**Consequences** Some merged tasks await verification. Preserve older status values and add an independent evidence field. Reconsider gate strength per risk tier when measured review delays or escaped defects change.

## ADR 0004 — Store engineering knowledge beside code

**Status** Approved direction. Repository location and selective loading required by [owner direction](docs/owner-decisions.md). The file layout is proposed here.

**Choice and alternatives** Keep the original brief separate, extend existing topic files, and use this append-only decision register. A second planning repository loses branch alignment. A universal prompt repeats history. Provider memory can expire.

**Consequences** Contributors maintain links and update evidence with changes. Git stores public-safe engineering records only. Runtime state stays in SQLite. Split records into individual files if the index becomes difficult to navigate or concurrent edits conflict.

## Historical decisions

The following entries predate Projects. The Claude trigger refers to Phase 2A. Current Projects uses a separate [local CLI path](docs/model-routing.md).

- SQLite is canonical. Conversation resume is optional. Manager turns use a compact database-derived state packet and a validated, typed proposal.
- Use one mock consumer and persist attempt state and events in one transaction. Use cursor-based NDJSON with heartbeats. A reconnect or duplicate POST replays the approved intent, while an explicit retry advances a failed attempt.
- Use case-insensitive canonical GitHub names for display and replay. Real routing requires a numeric repository registry and independent checkout containment.
- Evaluate user-configured GitHub event triggers for Claude. Headless CLI creation is unsupported per the review. Use GitHub as the evidence channel for both providers. Live dispatch requires a claim before write authority and provider-specific clearance.
- Isolate manager, dispatcher, relay and Codex adapter. Keep provider sign-in under the official tool, private to its intended identity. AgentRelay uses no automation credential seeding and provides no paid API fallback. This product constraint may rule out a provider workflow.
- Use verified TLS on the expected tailnet hostname and a manually provisioned single-owner bearer for the mock. A hostname suffix validates input format only. The owner verifies the destination out of band.
