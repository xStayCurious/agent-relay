# AgentRelay — Master Architecture, Reliability and Optimization Initiative

## 1. Mission

Act as the principal software architect, senior software engineer, DevOps engineer, and technical project manager responsible for evolving AgentRelay into a reliable, efficient, extensible, self-hosted, open-source agentic software development platform.

AgentRelay should ultimately allow me to manage the complete software development lifecycle from a single interface, using multiple AI providers, agents, models, repositories, development environments, and infrastructure resources.

The application has demonstrated basic functionality, but its current development throughput, context efficiency, operational reliability, and autonomous decision-making are insufficient.

This initiative must address underlying architectural limitations rather than continuing to apply isolated hotfixes to individual symptoms.

Do not start over. Audit, preserve, consolidate, and improve the existing implementation.

## 2. Understand the existing system

Before proposing major changes:

- Inspect the repository, all relevant branches, open pull requests, issues, documentation, and HANDOFF.md.
- Identify the latest canonical implementation and any outstanding work from previous Codex and Claude sessions.
- Review the Android application, Python backend, SQLite persistence, Docker deployment, provider integrations, GitHub integration, and Pi-side provider services.
- Review existing project orchestration, approval policies, scheduling, task recovery, provider failover, context engineering, model selection, usage tracking, and repository access.
- Review the Pegs and Jokers project as a real-world case study of AgentRelay's shortcomings.
- Identify existing functionality that should be retained rather than unnecessarily rewritten.
- Distinguish architectural flaws from implementation bugs, provider limitations, configuration problems, and user-interface shortcomings.

Do not assume existing documentation accurately describes the implementation. Verify claims against source code.

Do not modify my deployed Pi, live projects, credentials, or production resources without explicit approval.

## 3. Investigate observed failures

AgentRelay has repeatedly encountered problems including:

- Agents consuming considerable time and quota without producing meaningful functional improvements.
- Documentation-only changes being counted as completed implementation.
- Workers lacking sufficient repository context to implement even straightforward features.
- Repository file restrictions causing entire development tasks to fail.
- Agents repeatedly attempting failed tasks without changing their approach.
- Owner feedback being starved behind previously failed or approved tasks.
- Projects becoming blocked by repository base changes, CI workflow changes, interrupted operations, or GitHub API errors.
- Stale approval requests preventing newly submitted priorities from being addressed.
- Unnecessary manager turns and redundant task generation.
- Model defaults selecting expensive models when cheaper models would have been sufficient.
- Provider failover requiring excessive manual intervention.
- Limited agent concurrency and coordination.
- Misleading distinctions between agent activity, CI success, project completion, and actual functional success.
- Difficulty recovering existing projects after backend upgrades.
- Excessive complexity in deploying subsequent AgentRelay updates.

Investigate the systemic causes of these issues.

Examine how many provider turns, context retrieval operations, retries, GitHub operations, and CI runs are required to complete meaningful development work.

Determine whether the architecture is forcing capable coding agents to operate in artificially constrained or inefficient ways.

## 4. Research existing open-source technologies

Conduct a serious technical evaluation of the following projects.

Review actual repositories, relevant implementation files, technical documentation, licensing, release histories, dependencies, resource requirements, and compatibility.

Do not rely solely on README marketing claims, GitHub star counts, or third-party articles.

You are encouraged to discover additional relevant projects if they offer a better technical solution.

### A. Agent orchestration and native execution

Investigate:

- https://github.com/OrchestratorInc/agent-orchestrator
- https://github.com/openai/symphony
- https://github.com/BloopAI/vibe-kanban
- https://github.com/Yeachan-Heo/oh-my-claudecode
- https://github.com/agentclientprotocol/agent-client-protocol
- https://github.com/agentclientprotocol/codex-acp
- https://github.com/agentclientprotocol/claude-agent-acp
- https://github.com/foryourhealth111-pixel/Vibe-Skills

Evaluate their approaches to:

- Native coding agent execution.
- Standardized provider communication.
- Persistent agent sessions.
- Isolated Git worktrees.
- Lifecycle management.
- Parallel task execution.
- Agent delegation.
- Worker recovery.
- Event streaming.
- Provider health monitoring.
- Pull request automation.
- Context transfer.
- Agent permissions.
- Model and reasoning-effort configuration.
- Agent observability.
- Session cancellation and interruption.

