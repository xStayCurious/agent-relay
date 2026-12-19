# AgentRelay

[Engineering index](AGENTS.md) · [Projects architecture](docs/architecture-optimization.md) · [Current checkpoint](HANDOFF.md#current-checkpoint)

Self-hosted Android chat for coordinating coding work across GitHub projects. Apache 2.0. The default mock profile simulates one task per request. No repository access or AI account required.

## Run on a private host

Target Ubuntu 24.04 on a Pi 5 or AMD64 Linux with Docker Compose v2, OpenSSL and Tailscale. In a fresh checkout create a relay-only key once, store it privately and start the service.

```sh
(umask 077; set -C; echo "RELAY_KEY=$(openssl rand -hex 32)" > .env)
docker compose up -d --build
tailscale serve --bg http://127.0.0.1:8765
```

Enable tailnet HTTPS and restrict access to the phone first. Use Serve only, never Funnel. Keep the named data volume private across restarts. Use a dedicated node with no conflicting Serve routes. To stop, remove the Serve mapping and run `docker compose down`. To rotate the key replace it in .env and recreate the container.

## Try chat

Download **AgentRelay-debug** from a successful GitHub Actions **Check** run and unzip app-debug.apk on a trusted Android 8+ test device. Different CI debug signing keys may require uninstalling an older build. Connect Tailscale, enter the verified full machine hostname ending in .ts.net without scheme or path, the 64-character relay key via a secure channel, and owner/repository. Send a short request. Expect queued → running → completed. Use Resume after an interrupted connection. Retry task starts another attempt if the task failed. The form and transcript are memory-only. No desktop needed.

See [CONTRIBUTING](CONTRIBUTING.md) for development, [SECURITY](SECURITY.md) before deployment and [FEASIBILITY](FEASIBILITY.md) for provider gates.

Phase 2A adds durable dispatch and an owner-approved plan API. See
[Architecture](ARCHITECTURE.md) for the routes and
[Feasibility](FEASIBILITY.md) for activation gates. The shipped server and Android
client run the mock workflow. Provider and planner paths are exercised using
a simulated CLI and GitHub evidence.

For the existing Raspberry Pi install, use the [mock-only upgrade
procedure](deploy/raspberry-pi.md). It preserves the named SQLite volume and
the Tailscale Serve configuration.

The optional simulation Compose profile supports the Android **Orchestration**
tab, including separate owner approval, simulated Codex and Claude tasks and
local evidence verification. It keeps provider access disabled. See the
[Pi deployment](deploy/raspberry-pi.md) and the
[Claude trigger pilot checklist](docs/claude-trigger.md).

The owner verified the simulation on Pi 5 and Android over private Tailscale
HTTPS at `a9f6405`. For the next qualification, follow the
[first Codex Cloud pilot](deploy/codex-first-pilot.md). Phase 3 and the Claude
dispatcher are separate from this Codex-only pilot.
