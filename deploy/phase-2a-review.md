# Phase 2A review disposition

[Contract review](https://github.com/xStayCurious/agent-relay/pull/3#issuecomment-7665014071)
and [implementation review](https://github.com/xStayCurious/agent-relay/pull/5#issuecomment-7665014243)
refer to earlier heads. The updated heads need another independent review.

| Finding | Disposition |
| --- | --- |
| #3 B1, #5 L2 | Shared canonical v1 bytes bind the complete approved specification. Indexed SHA-256 content digest and published Git commit are distinct. Golden vector and tampering tests live with the contract. |
| #3 R1 | Shared definite-failure and uncertainty errors. A definite provider rejection records failed; an unknown outcome keeps its uncertainty. |
| #3 R2 | Typed read-only reconciliation distinguishes found, not observed, indeterminate and conflict. Only a validated reference advances the original attempt. |
| #3 R3 | Shared validation covers IDs, refs, safe paths, provider, transport metadata and digest. |
| #5 L1 | Separately authorized recovery records owner, time, evidence and reference. It abandons the old attempt and queues a new UUID on a distinct result branch. A lost response cannot trigger a new attempt on its own. |
| #5 L3 | Socket-activated role services use distinct Linux UIDs, private state, peer UID checks, process/filesystem restrictions and an executable hash pin. Wrong-peer denial is tested. Effective confinement of the installed Raspberry Pi service identities is open. |
| #5 L4 | Dependents stay blocked until the owner binds the protected branch tip and the server proves it contains every verified prerequisite head. That binding produces a new task digest. Preserve prerequisite SHAs or re-plan after a squash/rebase. |
| #5 L5 | A distinct owner key plus relay bearer protects plan decisions and sensitive operations. The phone shows project, full task text, ordering, allowed files and digest before approval. |
| #5 L6 | Role preflight requires private official file-mode ChatGPT auth, validates the pinned CLI binary and rejects external-token and API-key modes. Live acceptance remains open. |
| #5 L7 | Android handles submitted, unknown, blocked and failed, polls task snapshots, shows verified PRs, and saves request identity across recreation. Android Keystore protects saved credentials. |
| #5 L8 | Open live gates include CLI schema compatibility, Cloud turn duration, pinned GitHub behavior and App-identified checks on real disposable repositories. |
| #5 L9 | Require human review and a clean rerun of trusted CI. Check identity and SHA alone cannot establish that in-scope test changes preserve test coverage. |
| #6 contract compatibility | [Issue #2](https://github.com/xStayCurious/agent-relay/issues/2) assigns the update to Claude. The reviewed #6 head uses the v1 serializer and shared outcomes. The combined suite includes the publisher/adapter conformance test. |

## Deployment wiring review

| Finding | Disposition |
| --- | --- |
| Factory, registry, owner key | Explicit Compose modes use the packaged factory, with protected config and distinct file-mounted relay and owner keys. Missing inputs or invalid role activation prevent startup. |
| Pi sockets | Role-check uses UID/GID 10001 for the relay, fixed role UIDs, strict Unix socket ownership, an authenticated probe and a disabled-state check. Run the Pi verification before any live provider pilot. |
| GitHub evidence credential | Target reader is a scoped, expiring App token without write permissions. The dispatcher writer is separate and confined to the dispatch repository. See the mint/install procedure. |
| Approved text / Android approval | Shared validation rejects control and bidi formatting characters before plan approval and before dispatch. Pilot proposal generation also needs the owner key. |
| GitHub snapshot consistency | Dispatch and result readers recheck the security-relevant PR identity after reading evidence. Lazy GitHub mergeability changes are excluded. Known validation rejections can be definite; ambiguous failures remain uncertain. |
| Independent #6 review | At `afc524a`, 174 tests passed independently. A competing create-ref outcome can be falsely definite, and an inconsistent commit SHA can reconcile as FOUND. Both regressions are recorded on #6 and #2, under Claude ownership. The v1 shared-contract conformance itself passes. |

## Merge sequence

1. Review the updated Unicode contract in [#3](https://github.com/xStayCurious/agent-relay/pull/3), confirm its checks and obtain owner approval.
2. Resolve the independent findings in [#6](https://github.com/xStayCurious/agent-relay/pull/6). Rebase or retarget #6 after #3 enters main. Re-run the independent review on the revised head and obtain owner approval.
3. After #6 is included in main, retarget [#5](https://github.com/xStayCurious/agent-relay/pull/5) to main and update it from main so the Claude-owned commits disappear from the review diff. Run combined tests, Compose, and Android CI; obtain independent review of deployment changes and owner approval before merging #5.
4. Exercise the [mock-safe Pi simulation](raspberry-pi.md) and installed role-check separately. Qualify each live provider only after the documented App permissions, account, terms and effective Pi isolation gates and separate authorization.

## Owner API operations

Use the relay bearer plus `X-AgentRelay-Owner-Key` for these writes. Treat
both values as credentials. Send different values. Keep them out of logs and
shell history.

- Decide a draft with `POST /plans/{id}/approve/{digest}` or
  `POST /plans/{id}/reject/{digest}` after reading the full plan.
- Recover an unknown execution first with
  `POST /executions/{task}/{attempt_uuid}/reconcile` and inspect the existing
  Cloud thread or GitHub dispatch. If the old attempt can safely be abandoned,
  use `POST /executions/{task}/{attempt_uuid}/replace/{operation_uuid}` with
  `{"prompt":"<checks performed, links and the reason for replacement>"}`.
  Retain the operation UUID when reconnecting. An abandoned external job
  may still run, so leave its separate branch and PR out of integration.
- Verify a result with `POST /executions/{task}/{attempt_uuid}/verify/{pr_number}`.
  Once the prerequisite PRs are merged preserving commits, authorize a
  blocked task with `POST /tasks/{task}/base/{protected_tip_sha}/{operation_uuid}`.

## Physical milestone and first Codex preparation

At `a9f6405594175b95ce2b5757f7e606d759511437` the owner verified the Phase 2A
simulation on Pi 5 and Android over private Tailscale HTTPS, including the
separate approval key and verified simulated evidence. This does not clear
provider authorization or role isolation.

The existing merge sequence remains #3, corrected #6, then #5, with owner
approval. PR #6 is still held for the independently reproduced competing-ref
and commit/head SHA findings at `afc524a`. A separately authorized pinned
Codex-only pilot may proceed once its own security/provider gates pass, with
the dispatcher disabled. [PR #8](https://github.com/xStayCurious/agent-relay/pull/8)
is prototype-only and coordinated in [issue #7](https://github.com/xStayCurious/agent-relay/issues/7).
