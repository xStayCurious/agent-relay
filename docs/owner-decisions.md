# Owner direction and provenance

## Direct instructions

The [original initiative](owner-initiative.md) is the unedited owner brief received for issue #28. Its section 23 limited the audit session to audit, research, planning and safe feasibility checks. Sections 19 and 20 define proposed priorities and deliverables. Examples of models and candidate integrations are illustrative. The [original product baseline](../PRODUCT.md) remains intact.

The accompanying repository instructions require knowledge to stay in AgentRelay as version-controlled Markdown, reuse existing paths, use a concise provider-independent index, record significant decisions as ADRs, separate original requirements from recommendations and submit a review branch without merging to main. This paragraph summarizes those instructions.

| Question | Source sections |
|---|---|
| Who controls execution, feedback and approvals? | 6–11, 14, 22 |
| What counts as meaningful delivery? | 11–13, 18 |
| What must survive upgrades? | 14, 16–17, 22 |
| What belongs in a handoff? | 20–23 |

## Architecture approval and Phase 0

Source: owner message “AgentRelay — Architecture Approval and Phase 0 Implementation” accompanying [issue #30](https://github.com/xStayCurious/agent-relay/issues/30), following PR #29 at `6dd27356a4f4314797de92300d53187fbc42f186`.

The owner approved the direction of ADRs 0001–0004: one Projects scheduler, SQLite, modular Python, Kotlin Android, Docker Compose, incremental migration, provider-independent execution interfaces, repository-native knowledge and explicit functional acceptance. ADR implementation details remain subject to their evidence gates.

The owner authorized only PR #29 for merge into `feat/20-canonical-projects` after CI, scope and privacy review. Phase 0 is authorized for implementation and a separate review PR. Existing integration ownership remains in effect. The owner requires an isolated Claude Code milestone after the initial Codex pilot, with the existing tool restrictions intact until replacement isolation is verified. The first approved live comparison may use one exploratory pair. Further live runs require separate authorization. This decision authorizes simulation and planning for that pair. Live experiments, deployment, releases, game changes and other merges remain outside this approval.

## Phase 0 integration and Phase 1 preparation

The owner conditionally approved [PR #31](https://github.com/xStayCurious/agent-relay/pull/31) for the integration branch only and authorized the [offline Phase 1 rehearsal](https://github.com/xStayCurious/agent-relay/issues/32). Phase 0 has been integrated. Live repositories, credentials, permissions, provider turns, release, deployment and unrelated merges require separate authorization.

## Earlier direction reported in repository records

- [Issue #21](https://github.com/xStayCurious/agent-relay/issues/21) reports the shift to autonomous Projects alongside Direct chat.
- [Issue #25](https://github.com/xStayCurious/agent-relay/issues/25) records integration ownership for that assignment. Section 7 of the brief rejects permanent provider-to-role assignments.
- [Historical handoff](../HANDOFF.md#stabilization--pr-24--feat20-canonical-projects) records the owner's Pi verification. A successful upgrade does not authorize another one.

## Maintenance

Append new owner decisions with date, source, exact scope and any superseded entry. Keep original text unchanged. Record a sanitized citation if material is private. Treat unsupported recollections as open questions. The [ADRs](../DECISIONS.md) and [roadmap](roadmap.md) contain engineering judgments. Approval requires an explicit owner record identifying what was accepted.
