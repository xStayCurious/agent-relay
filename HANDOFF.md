# Resume here

PR #1 is ready for independent follow-up once both Check jobs are green. Keep it open until that review is complete. Compare the current head with the review disposition on the PR. Android now distinguishes resuming a connection from retrying a failed attempt. Both preserve the task ID in the current activity.

Keep live adapters disabled. Read FEASIBILITY.md and ARCHITECTURE.md for the provider, repository scope and OS confinement gates. The next independent tasks remain P0-01 (verify provider terms, scheduled task scopes and limits) and P1-01 (preserve mock request identity across activity recreation) in .agents/tasks. No real account test is authorized by the mock PR.

## Phase 2A

PR #1 merged at `6c7a27a`. Prerequisite [PR #3](https://github.com/xStayCurious/agent-relay/pull/3)
defines the adapter contract. Claude has independent file ownership in
[issue #2](https://github.com/xStayCurious/agent-relay/issues/2).
[Issue #4](https://github.com/xStayCurious/agent-relay/issues/4) tracks durable
dispatch, Codex Cloud and the manager. Review the prerequisite before the
stacked implementation. Keep live providers disabled pending documented
account, terms, permissions and Raspberry Pi isolation verification.

## Owner deployment evidence

The owner verified merged Phase 1 on Raspberry Pi 5, Ubuntu 24.04 ARM64.
Docker Compose built and started the relay, Tailscale Serve supplied private
HTTPS, and the earlier Phase 2A Android APK used the Phase 1 relay to
authenticate and observe queued, running and completed for a mock task.
See [the Pi upgrade procedure](deploy/raspberry-pi.md). Phase 2A server
deployment, provider authentication and live execution remain unverified.