Particularly investigate whether Agent Client Protocol could provide a unified provider adapter layer for AgentRelay.

Investigate whether Agent Orchestrator or Symphony could supply mature execution and scheduling functionality instead of AgentRelay independently recreating equivalent systems.

Determine which existing AgentRelay components these technologies would replace, complement, or render unnecessary.

Do not introduce competing orchestration engines that independently control the same tasks or agent sessions.

### B. Token efficiency and resource optimization

Investigate:

- https://github.com/rtk-ai/rtk
- https://github.com/microsoft/TokenEconomizer
- https://github.com/juliusbrussee/caveman

Evaluate:

- Terminal output compression.
- Context reduction.
- Prompt compression.
- Redundant tool-output elimination.
- Preservation of critical compiler and test diagnostics.
- Session-level resource optimization.
- Reasoning and output token reduction.
- Compatibility with subscription-authenticated provider sessions.
- Any dependency on paid APIs.
- Additional model calls introduced by the optimization itself.
- Integration complexity.
- ARM64 compatibility.
- Current licensing and redistribution restrictions.

Distinguish between reducing tool-output tokens, total model tokens, API inference costs, and actual subscription quota consumption.

Do not assume advertised token-reduction percentages will translate directly into equivalent subscription savings.

Evaluate RTK's available licensing variants before recommending a distributable dependency.

Avoid compression methods that degrade correctness or remove information needed to diagnose failures.

### C. Context engineering, repository intelligence and persistent memory

Investigate:

- https://github.com/zilliztech/claude-context
- https://github.com/coleam00/context-engineering-intro
- https://github.com/withkynam/vibecode-pro-max-kit
- https://github.com/thedotmack/claude-mem
- https://github.com/github/spec-kit
- Graphify.
- Codebase Memory MCP.
- Other mature, locally executable repository indexing and codebase graph tools.

Verify the official repositories for projects whose exact URL is not provided before evaluating them.

Evaluate:

- Semantic code search.
- Abstract syntax tree indexing.
- Dependency graphs.
- Symbol resolution.
- Cross-file relationships.
- Incremental indexing.
- Repository-wide context retrieval.
- Persistent project knowledge.
- Cross-session memory.
- Context compaction.
- Agent-specific memories.
- Decision history.
- Specification-driven development.
- File selection based on actual code relationships.
- Local embeddings.
- SQLite-based indexes.
- Resource requirements and suitability for a Raspberry Pi 5.

Prefer local-first solutions that work without external embedding subscriptions or mandatory hosted vector databases.

Assess whether deterministic code indexing, existing search tools, and native coding-agent capabilities are sufficient before introducing semantic indexing infrastructure.

Avoid storing multiple redundant representations of the same project unless there is a demonstrated benefit.

### D. Reusable skills and development workflows

Investigate:

- https://github.com/anthropics/skills
- https://github.com/shanraisshan/claude-code-best-practice
- Relevant Codex skills.
- Relevant open-source agent skill libraries.
- Specification-driven development frameworks.
- Automated testing and security review skills.

Determine how AgentRelay could support:

- Reusable SKILL.md-compatible workflows.
- Project-specific instructions.
- Organization-specific instructions.
- Language and framework-specific skills.
- Automated skill selection.
- Skills associated with roles.
- Skills associated with task categories.
- Version-controlled skill libraries.
- User-created skills.
- Safe installation and review of third-party skills.
- Provider-independent skill distribution where technically possible.

Do not impose large instruction files on every agent turn. Skills should be loaded selectively when relevant.

Third-party instructions must not override owner approvals, security policies, or project authorization boundaries.

### E. Guardrails, sandboxing, and MCP

Investigate:

- https://github.com/PV-Bhat/vibe-check-mcp-server
- https://vibekit.org/
- https://github.com/perplexityai/bumblebee
- https://github.com/modelcontextprotocol/servers
- https://github.com/mendableai/firecrawl
- Other mature local sandboxing, policy enforcement, dependency auditing, and observability technologies.

Evaluate:

