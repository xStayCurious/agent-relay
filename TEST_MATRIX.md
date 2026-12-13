# Validation

| Area | Evidence required |
| --- | --- |
| Server PR | pytest covers auth, malformed IDs, size and project validation, path containment, concurrent replay/conflict, failed attempts, duplicate retry, SQLite faults, migration, restart and heartbeats/cursors |
| Android PR | Check runs JVM tests for request identity, status/retry behavior and repository validation, builds the debug APK and uploads AgentRelay-debug |
| Deployment | Compose build, unauthenticated 401, authenticated submit, disconnect, cursor reconnect, ordered status and idempotent replay. Verify restart separately for persistence changes. |
| Device pilot | Android 8+ on tailnet, verified HTTPS host, wrong key denied, distinct projects, disconnect and resume, failure behavior and activity recreation |
| Pi pilot | Ubuntu 24.04 ARM64, volume permissions, reboot and private reachability |
| Provider gates | See FEASIBILITY.md. Include UID and process-level credential isolation, trusted claims and GitHub reconciliation before any provider rollout. |
