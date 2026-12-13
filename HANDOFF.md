# Resume here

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
to preserve the existing volume and Serve listener. Phase 2A operation on the
Pi and live provider authorization remain unverified.