- Sandboxed agent execution.
- Filesystem isolation.
- Credential isolation.
- Network restrictions.
- Prompt-injection risks.
- MCP server permissions.
- Secret redaction.
- Auditing of third-party agent tools.
- Detection of repetitive or unproductive reasoning.
- Execution policy enforcement.
- Resource limitations.
- Safe remote execution.

Do not rely on an AI supervisor as the sole security control. Approval requirements, execution restrictions, and permissions should be enforced deterministically outside the model.

Do not introduce additional supervisor model calls unless there is demonstrable value.

## 5. Produce an integration decision matrix

For every evaluated technology, document:

- Repository and verified source links.
- Current purpose and capabilities.
- Relevant implementation details.
- License and redistribution considerations.
- Maintenance status.
- Dependencies.
- ARM64 and x86-64 compatibility.
- CPU, RAM, storage, and network requirements.
- Authentication requirements.
- Subscription compatibility.
- Mandatory or optional API expenses.
- Security and supply-chain risks.
- Overlap with AgentRelay.
- Expected benefits.
- Integration complexity.
- Long-term maintenance burden.
- Recommended integration approach.

Classify each candidate as:

1. Adopt as a core dependency.
2. Integrate as an optional adapter.
3. Use as an architectural reference.
4. Extract specific patterns or components in accordance with its license.
5. Defer until a measurable need exists.
6. Reject as unnecessary, incompatible, insecure, or redundant.

Rank recommendations by expected impact relative to integration and maintenance cost.

The objective is not to incorporate every listed project. It is to create the smallest coherent architecture capable of fulfilling AgentRelay's intended purpose.

## 6. Prioritize native coding agent execution

A primary area of concern is that AgentRelay may currently be using advanced coding agents as constrained text-generation endpoints instead of allowing them to function as actual coding agents.

Investigate replacing or supplementing the relay-edit architecture with properly isolated native execution.

Agents should, when authorized, be capable of:

- Accessing a complete repository checkout.
- Exploring files and directories independently.
- Searching source code.
- Understanding cross-file dependencies.
- Editing multiple files.
- Creating new source files and assets.
- Running appropriate build commands.
- Running tests.
- Inspecting actual compiler failures.
- Iterating on fixes locally.
- Inspecting Git changes.
- Producing commits and branches.
- Submitting work for review through controlled GitHub operations.

Explore isolated checkouts, Git worktrees, provider-native execution environments, and standard provider protocols.

Investigate support for both locally executed subscription-authenticated agents and provider-hosted cloud execution.

Do not assume provider authentication mechanisms or undocumented capabilities are supported. Verify official documentation and actual CLI behavior.

Preserve relay-edit functionality as a compatibility option where it remains useful, rather than requiring it to carry every development workflow.

### Execution security requirements

Native execution must not imply unrestricted access to the Pi or other infrastructure.

Define:

- Project-specific execution environments.
- Workspace isolation.
- Per-agent filesystem access.
- Controlled network access.
- CPU, RAM, storage, and execution-time budgets.
- Separation of provider authentication from project credentials.
- Secret injection through trusted mechanisms.
- Prohibited operations.
- Approval-required operations.
- Artifact collection.
- Cleanup and recovery procedures.

Coding agents must not gain access to AgentRelay's owner key, release-signing secrets, infrastructure credentials, or unrelated project data simply because native execution has been enabled.

## 7. Improve agent orchestration

Develop a provider-independent architecture capable of coordinating multiple projects and agents reliably.

Support roles including:

- Project manager.
- Architect.
- Developer.
- Frontend specialist.
- Backend specialist.
- Security reviewer.
- Tester.
- Troubleshooter.
- Documentation specialist.
- Custom user-defined roles.

Do not permanently assign Claude to backend work or Codex to frontend work. Provider selection should depend on the task, model capability, available quota, user preferences, and observed performance.

Investigate:

- Multiple concurrent agents within a project.
- Multiple concurrent projects.
- Task dependency graphs.
- Capability-based task assignment.
- Agent-specific task ownership.
- File ownership and conflict avoidance.
- Independent worktrees.
- Controlled branch integration.
- Agent-to-agent handoff.
- Delegation.
- Review workflows.
- Provider-aware concurrency limits.
- Fair scheduling between projects.
- Persistent execution state.
- Recovery after process or host interruption.

Parallel execution must provide actual development value. Do not create multiple agents merely to display a visually impressive agent tree.

