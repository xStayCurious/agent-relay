# Shared engineering rules
Read PRODUCT.md, SECURITY.md, HANDOFF.md, PROGRESS.md and .agents/tasks before work. Review ARCHITECTURE.md, CONTRACTS.md and relevant decisions. Use the existing isolated checkout. No worktrees unless explicitly requested.

Claim one ready task in a GitHub issue with a single assignee and linked branch. Check for competing claims, unmet dependencies and overlapping paths before editing. Use feat/<id>-<slug>, fix/ or docs/ from current main. Restrict edits to listed paths. Coordinate shared contract changes in a separate prerequisite PR. At most two direct subagents per parent and no recursive delegation. Children may not delegate.

Use .agents/templates/task.md in the issue and PR. Report blockers immediately there. Push a tested branch and record sanitized evidence and next action for the next session. Never require the owner to shuttle context. Follow CONTRIBUTING.md merge gates. No real providers, release or production changes without explicit approval and prerequisite clearance.
