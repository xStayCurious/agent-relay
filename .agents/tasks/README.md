# Queue
Both tasks depend on the bootstrap PR merging. Claim separately using the issue process in AGENTS.md. Neither authorizes live execution.

| ID | Suggested owner | Allowed paths | Acceptance |
| --- | --- | --- | --- |
| P0-01 | Codex | FEASIBILITY.md | Verify current provider terms, Claude scheduled-task eligibility, two-repo scope and remote execution gates. Record dated evidence and remaining gaps. |
| P1-01 | Claude | android/ | Preserve request UUID across rotation without saving credentials. Test interrupted replay and verify APK build. |

## Phase 2A

| ID | Owner | Allowed paths | Delivery |
| --- | --- | --- | --- |
| 2A-00 | Codex | CONTRACTS.md, .agents/tasks/README.md, server/dispatch_contract.py, server/test_dispatch_contract.py | Shared interface prerequisite PR |
| 2A-01 through 2A-03 | Codex | server/ except Claude and contract files, android/ for the Phase 2A client, deploy/, compose.yaml, .github/workflows/check.yml, ARCHITECTURE.md, FEASIBILITY.md, HANDOFF.md, PROGRESS.md, README.md, TEST_MATRIX.md | Durable dispatch, Codex adapter and manager in the Phase 2A PR |
| 2A-04 | Claude | server/claude_trigger.py, server/test_claude_trigger.py, docs/claude-trigger.md | Separate PR from the contract head, tracked in [#2](https://github.com/xStayCurious/agent-relay/issues/2) |

Integrate only after independent review of the interface. All providers other
than the mock stay disabled. Simulation and contract work may proceed in
parallel. Coordinate shared path changes before editing.

Issue #4 owns the Phase 2A Android flow and shared GitHub REST client,
spec publisher and deployment integration. Issue #2 owns its adapter,
its private tests and its setup documentation.