Use deterministic scheduling for straightforward sequencing, dependency resolution, waiting, and resource management rather than paying for model calls that repeat decisions already represented in project state.

## 8. Improve model selection and quota management

Develop configurable model routing and effort selection based on:

- Task complexity.
- Agent role.
- Required capabilities.
- Risk level.
- Existing context.
- Provider availability.
- Remaining quota.
- Historical task success.
- Historical resource consumption.
- Owner preferences.

An initial illustrative Codex routing policy could be:

- Project manager: GPT-6.2 Sol Medium.
- Architecture: GPT-6.3 Astra Medium, escalating to High.
- Routine implementation: GPT-6.2 Sol Medium.
- Complex implementation: GPT-6.3 Astra Medium.
- Troubleshooting: GPT-6.2 Sol Medium, escalating when warranted.
- Security and critical architectural review: GPT-6.3 Astra High.
- Documentation: GPT-6.2 Sol Low or Medium.
- Context summarization: economical models where quality permits.

These are examples, not permanent hardcoded model assignments.

Support equivalent Claude configurations and future providers.

Discover available models dynamically where officially supported.

Distinguish among:

- Requested model.
- Effective model configuration.
- Provider-confirmed model.
- Requested reasoning effort.
- Supported reasoning effort.
- Actually applied reasoning effort.

Do not claim that a provider honored a model or effort setting unless there is supporting evidence.

Implement or improve:

- Global resource budgets.
- Project-specific budgets.
- Provider-specific budgets.
- Per-role budgets.
- Per-task budgets where useful.
- Quota reset awareness.
- Provider usage monitoring.
- Model escalation.
- Model de-escalation.
- Automatic provider failover under approved policies.
- User-configurable fallback behavior.

Escalation should consider the nature of the failure rather than merely the number of failed attempts.

For example:

- Missing repository context should trigger context retrieval.
- A compilation error should trigger targeted diagnostics.
- An invalid response format should trigger protocol correction.
- Repeated identical failures should trigger replanning.
- A fundamental architectural conflict may warrant a stronger model.
- A provider quota limit should trigger an approved provider transfer.
- A credential or authorization failure should trigger a clear owner action.

Prevent infinite retries, failover oscillation, redundant model turns, and uncontrolled escalation.

## 9. Improve intelligent context management

The objective is to provide agents with sufficient relevant knowledge without repeatedly sending the entire repository or conversation history.

Investigate a layered context architecture containing:

1. Global owner preferences.
2. Organization-level engineering standards.
3. Project specifications.
4. Repository instructions.
5. Architecture and design decisions.
6. Relevant skills.
7. Current task requirements.
8. Relevant source code and dependencies.
9. Recent implementation history.
10. Relevant failure history.
11. Acceptance criteria and validation evidence.

Preserve complete owner requirements and long-form development prompts.

Do not silently truncate requirements or acceptance criteria.

When compression is necessary:

- Preserve the original authoritative text.
- Record what was summarized.
- Retain references to the original material.
- Allow agents to retrieve omitted details when needed.
- Preserve constraints, decisions, dependencies, and acceptance criteria.

Avoid repeating static project instructions unnecessarily on every turn when provider-supported persistent sessions or caching can safely preserve them.

Investigate incremental repository indexing and cache invalidation based on Git commits.

Ensure project memory remains portable across providers and survives AgentRelay restarts.

Distinguish between factual project state, agent-generated summaries, unresolved hypotheses, and owner-approved decisions.

## 10. Improve task planning and feedback

AgentRelay must allow me to change project direction naturally without fighting its scheduler.

Implement or improve:

- Live project-manager conversation.
- Requirements interviews.
- Editable project specifications.
- Prioritized backlog.
- Dependency-aware task scheduling.
- Task editing.
- Task reordering.
- Task splitting.
- Task reassignment.
- Deferring tasks.
- Cancelling obsolete tasks.
- Reopening completed tasks.
- Explicitly superseding outdated objectives.
- Immediate versus next-safe-checkpoint owner feedback.

When I provide new feedback, the application should differentiate between:

- Guidance for the current task.
- A new high-priority task.
- A change in project direction.
- A change in requirements.
- A request to investigate an existing failure.
- A request to revise the roadmap.

