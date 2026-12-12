# Validation
| Area | Required evidence |
| --- | --- |
| Server PR | pytest server covers missing/wrong key, invalid prompt, unknown ID, idempotency, conflict, event order, replay and restart |
| Android PR | Check builds debug APK and uploads AgentRelay-debug |
| Deployment change | Compose build, reject unauthenticated POST, authenticated submit and read all three events, verify persistence after restart |
| Device pilot | Android 8+ on tailnet, trusted HTTPS, wrong key denied, two distinct projects, disconnect and retry unchanged, rotation and failure behavior documented |
| Pi pilot | Ubuntu 24.04 ARM64, volume permissions, reboot, private reachability only |
| Provider gate | FEASIBILITY.md permission review then live acceptance per provider |
