# AgentRelay engineering index

Start with [security](SECURITY.md), the [current checkpoint](HANDOFF.md#current-checkpoint) and the assigned issue. Open only relevant sections below. Verify the branch, head, dependencies and competing claims before editing.

| Need | Authority |
|---|---|
| Scope or owner direction | [Product baseline](PRODUCT.md) · [owner record](docs/owner-decisions.md) · [original brief](docs/owner-initiative.md) |
| Next work | [Roadmap](docs/roadmap.md#implementation-sequence) · [decisions](DECISIONS.md) · [task history](.agents/tasks/README.md) |
| Projects or Android | [Audit](docs/architecture-optimization.md) · [API](docs/agents-api.md) · [repository access](docs/repository-context.md) · [Android](android/HANDOFF.md) |
| Execution or operations | [Routing](docs/model-routing.md) · [boundaries](docs/security-architecture.md) · [distribution](docs/future_public_optimization.md) |
| Research or measurement | [Integrations](docs/integration-evaluation.md) · [benchmarks](docs/performance-benchmarks.md) · [provider evidence](FEASIBILITY.md) |
| Earlier modes | [Architecture](ARCHITECTURE.md) · [contracts](CONTRACTS.md) · [progress](PROGRESS.md) |
| Review and tests | [Contributing](CONTRIBUTING.md) · [test matrix](TEST_MATRIX.md) · [task template](.agents/templates/task.md) |

Use the existing checkout, no extra worktrees unless requested. Claim one ready issue with a single assignee and linked feat/, fix/ or docs/ branch from current main or the designated integration head. Use the template in issue and PR. Stay within listed paths. Coordinate contract changes in a prerequisite PR. At most two direct subagents, no recursive delegation.

Report blockers on the task. Push tested changes with sanitized evidence and next action. Update the affected document and checkpoint. Preserve owner sources separately from proposals. No live provider runs, release, deployment or merge without explicit approval and prerequisite checks.