New feedback should not silently create duplicate tasks or become trapped behind obsolete approval requests.

When existing approvals conflict with new feedback, make the conflict visible and allow me to supersede or defer the pending task.

Do not require me to understand internal task-state transitions simply to redirect development.

## 11. Implement meaningful acceptance criteria

Passing CI is not equivalent to delivering a functioning application.

Introduce a clearer distinction between:

- Task assigned.
- Agent working.
- Implementation generated.
- Code committed.
- Tests passed.
- Artifact generated.
- Functional behavior verified.
- Owner acceptance pending.
- Task complete.

For implementation tasks, documentation-only changes must not ordinarily qualify as successful delivery.

For Android projects, investigate:

- APK compilation.
- Installation verification.
- Application launch verification.
- Emulator testing.
- UI instrumentation tests.
- Screenshot generation.
- Visual regression checks.
- Functional interaction testing.
- Crash detection.

For web projects, investigate:

- Successful production builds.
- Temporary preview environments.
- Browser testing.
- Visual screenshots.
- Interaction tests.
- Console error checks.
- Responsive layout validation.

For infrastructure projects, investigate:

- Configuration validation.
- Service health.
- Connectivity checks.
- Deployment verification.
- Rollback verification.

Maintain evidence tied to the exact source commit, task, build, and artifact.

Do not create false confidence through green checks that validate only compilation.

Allow projects to choose appropriate levels of verification based on whether they are rapid prototypes, balanced development initiatives, or production systems.

## 12. Use Pegs and Jokers as a case study

Review the actual development history of the Pegs and Jokers project where repository access permits.

Investigate:

- Why relatively capable models took substantial time to deliver a basic playable application.
- Why some tasks produced documentation instead of implementation.
- Whether insufficient repository access caused avoidable failures.
- Whether model turns repeated context retrieval or earlier mistakes.
- Whether task decomposition was too granular.
- Whether unnecessary GitHub and CI cycles reduced throughput.
- Whether owner feedback was processed effectively.
- Whether existing tasks continued after project priorities changed.
- Whether stronger native agent execution could have produced equivalent functionality more efficiently.

Use actual commits, pull requests, task histories, and usage records where available.

Do not invent telemetry or claim information that is unavailable.

Use the findings to develop a repeatable pilot for comparing the existing execution architecture against proposed improvements.

Do not modify Pegs and Jokers itself as part of this audit without separate authorization.

## 13. Improve observability and the Android command center

The Android interface should remain a primary means of controlling and monitoring AgentRelay.

Retain and improve the current modern visual direction.

Ensure I can easily understand:

- Which projects are running.
- Which agents exist.
- Which provider and model each agent uses.
- Which reasoning effort is requested and supported.
- Which task each agent owns.
- What each agent is currently doing.
- Whether an agent has delegated work.
- Why an agent is waiting.
- What approval is needed.
- How long each operation has been running.
- How many tokens and turns have been consumed.
- Whether resource usage is recorded, estimated, or unavailable.
- Whether work has produced meaningful implementation.
- Which files, commits, branches, and pull requests resulted.
- Which build is the latest verified artifact.
- Which failures require my intervention.

Improve:

- Interactive agent tree and network.
- Task board.
- Timeline.
- Approval inbox.
- Live project-manager chat.
- Project activity feed.
- Resource dashboard.
- Build and preview management.
- Project settings.
- Provider configuration.
- Connection management.
- Infrastructure health.

Avoid misleading animations, invented agent statuses, stale approval indicators, and success messages shown before backend confirmation.

Use actual backend events and authoritative project state.

Provide useful controls for inspecting, redirecting, retrying, pausing, and approving work without overwhelming the user.

## 14. Improve reliability and recovery comprehensively

Audit the entire project lifecycle and state machine.

Review:

- Database transactions.
- Process interruption.
- Backend restart.
- Provider timeout.
- Network failure.
- GitHub API errors.
- Concurrent operations.
- Stale operation leases.
- Duplicate requests.
- Duplicate commits.
- Duplicate pull requests.
- Interrupted merges.
- CI delays.
- Stale branch references.
- Workflow changes.
- Approval expiration or supersession.
- Partial task completion.
- Failed upgrades.
- Provider failover.

