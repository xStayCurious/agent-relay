# Resume here

PR #1 merged at `6c7a27a`. The shared v1 provider contract is in
[PR #3](https://github.com/xStayCurious/agent-relay/pull/3). The server and
Android integration are in [PR #5](https://github.com/xStayCurious/agent-relay/pull/5).
Claude owns the three [issue #2](https://github.com/xStayCurious/agent-relay/issues/2)
paths in [PR #6](https://github.com/xStayCurious/agent-relay/pull/6). The
published #6 head needs to adopt the v1 contract before the two adapters can
pass combined conformance. See the [review dispositions and merge sequence](deploy/phase-2a-review.md).

Keep the shipped relay mock-only. Live activation requires the documented
account, permissions, terms and Raspberry Pi isolation verification plus
independent review and owner approval.

## Owner deployment evidence

The owner verified merged Phase 1 on Raspberry Pi 5, Ubuntu 24.04 ARM64.
Docker Compose built and started the relay, Tailscale Serve supplied private
HTTPS, and the earlier Phase 2A Android APK used the Phase 1 relay to
authenticate and observe queued, running and completed for a mock task.
See [the Pi upgrade procedure](deploy/raspberry-pi.md). Phase 2A server
deployment, provider authentication and live execution remain unverified.
