# AgentRelay roadmap

AgentRelay is heading towards an open-source, self-hosted control plane for AI-assisted software development and
infrastructure management. The owner's Raspberry Pi 5 is the first reference implementation, not a dependency. The
stack stays a modular Python backend, SQLite, the Kotlin Android app and Docker Compose. There are no microservices,
no distributed schedulers and no Kubernetes.

## Self-development (current)

1. **Permanent APK signing.** Done; see [android-signing.md](android-signing.md).
2. **In-app update center.**
   - Discover releases from GitHub Releases: `android-b*` now, a backend tag prefix later.
   - Show installed and available versions, release notes, compatibility and verification results.
   - Notify the owner of updates; installation always goes through Android's own package installer and is started
     by the owner.
3. **Deployment supervisor.**
   - A small host service, independent of the relay, that deploys a verified backend release only after the owner
     approves that release's digest.
   - It pauses projects and checkpoints in-flight operations, backs up the database and configuration, health-checks
     the new release and rolls back on failure.
   - It resumes only the projects that were running before.
   - Agents get no root access, no arbitrary privileged execution and no signing keys.
4. **AgentRelay Studio.**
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