Implement appropriate techniques such as:

- Idempotent operations.
- Durable checkpoints.
- Operation identifiers.
- Explicit state transitions.
- Bounded retries.
- Exponential backoff.
- Failure classification.
- Circuit breakers.
- Safe cancellation.
- Recovery reconciliation.
- Transactional persistence.

When repository state changes after task authorization, distinguish benign changes that can be safely revalidated from changes requiring fresh owner approval.

Do not bypass provenance, workflow-integrity, or security checks simply to make a blocked project continue.

Recover automatically where safety permits.

When owner intervention is necessary, explain precisely:

- What happened.
- Why it happened.
- What AgentRelay has already attempted.
- What information or decision is needed.
- What each available recovery action will do.

Preserve project history, completed work, outstanding feedback, active branches, agent sessions, and usage records during upgrades and recovery.

## 15. Design for connected environments

AgentRelay should eventually support development and operations beyond GitHub-hosted repositories.

Maintain an extensible architecture capable of supporting:

- Local filesystems.
- SSH servers.
- SFTP servers.
- Docker hosts.
- Virtual private servers.
- Web hosting environments.
- Cloudflare services.
- Databases.
- Custom APIs.
- Other self-hosted infrastructure.

Design a clear separation between:

- AgentRelay's control plane.
- Provider adapters.
- Execution environments.
- Connected infrastructure.
- Project workspaces.
- Credential management.
- Artifact storage.
- Monitoring.

Investigate how future execution nodes could be registered, authenticated, monitored, and assigned work.

Support infrastructure health information such as CPU utilization, memory, disk space, service health, connectivity, and execution capacity.

Integrate with existing secrets managers where practical, including Vaultwarden-compatible workflows where appropriate.

Use project-specific and environment-specific permissions.

Production deployment and infrastructure administration must remain approval-controlled by default.

Do not introduce Kubernetes at this stage. Docker Compose and straightforward Linux-based deployment are sufficient for my current environment.

Do not prematurely build every connected environment adapter. Establish sensible interfaces and a practical roadmap.

## 16. Prepare for public open-source distribution

AgentRelay is intended to become a platform other people can install and use, not merely a tool configured around my personal homelab.

My current environment includes:

- Raspberry Pi 5 with 16 GB RAM.
- Ubuntu Server.
- Docker Compose.
- Tailscale.
- Caddy.
- GitHub.
- Claude Code subscription authentication.
- Codex subscription authentication.
- Android client.

However, future users should not be required to replicate this environment.

Evaluate installation and configuration on:

- Raspberry Pi and other ARM64 equipment.
- x86-64 Linux hosts.
- Desktop Linux systems.
- Conventional VPS infrastructure.
- Docker hosts.
- Reverse-proxy environments.
- Private network environments.
- Optional public HTTPS endpoints with appropriate access controls.

Identify and eliminate unnecessary assumptions about:

- Hostnames.
- Hardware.
- Operating systems.
- Filesystem paths.
- Docker project names.
- GitHub usernames.
- Repository names.
- DNS providers.
- Reverse proxies.
- Tailscale.
- Authentication methods.
- Available provider CLIs.

Make settings discoverable, validated, and editable through appropriate interfaces.

Develop a clear first-run onboarding experience.

Preserve secure defaults.

Do not require users to manually execute lengthy troubleshooting commands for routine configuration.

Document licensing obligations and dependency attribution.

Create or update `docs/future_public_optimization.md` with a consolidated public-distribution readiness assessment.

## 17. Preserve and improve self-development and updates

AgentRelay should eventually be capable of developing itself through a dedicated self-development workspace.

Preserve the previously established preferences:

- Permanent Android release signing.
- Stable Android application identity.
- Monotonically increasing version codes.
- In-place Android updates.
- GitHub Releases as the release artifact source.
- In-app update notifications with user-controlled installation.
- Explicit owner approval for backend releases.
- Automatic backend rollback after failed updates.
- Pausing active projects before upgrades.
- Resuming previously active projects after successful upgrades.
- Preserving application settings and credentials.
- No requirement for a separate preview installation.
- Suggested improvements requiring owner approval.
- A dedicated self-development workspace with diagnostics and release management.

Do not expose release-signing secrets to development agents.

