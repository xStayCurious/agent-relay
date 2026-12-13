# Phase 0 evidence and release gates

## Claude Code cloud scheduled tasks (formerly Routines)

**Candidate, gated.** The requested [scheduled tasks](https://code.claude.com/docs/en/routines), [Claude Code on the web](https://code.claude.com/docs/en/claude-code-on-the-web) and [legal and compliance](https://code.claude.com/docs/en/legal-and-compliance) pages returned a Cloud proxy 403 on 2026-12-13. The feature and issue/PR trigger documentation were identified by the project owner. Anthropic's [official changelog](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md) corroborates native GitHub triggers, new/draft PR runs, GitHub connection requirements, repository selection, org environment restrictions and concurrent cloud-session limits. Its reference to a trigger menu listing the task's repositories is evidence of multi-repo configuration in some form. It does not establish simultaneous checkout, read access to a separate private dispatch repo, or write and PR permission in a second private repo under the same scheduled session identity.

| Gate | Current evidence and remaining check |
| --- | --- |
| Account and setup | User configures the task under an eligible Claude account with Claude Code on the web and a connected GitHub integration. Verify plan eligibility, org admin settings, environment restrictions, GitHub installation and exact event/filter choices in the current docs and account UI. |
| Cross-repo access | Unverified. In a disposable account pilot select two private repos with explicit scopes. Confirm the event originates on the dispatch repo, the same session reads the approved commit there, and the session can branch and open a PR against a pinned SHA in the target without unauthorized writes elsewhere. Verify whether setup supports separate read and write scopes. |
| Limits | Changelog describes org concurrent cloud-session limits and startup retries. Per-account run frequency, concurrency, allowance, quotas, supported event types and behavior on missed/duplicate events require the current docs and account verification. Treat triggers as potentially repeated or missed. |
| Security | Require a private dispatch repo, immutable approved specs and a trusted claim before target writes. Verify that native GitHub integration permits enforcing this boundary independently of the model. Keep implementation disabled until proven. |
| Terms | The [independent review](https://github.com/xStayCurious/agent-relay/pull/1#issuecomment-7664205720) directly read Anthropic's restrictions on third-party intermediation and ordinary subscription use. Native user-configured triggers keep subscription credentials inside the provider, but do not by themselves establish that a third-party product can drive this workflow. Keep the permission gate open and get written clarification for the intended model. |

**Claude CLI headless creation is no-go.** Per Claude's directly sourced review of [headless mode](https://code.claude.com/docs/en/headless), `-p` with a new cloud description is rejected. Interactive `claude --cloud "description"` creates a session. Print-mode follow-up to an existing cloud ID queues the message and exits, JSON returns acknowledgement fields, and stream-json is unsupported there. The review found no documented CLI status, result retrieval or cancellation command for cloud jobs. Local auth on unmodified tools and long-lived `setup-token` CI seeding are different flows. Neither is needed on the relay for a native scheduled task. No terminal automation or credential handling.

## Codex CLI evidence

Verified official npm `@openai/codex@0.177.4` help on Linux AMD64. Pin that version for any gated pilot, capture the command, exit behavior and event shapes in contract tests before enabling, and requalify on upgrades.

- `codex exec --cloud --env <ENV_ID> "prompt"` is available. The [tagged implementation](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/exec/src/remote.rs) marks the protocol experimental, selects a saved environment, emits the thread ID and supports resume. Its validation rejects `--output-schema` in cloud mode.
- Local `codex exec --sandbox read-only --output-schema <FILE> --json "prompt"` is the candidate manager interface. Validate the result independently. [JSONL source](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/exec/src/exec_events.rs) defines thread.started, turn.*, item.* and error. [App server docs in tagged source](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/app-server/README.md) describe saved account state and account updates. Neither replaces orchestration state.
- [Tagged interrupt code](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/exec/src/lib.rs) attempts an interrupt for a connected turn. Verify cancellation end-to-end. Detached operation, stable remote status, follow-up semantics, exit codes, rebinding after reauth and process death remain live-test gates. Do not use old experimental `codex cloud status` against the new CLI flow.
- `codex login --help` exposes user device login and separate API-key/access-token stdin flows. The owner would use supported local user sign-in under the intended UID, subject to account and admin requirements. Exclude credential-seeding flows. Reject inherited `CODEX_API_KEY`, `OPENAI_API_KEY` and `CODEX_ACCESS_TOKEN` for the proposed subscription workflow. Test effective account, billing and expiry behavior. On expiry pause and reconcile outstanding work while the owner reauthenticates through the official CLI.
- Direct reads of the requested [noninteractive](https://learn.chatgpt.com/docs/non-interactive-mode), [auth](https://learn.chatgpt.com/docs/auth), [CLI](https://learn.chatgpt.com/docs/cli/reference), [app server](https://learn.chatgpt.com/docs/app-server) and [developer auth](https://developers.openai.com/codex/auth) pages failed with Cloud proxy 403. Help/source evidence does not confer permission to automate a subscription. Read current terms and obtain written clarification for the intended deployment. ARM64 sign-in and unattended operation remain unverified.

## Live acceptance criteria

After policy clearance and explicit authorization, use disposable repos. Verify account, limits, scope, claim enforcement on duplicate/public/edited/spoofed events, branch and result correlation, disconnect behavior, relative billing and cancellation. Ambiguous dispatch requires GitHub reconciliation or owner review before retry. Pause on quota and reauth. Block dependents until evidence is accepted. Do not fall back to paid inference. Keep both live adapters disabled until their gates pass.

## Phase 2A implementation evidence

Official package help for `@openai/codex@0.177.4` and the tagged remote and login
implementations were inspected without logging in. The remote CLI prints
`thread.started` before sending the initial turn, so a thread ID alone can only
establish a reference. There is no read-only status invocation in the adapter.
Use GitHub verification or owner inspection of the existing Cloud thread.
`codex exec --cloud --json resume <UUID> -` is an explicit follow-up, protected
in the relay by a caller-supplied operation UUID and write-ahead record.

Simulation tests exercise both Codex paths with a fake executable and assert
that relay, GitHub and API credentials are absent from its environment. Before
each operation the pinned CLI must report ChatGPT sign-in via `codex login status`.
The relay rejects API-key and bearer-token sign-in modes. The CLI
home and executable are trusted deployment inputs. Proving that model tools
cannot read login material or reach the relay requires OS confinement under the
actual service identities. Validate structured-output support and subscription
billing during the controlled pilot. Use supported official local sign-in on the
Pi only once the account, terms and isolation prerequisites are satisfied.
Neither process ran against a real account during Phase 2A. The default factory
continues to run the mock provider and does not enroll any account.

Claude's [final review](https://github.com/xStayCurious/agent-relay/pull/1#issuecomment-7664524619)
documents PR-only trigger filters, independent sessions per event, dropped
deliveries under caps, owner identity, GitHub App access scope and ruleset
bypass risks. There is no documented GitHub-trigger status/cancel interface.
The issue #2 pilot must verify cross-repo read and write scope, App bot
filtering, protected dispatch refs, trusted claims before writes, duplicate and
dropped events, and behavior on connection lapse. The CLI subscription path
and proposed Claude trigger each retain their independent terms and account gates.

The direct auth guide remained blocked in the review environment. The pinned
official v0.177.4 source verifies `codex login --device-auth`, permits the
file-auth configuration on Cloud mode, and requires
`--skip-git-repo-check` for isolated Cloud CLI working directories without a
checkout. The Cloud environment or resume UUID still selects the remote
target. The ARM64 asset name and SHA-256 were checked against the official
release metadata. None of this exercises an account or clears terms.
