# Execution and deployment boundaries

[Security policy](../SECURITY.md) applies throughout. Current host separation is described in the [role unit](../deploy/systemd/agentrelay-role@.service) and [Claude override](../deploy/systemd/claude-role.conf). Current Claude Projects disables tools. The following gates are proposed for tool-enabled execution. A worktree shares Git metadata and provides no security boundary.

## Threats and controls

| Threat | Enforce outside the model | Denial or recovery test |
|---|---|---|
| Untrusted source, workflow, MCP result or prompt asks for secrets | Broker authenticates the owner and binds repo ID, objective digest, base, workflow, paths, tools, environment, expiration and attempt. Workers receive no owner key or GitHub administration token. | Replay an expired claim, change the workflow or substitute a repository. Block and explain the changed field. |
| Build reads provider login or other projects | Official sign-in remains in a separate service identity. Run tools under a distinct confined identity with an ephemeral checkout, private temporary directory, read-only toolchain, no shared Git config, Docker socket, host home or writable policy. | Probe synthetic canaries including symlink escapes, child processes, environment and proc views. If login isolation cannot be demonstrated, leave tools disabled. |
| Malicious dependency or MCP tool exfiltrates data | Deny outbound traffic by default including metadata, tailnet and relay. Allow only approved mirrors via a broker. Pin dependencies, verify provenance, scan image and lockfiles and review scripts. Restrict MCP methods, arguments, roots, size and time. | Deny arbitrary URLs, root changes and undisclosed hooks. Test with synthetic secrets, redact before storage and exclude raw traces. |
| Worker publishes outside scope | Prefer a patch or a restricted task branch. Broker verifies parent, exact diff, modes, workflow and required checks before PR. Require human approval for expanded scope, protected writes, deployments and releases. | Reject a foreign head, stale result or substituted artifact. Disable hosted push if write scope cannot be bounded. |
| Crash or resource exhaustion | Limit process tree, time, disk, CPU and memory. Stage reports and digests outside the writable checkout. Revoke capability, stop children and reclaim scratch only after reconciliation. | Kill mid-publish, fill scratch, lose network and restart. Preserve unresolved workspace evidence under restricted retention and never duplicate a write. |

## Raspberry Pi 5 envelope

Owner reference is 16 GiB-class hardware. The role unit caps memory at 768M and tasks at 64, with Claude memory raised to 1536M. These are configuration limits. No Pi RSS was measured. Start with hosted builds, one active turn per provider, a proposed 1 GiB relay budget and at least 4 GiB free for OS, Docker and other services. One optional local trial gets at most two cores, 2 GiB RAM, 64 processes, 5 GiB scratch and 30 minutes. Reserve space separately for two images, a verified full backup and database growth. Refuse admission under pressure. Move Gradle, emulators and indexing off-host if contention appears. Monitor temperature, CPU throttling, memory peak, storage writes and latency.

## Connected hosts and updates

Start with a read-only health interface. An owner enrolls a node by verifying its identity and granting project/environment-specific capabilities. Use rotating mutual TLS identities, signed expiring jobs, heartbeat capacity, a revocation list and per-attempt artifact receipts. Fence stale nodes. SSH, SFTP, Docker, databases and cloud APIs need separate typed operations and explicit target scopes. A trusted connector resolves short-lived secret references locally. Never export a password vault into an agent. Keep production changes approval-controlled.

Preserve [Android signing](android-signing.md), application ID, version monotonicity and installer confirmation. Keep the [host upgrade script](../deploy/upgrade-existing.sh) separate from project execution. Before a future phone-initiated swap, authenticate approval of a specific release digest outside the relay. Drain work, verify backup restoration on a copy, retain old image and config, probe inventory and health, then resume only previously running projects. Image rollback cannot reverse incompatible schema changes. Freeze writes and reconcile before restoring a protected snapshot. See [distribution audit](future_public_optimization.md).