Do not weaken the signing approval boundary simply to make updates easier.

Investigate safe separation between the running AgentRelay control plane and a trusted upgrade mechanism.

AgentRelay must not be able to accidentally destroy its own deployment, invalidate its authentication, or lose access to its persistent database while attempting to improve itself.

Make the release and installation process practical from my Android phone.

Do not require me to repeatedly delete and reinstall the Android application.

## 18. Establish measurable performance benchmarks

Before major implementation, establish an available baseline using existing telemetry and representative workloads.

Evaluate:

- Time to first meaningful implementation.
- Time to first functioning build.
- Successful task completion rate.
- Functional acceptance rate.
- Provider turns per successful task.
- Input and output token usage.
- Cached tokens where reported.
- Actual subscription quota consumption where observable.
- Context retrieval rounds.
- Retry count.
- Failed attempts.
- Manager turns.
- CI runs.
- Time waiting for CI.
- Time waiting for approval.
- Time blocked by errors.
- Human intervention count.
- CPU utilization.
- RAM utilization.
- Storage consumption.
- Agent concurrency.
- Recovery success rate.

Develop reproducible benchmark tasks representing:

- A small new project.
- A bug fix in an existing repository.
- A cross-file feature implementation.
- An Android visual redesign.
- A CI failure requiring diagnosis.
- A provider interruption.
- A project restart and recovery.
- A provider failover.
- Concurrent development across multiple projects.

Compare proposed integrations with the existing baseline before claiming improvements.

Where feasible, compare relevant model configurations on the same tasks.

Do not confuse reduced tokens per turn with reduced total resources per successful task.

Do not exaggerate benchmark precision or invent missing data.

The primary success metric should be useful, verified development output relative to time, resource consumption, and human intervention.

## 19. Architectural priorities

Unless the audit demonstrates a better sequence, prioritize work in this order:

### Phase 0 — Audit and baseline

- Understand the existing implementation.
- Consolidate outstanding work.
- Investigate failures.
- Establish baseline performance.
- Evaluate open-source technologies.
- Identify architectural boundaries.
- Produce implementation recommendations.

### Phase 1 — Native provider execution

- Improve repository access.
- Introduce properly isolated execution environments.
- Enable native coding workflows where supported.
- Improve structured provider communication.
- Preserve existing provider authentication and compatibility.

### Phase 2 — Reliable orchestration

- Strengthen task state management.
- Improve scheduling and recovery.
- Improve feedback prioritization.
- Improve provider failover.
- Introduce controlled parallelism.
- Improve project and agent persistence.

### Phase 3 — Context intelligence

- Improve repository search and indexing.
- Improve relevant context retrieval.
- Establish persistent project knowledge.
- Improve provider handoff context.
- Eliminate unnecessary context duplication.

### Phase 4 — Token and resource optimization

- Evaluate and integrate selected compression technologies.
- Introduce economical model-routing policies.
- Reduce unnecessary manager and reviewer turns.
- Improve budgets and escalation policies.
- Benchmark actual improvements.

### Phase 5 — Skills and reusable workflows

- Introduce selective skill loading.
- Integrate approved skill libraries.
- Support reusable teams and development workflows.
- Improve specification-driven development.
- Introduce project-specific engineering conventions.

### Phase 6 — Validation and observability

- Improve functional acceptance tests.
- Improve artifact verification.
- Improve the Android command center.
- Introduce meaningful execution telemetry.
- Improve owner approval and feedback workflows.

### Phase 7 — Connected environments and public readiness

- Establish extensible connection interfaces.
- Improve remote execution architecture.
- Improve deployment portability.
- Improve onboarding.
- Improve installation documentation.
- Continue secure self-development and update infrastructure.

These phases may be revised based on documented findings and dependencies.

Do not implement a dependency simply because it appears in this roadmap.

## 20. Required documentation

Create or update the following documents, avoiding unnecessary duplication with existing documentation:

- `docs/integration-evaluation.md`
  Detailed evaluation of candidate open-source technologies.

- `docs/architecture-optimization.md`
  Current architecture, identified problems, proposed architecture, diagrams, boundaries, and rationale.

- `docs/implementation-roadmap.md`
  Prioritized implementation phases and milestones with dependencies and acceptance criteria.

