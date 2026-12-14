# Resume here

## Owner-confirmed live Codex Direct

On December 14, 2026, the owner confirmed live Codex Cloud creation and
continuation from the Android app through the Pi relay. After closing and
reopening AgentRelay, the owner switched between two existing conversations.
Each returned its own historical context and retained its original UUID.
The next physical check is the Claude Cloud account and follow-up flow.

The Phase 1 relay merged at `6c7a27a`. The reviewed Phase 2A stack contains
the shared contract and approved-text validation in [#3](https://github.com/xStayCurious/agent-relay/pull/3),
the Claude adapter in [#6](https://github.com/xStayCurious/agent-relay/pull/6),
and the packaged simulation, relay role wiring, and Android updates in
[#5](https://github.com/xStayCurious/agent-relay/pull/5). The integration branch
contains Claude's exact commits for combined CI. Claude retains the
three paths in [issue #2](https://github.com/xStayCurious/agent-relay/issues/2).

The v1 compatibility test now passes with Claude's branch. The independent
#6 review found two separate fail-closed edge cases. See the [review and merge
sequence](deploy/phase-2a-review.md). Keep provider execution disabled.

## Owner deployment evidence

The owner verified merged Phase 1 on Raspberry Pi 5, Ubuntu 24.04 ARM64.
Docker Compose built and started the relay, Tailscale Serve supplied private
HTTPS, and the earlier Phase 2A Android APK authenticated and observed a
Phase 1 mock task reach queued, running and completed. Orchestration routes
require the Phase 2A server. Follow the [Pi simulation upgrade and rollback](deploy/raspberry-pi.md)
to preserve the existing volume and Serve listener. The owner has verified
Phase 2A simulation on the Pi. Live provider authorization is still pending.

## Owner-confirmed Phase 2A physical deployment

The owner deployed exact commit
`a9f6405594175b95ce2b5757f7e606d759511437` to Raspberry Pi 5 using the simulation
Compose overlay. The container built and became healthy. An Android phone
over private Tailscale HTTPS submitted an orchestration request, approved the
plan with the separate owner key, and displayed **Verified simulated evidence**.
This verifies the physical simulation deployment and phone-to-relay workflow.
Installed provider role isolation, real authentication, and live results still
require their dedicated checks.

Next is the [one-task Codex Cloud pilot](deploy/codex-first-pilot.md).
Use the provider-free Pi preparation script while leaving the working
simulation running. PR #6's two adapter findings remain open on its reviewed
head; the Codex-only pilot keeps that dispatcher disabled. Phase 3's isolated
proposal is independent of this pilot. See issue #7 for the versioned contract
handoff.
