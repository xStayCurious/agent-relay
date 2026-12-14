# Validation

| Area | Evidence required |
| --- | --- |
| Server PR | pytest covers auth, malformed IDs, size and project validation, path containment, concurrent replay/conflict, failed attempts, duplicate retry, SQLite faults, migration, restart and heartbeats/cursors |
| Android PR | Check runs JVM tests for request identity, status/retry behavior and repository validation, builds the debug APK and uploads AgentRelay-debug |
| Deployment | Compose build, unauthenticated 401, authenticated submit, disconnect, cursor reconnect, ordered status and idempotent replay. Verify restart separately for persistence changes. |
| Device pilot | Android 8+ on tailnet, verified HTTPS host, wrong key denied, distinct projects, disconnect and resume, failure behavior and activity recreation |
| Pi pilot | Ubuntu 24.04 ARM64, volume permissions, reboot and private reachability |
| Provider gates | See FEASIBILITY.md. Include UID and process-level credential isolation, trusted claims and GitHub reconciliation before any provider rollout. |

Phase 2A server coverage includes concurrent SQLite claims, stale ownership,
pre- and post-fence SIGKILL recovery, a lost submission response, duplicate
approval/retry/evidence events, official CLI argument simulation, execution
bounds, follow-up ambiguity, project policy and GitHub result scope and checks.
Compose CI waits for the container probe and exercises mock replay over HTTP.
The Android job continues to run JVM tests and publish the debug APK. Live
subscription authentication, Pi ARM64 confinement and transport, and on-device
Android installation remain manual gates.

### Owner deployment evidence

| Test | Result |
| --- | --- |
| Phase 1 relay on Pi 5, Ubuntu 24.04 ARM64, Docker Compose | Owner verified build and startup |
| Phase 1 private HTTPS via Tailscale Serve | Owner verified |
| Earlier Phase 2A APK to Phase 1 relay | Owner verified authentication and mock queued, running and completed |
| Phase 2A simulation on Pi 5 and Android | Owner confirmed at `a9f6405` |
| Live Codex Direct on Pi and Android | Owner verified creation, continuation, and switching between two conversations after restarting the app. Both retained their UUIDs and their own historical context. |
| Live Claude Direct on Pi and Android | Pending owner account sign-in and confirmation of a queued follow-up in Claude. |
| Provider login, effective deployed isolation and live two-provider execution | Pending, disabled |

### Deployable orchestration profile

Compose CI exercises the actual simulation overlay through HTTP as the
Android client uses it. It covers project and text validation, a stable
proposal ID, separate owner authorization, Codex-to-Claude dependency
progression and labeled synthetic evidence without GitHub PR links. The
default Compose smoke still covers the original mock API. The combined
server suite includes the exact Claude branch and the v1 publisher
conformance test. The updated debug APK is a CI artifact. The owner subsequently verified Phase 2A simulation on the Pi. The installed
provider roles still require separate qualification.

### Owner-confirmed Phase 2A evidence

| Check | Outcome |
| --- | --- |
| Simulation Compose build and health on Raspberry Pi 5 | Owner confirmed at `a9f6405594175b95ce2b5757f7e606d759511437` |
| Android orchestration via private Tailscale HTTPS | Owner submitted a plan request and approved it using the separate owner key |
| Simulated dependency and evidence flow | Owner reached **Verified simulated evidence** on the phone |
| Installed provider-role isolation, real Codex sign-in, and a verified Cloud PR | Pending the [first Codex pilot](deploy/codex-first-pilot.md) |