- `docs/performance-benchmarks.md`
  Baseline measurements, benchmark design, results, and measurement limitations.

- `docs/future_public_optimization.md`
  Public distribution requirements, portability, configuration, onboarding, licensing, and deployment considerations.

- `docs/security-architecture.md`
  Execution boundaries, credentials, permissions, approvals, dependency risks, and threat model.

- `docs/model-routing.md`
  Model capabilities, effort support, routing policies, escalation, failover, and configuration.

- `HANDOFF.md`
  Current integration ownership, architecture decisions, progress, outstanding work, exact branches and commits, and instructions for subsequent agents.

Use existing documentation paths instead where they already serve equivalent purposes.

Include architecture diagrams where helpful, preferably version-controlled Mermaid diagrams.

Distinguish existing functionality, proposed functionality, implemented functionality, simulated verification, and live verification.

## 21. Handoffs and economical implementation

The initial architectural audit is intentionally being assigned to GPT-6.3 Astra Medium.

Subsequent implementation may be performed by GPT-6.2 Sol, Claude Sonnet, or other appropriate models.

Organize work so these agents do not need to repeat the entire architectural investigation.

For each implementation milestone, provide:

- Objective.
- Rationale.
- Relevant architectural decisions.
- Relevant source files.
- Dependencies.
- Required changes.
- Existing interfaces to preserve.
- Security considerations.
- Acceptance criteria.
- Required tests.
- Migration requirements.
- Rollback procedure.
- Recommended model capability.
- Expected complexity.

Identify work that genuinely warrants a frontier model and work that can be performed reliably by economical models.

Preserve enough knowledge in the repository for a fresh agent session to continue from a checkpoint.

Avoid repeatedly generating new strategic plans when a valid approved plan already exists.

## 22. Operational constraints

Throughout this initiative:

- Preserve existing projects and user data.
- Preserve provider sign-ins.
- Preserve Android signing compatibility.
- Preserve secure credential handling.
- Maintain subscription-first operation.
- Do not require mandatory paid APIs.
- Do not expose secrets in logs or documentation.
- Do not introduce unrestricted agent access to infrastructure.
- Do not weaken approval or provenance protections.
- Do not bypass failed CI.
- Do not force-push existing branches.
- Do not delete repositories or project data.
- Do not merge to main without approval.
- Do not deploy to my Pi without approval.
- Do not publish a signed release without approval.
- Do not introduce Kubernetes.
- Pin and review third-party dependencies.
- Preserve compatibility with existing installations or provide documented migrations.
- Maintain reasonable resource consumption on a Raspberry Pi 5 while allowing resource-intensive execution to be moved to other environments later.

Run relevant existing tests before and after implementation.

Add focused regression tests for corrected failures.

Use simulated providers where appropriate, but never present simulated tests as proof that live provider integrations work.

## 23. Immediate assignment

For this session, complete the architectural audit, repository research, integration evaluation, and phased implementation plan.

You are authorized to inspect repositories, perform read-only research, investigate source code, write planning documentation, and conduct safe non-production feasibility checks.

Do not immediately begin replacing the existing orchestration engine or installing every proposed dependency.

If small, isolated diagnostic improvements are necessary to support the investigation, keep them separate and document them.

Before concluding this session, present:

1. An executive summary of your findings.
2. An explanation of the primary architectural bottlenecks.
3. Your assessment of the Pegs and Jokers development inefficiencies.
4. A ranked list of recommended open-source integrations.
5. A list of technologies you recommend rejecting or deferring, with reasons.
6. A proposed target architecture.
7. A practical phased implementation roadmap.
8. Expected Raspberry Pi resource requirements.
9. Security and compatibility considerations.
10. A measurable benchmarking strategy.
11. Which implementation phases should use economical models and which warrant frontier models.
12. Decisions that genuinely require my approval.
13. The repository branch and commit containing your findings.
14. A concise copyable handoff prompt for the next implementation session.

Be decisive, evidence-driven, and pragmatic.

Challenge my assumptions if the research indicates a simpler or more effective solution.

The ultimate goal is not to create the most elaborate agent orchestration framework possible. It is to create a dependable development platform that produces meaningful, verified software improvements efficiently, remains easy to operate, and is extensible enough to become a useful public open-source project.
