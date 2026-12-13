# Resume here

PR #1 is ready for independent follow-up once both Check jobs are green. Keep it open until that review is complete. Compare the current head with the review disposition on the PR. Android now distinguishes resuming a connection from retrying a failed attempt. Both preserve the task ID in the current activity.

Keep live adapters disabled. Read FEASIBILITY.md and ARCHITECTURE.md for the provider, repository scope and OS confinement gates. The next independent tasks remain P0-01 (verify provider terms, scheduled task scopes and limits) and P1-01 (preserve mock request identity across activity recreation) in .agents/tasks. No real account test is authorized by the mock PR.
