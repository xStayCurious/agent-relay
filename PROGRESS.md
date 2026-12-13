# PR #1 status

The mock relay now restricts and canonicalizes project identifiers, bounds request bodies, exposes authenticated worker health and recovers from SQLite errors. Explicit attempts preserve task identity. NDJSON heartbeats and cursors support reconnection. The Android client distinguishes failed jobs from dropped connections. The development requirements still include the test dependencies. The runtime image installs the smaller production set.

The test suite injects SQLite errors while claiming work and recording outcomes and exercises retry, replay, migration and restart. The server CI job also disconnects and reconnects to a Compose stream over HTTP. The Android CI job runs JVM tests and produces AgentRelay-debug. See PR checks for the current head.

Official CLI help and source support the Codex feasibility findings. Native Claude scheduled tasks are a candidate. Direct provider documentation access, written clearance and a cross-repository pilot remain open. The owner verified the Phase 1 Pi ARM64 relay, private Tailscale HTTPS and the earlier Android APK mock flow. Phase 2A deployment and deployed UID isolation remain unverified; see HANDOFF.md.

## Phase 2A

The server implements local durable leases, per-attempt UUIDs, submission
fencing, restart reconciliation and container health. The manager proposes
structured plans through the official CLI interface. Plans require distinct
bearer-authenticated owner approval before execution. GitHub evidence verifies
results on the pinned head and releases dependent tasks. Provider tests use a
simulated executable. The default factory remains mock-only. See issue #4
and its linked PR for CI and APK evidence.
