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
| #6 contract compatibility | [Issue #2](https://github.com/xStayCurious/agent-relay/issues/2) assigns the update to Claude. The existing #6 head uses its previous serialization and local exceptions. The relay has a scoped REST client, immutable publisher and a credential-free two-provider simulation. The current #6 head is not part of that simulation. The conformance test in the integration suite runs when that module is present and intentionally fails with the pre-v1 adapter. |

## Merge sequence

1. Independently review the updated contract in [#3](https://github.com/xStayCurious/agent-relay/pull/3), re-run checks and obtain owner approval before merging it.
2. Claude updates only the three paths assigned in [#2](https://github.com/xStayCurious/agent-relay/issues/2), then retargets [#6](https://github.com/xStayCurious/agent-relay/pull/6) to current main. Retarget [#5](https://github.com/xStayCurious/agent-relay/pull/5) to current main once #3 is included. Test both updated adapter implementations together with the shared publisher in a temporary integration checkout. Obtain independent review on the updated #6 and owner approval before merging #6.
3. Update #5 from main so its CI includes the merged Claude adapter. Review the final combined diff independently, run the full simulation and Android checks, and obtain owner approval before merging #5. Keep the shipped service mock-only.
4. After the [mock-only Pi upgrade](raspberry-pi.md), verify the deployed server and current APK separately. A live disposable-repository pilot is a separate owner authorization after the documented terms, permissions, provider authentication and isolation checks.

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
