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

## Implementation sequence

Approved direction with staged implementation gates from [the audit](architecture-optimization.md). Keep the product milestones above. Move a small behavior check into phase 0 so phase 1 can be judged. Expand coverage and Android presentation in phase 6. The [owner brief](owner-initiative.md) remains the source of scope.

Each row is a reviewable milestone. File names under server refer to the Python modules and their adjacent tests. Preserve [API v1](agents-api.md), owner approval, workflow integrity, existing project IDs, provider sign-ins and Android signing in every phase. Use additive, versioned fields with legacy fixtures. Default new execution paths off. Before rollback drain and reconcile external operations. Never erase history to retry.

| Phase and dependency | Change and reason | Acceptance and tests | Migration and fallback | Capability and complexity |
|---|---|---|---|---|
| 0 · Integrated via #31, ADR 0003 | Extend server/test_autopilot.py and test_repository_context.py with a synthetic launcher fixture and [benchmark rows](performance-benchmarks.md). Separate successful CI from interaction evidence. | Reject docs-only code delivery, keep a green unwired build unverified, reject stale run attempts, record a successful interaction separately. No live credentials. | Fixtures only initially. Revert fixture changes independently. | Economical, small |
| 1a · Native Codex pilot after 0, ADR 0002 | [Synthetic rehearsal](launcher-pilot.md) covers existing push versus relay editing. Keep role_ipc.py and codex_cli.py boundaries under review. Leave claude_local.py tool denial intact. | Pass [isolation tests](security-architecture.md), cancel, restart and reject foreign heads in simulation. Obtain approval before disposable hosted trials. Meet the benchmark gate. | Add optional attempt metadata. Pin existing projects to original delivery. Disable new starts and reconcile before returning to relay edits. | Frontier boundary review, economical fixtures, large |
| 1b · Isolated native Claude Code after 1a, ADR 0002 | Qualify a provider-independent isolated workspace in the Claude adapter. Start with full authorized checkout, search and file tools. Add bounded build/test tools only after isolation checks. Route Git changes through the trusted publisher and capture structured lifecycle events. | Prove subprocess and credential isolation, command and egress denial, resume, interrupt and reconciliation with synthetic fixtures. Verify supported subscription authentication and no mandatory paid API on a separately authorized disposable trial. | Keep the existing tool-disabled lane. Default native Claude off and drain/reconcile work before disabling the optional adapter. | Frontier architecture and security review, economical tests, large |
| 2 · Durable scheduling after 0 and the phase 1 interface, ADR 0001 | Extract typed operation journal and revision checks from Autopilot. Add feedback deduplication, fair lanes and path claims. | Extend test_resilience.py and test_feedback_recovery.py with crash windows, double approval, expired leases, reordered feedback, changed workflow and two busy projects. One effect, no lost commands. | Translate recognized flight records. Quarantine unknowns. Shadow-read before switching writers. Roll back only after journal drain. | Frontier state design, economical test matrix, large |
| 3 · Context after 2, ADR 0004 | Extend [context](repository-context.md) and test_source_files.py. Keep full owner text plus revision and digest. Select approved org and project rules, task, ADRs, related source and recent failures. | Test renamed and deleted files, cross-project isolation and oversized criteria. Key disposable symbol data by repo, SHA, policy and parser version. Fetch omissions by reference or stop explicitly. | Tag summaries with covered sections and omissions. Drop derived cache to restore direct reads. | Economical, medium |
| 4 · Efficiency after 0–3, ADR 0002 | Apply [routing](model-routing.md) to agent_for, manager_due and budget_reason. Deduplicate diagnostics before considering filters. | Replay malformed responses, quota resets, approval waits and repeated failures in test_multi_provider.py. Preserve errors and compare total turns per acceptance. | Version opt-in policies. Restore previous preset and retain usage. | Economical, medium |
| 5 · Skills after 3, ADR 0004 | Add a reviewed manifest keyed by role, project, language and task type to context selection. Allow user-authored SKILL.md and approved org defaults. | Pin source and digest, review licenses and scripts. Test selective Android, CI and security recipes, hostile instructions and revocation. No automatic script execution or authority expansion. | Optional references only. Disable manifest to return to ordinary context. | Economical, medium |
| 6 · Evidence UI after 2 and 4, ADR 0003 | Extend passed and apply_acceptance plus CommandCenter.kt, AgentNetwork.kt and Policy.kt. Surface blockers, objective revisions, receipts and coverage. | Test stale UI after resume, duplicate taps, offline recovery, wrong digest and missing usage. Exercise the Android, web and staging checks in the audit. | Add nullable evidence fields. Legacy clients retain CI labels. Hide new views independently of stored receipts. | Economical UI, frontier review of authorization changes, large |
| 7 · Portability after 1, 2 and 6, ADR 0001 | Follow [public readiness](future_public_optimization.md) in server/runtime.py, Compose, deploy/upgrade-existing.sh and AppUpdates.kt. Start with read-only node health. | Fresh ARM64 and x86-64 installs, no-provider startup, denied remote writes, signer mismatch, failed upgrade and verified recovery with active and paused fixtures. | Preserve private defaults. Canary on a disposable host, restore compatible image and settings, revoke node enrollment. | Frontier trust and rollback review, economical packaging, large |

### Decisions for the owner

Before a live pilot choose the disposable repository, permitted provider/account, allowed branch authority and time/quota ceiling. Decide which projects require device acceptance before dependents proceed and whether cross-provider transfer may be automatic. Until decided retain current settings, keep trials simulated and do not broaden permissions. Publication, signing, installation, production access and merges remain separate decisions.
