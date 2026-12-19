# AgentRelay roadmap

AgentRelay is heading towards an open-source, self-hosted control plane for AI-assisted software development and
infrastructure management. The owner's Raspberry Pi 5 is the first reference implementation, not a dependency. The
stack stays a modular Python backend, SQLite, the Kotlin Android app and Docker Compose. There are no microservices,
no distributed schedulers and no Kubernetes.

## Stabilization before automation

The next acceptance gate is the [existing game project](../HANDOFF.md). Verify launcher, match start,
legal movement and turn progression from the PR artifact. Keep CI, human device checks and release authorization
separate. Reconcile stale attempts before using the relay on its own source.

## Self-development (current)

1. **Permanent APK signing.** Done; see [android-signing.md](android-signing.md).
2. **In-app update center.** Android 0.9.4 implements on-demand public release discovery in Settings and Studio.
   It checks the published SHA-256, package, newer version and installed signer before invoking Android.
   First update from 0.9.3 is manual. Verify the next signed update on-device. Remaining work follows.
   - Discover releases from GitHub Releases: `android-b*` now, a backend tag prefix later.
   - Show installed and available versions, release notes, compatibility and verification results.
   - Notify the owner of updates; installation always goes through Android's own package installer and is started
     by the owner.
3. **Deployment supervisor.** [The one-shot host script](../deploy/upgrade-existing.sh) handles standard
   Compose discovery, safe-boundary pause, backup, image fallback and selective resume. A verified backend
   artifact feed and independently authenticated phone-to-host approval are still required for unattended swaps.
   Never accept arbitrary git refs, commands or container mounts from a project.
   - A small host service, independent of the relay, that deploys a verified backend release only after the owner
     approves that release's digest.
   - It pauses projects and checkpoints in-flight operations, backs up the database and configuration, health-checks
     the new release and rolls back on failure.
   - It resumes only the projects that were running before.
   - Agents get no root access, no arbitrary privileged execution and no signing keys.
4. **AgentRelay Studio.** Android 0.9.4 groups real AgentRelay project records, update checks, issue feedback,
   approvals and CI access through the canonical Projects API. The target is the repository default branch.
   Keep development on PR #24 until integrated. Remaining goals follow.
   - A self-development workspace: backlog, bug reports, sanitized diagnostics, agent progress, component health,
     release candidates, approvals, deployment history and recovery.
   - Suggested improvements wait for the owner's approval.

## Platform (later, in order)

1. Concurrent tasks and dynamic agent delegation.
2. Multi-project scheduling and shared provider resource budgets.
3. Universal connection registry.
4. SSH, SFTP, local filesystem and Docker adapters.
5. Configurable source, execution, build and deployment environments.
6. Local and remote hardware resource monitoring.
7. Remote application development and deployment.
8. Integration with existing secrets managers.
9. Web dashboard, CLI and external automation API, including n8n.
10. Portable installation and open-source documentation.
