# Phase 0 evidence and gates

## Observed on Linux x86-64, 2026-12-12
Inspected official npm packages in a temporary directory without account login. Recheck versions and help on the Pi before use. Help documents syntax only.

| Tool and evidence | Supported surface | Still unknown |
| --- | --- | --- |
| @openai/codex 0.177.3, `codex exec --help` | `codex exec --cloud --env <ENV_ID> "prompt"` opens a cloud session in a saved environment. `--json` prints JSONL events. | Remote event types, stable thread identifier, task exit meaning, branch selection and streaming across disconnects |
| Same, `codex exec resume --help` | `codex exec resume <SESSION_ID> "follow-up"` accepts a UUID or name and exposes --cloud. | Remote resume behavior, local retention after reboot and account changes |
| Preinstalled 0.172.0-alpha.2 | Separate experimental `codex cloud exec --env <ENV_ID> [QUERY]` and status, list, diff, apply. No exec --cloud in help. | 0.177.3 rejects the cloud subcommand. Never assume old status works with new IDs. |
| @anthropic-ai/claude-code 2.1.346, `claude --help` | `claude --cloud "description"` creates a cloud session. Supply a session ID or claude.ai/code URL to attach. --environment selects a self-hosted pool, outside our target. | Whether noninteractive print and stream-json work with cloud, reliable ID capture, structured follow-ups and status |
| Both | No verified cloud cancellation command. Claude stop describes background sessions. | Killing the local client may leave remote work running. Require provider-confirmed termination before retry. |

## Manager and authentication
Proposed local manager turn via `codex exec --sandbox read-only --json "prompt"`. Verify thread creation event, store its UUID per owner and project, serialize turns and resume explicitly under enforced read-only policy. Never use --last across projects. Preserve CLI-owned local state privately on the same Pi. On missing history pause for approved reconstruction from task records.

The [Codex README](https://github.com/openai/codex#readme) lists Linux aarch64 and ChatGPT sign-in. `codex login --help` advertises --device-auth. Test device approval from the owner's phone. Claude's npm manifest includes linux-arm64. `claude auth login --help` lists --claudeai as default subscription and --console as API billing. `claude auth status` is listed. Verify supported headless sign-in and credential persistence without a desktop. On expiry pause the queue, let the owner repeat official login directly on the Pi, verify the account and reconcile existing jobs. No token transfer to Android or the relay.

## Permission gate (open)
Official package documentation and CLI help establish available flags. The [Claude package license](https://www.npmjs.com/package/@anthropic-ai/claude-code) reserves rights and refers to [legal and compliance](https://code.claude.com/docs/en/legal-and-compliance). The network proxy denied direct documentation and terms requests. No permission for unattended third-party subscription orchestration has been established. Apache 2.0 covers AgentRelay only. Distribute neither provider CLI nor credentials.

Before any live test review [OpenAI terms](https://openai.com/policies/terms-of-use/), [Codex auth](https://developers.openai.com/codex/auth), [noninteractive use](https://developers.openai.com/codex/noninteractive), [Claude CLI reference](https://code.claude.com/docs/en/cli-reference), [consumer](https://www.anthropic.com/legal/consumer-terms) and [commercial terms](https://www.anthropic.com/legal/commercial-terms) for the actual account. Record dated evidence on automation, third-party OAuth restrictions, plan eligibility, data processing, output retrieval and redistribution. Seek provider clarification if ambiguous. Keep each unsupported worker disabled even if a command happens to work. Never substitute an API key.

## Live acceptance plan
After clearance use a disposable private repo, one account at a time. Confirm Pi architecture, reauthentication, allowed environment and repository mapping. Submit a harmless change, record sanitized event shapes and IDs, detach, inspect authoritative status, attach, follow up, verify resulting branch and cancel a separate task. Check billing and quotas. Repeat through network loss and Pi restart before using Little Worlds.

For future dispatch persist a unique intent and attempt before submission. Save the external ID on acknowledgement. An ambiguous timeout or crash requires reconciliation or owner review, never blind resubmission. Block dependents until verified success. For confirmed pre-submit outages use capped exponential backoff with jitter. Pause on quota until reset, surface unavailable providers and require approval to reassign. Represent cancel requested separately from confirmed cancellation. No automatic redispatch after unknown outcomes.

## Codex source cross-check
Official release source for 0.177.3 provides stronger evidence than help alone. These are implementation observations, pending account tests.

- [JSONL definitions](https://github.com/openai/codex/blob/rust-v0.177.3/codex-rs/exec/src/exec_events.rs) specify thread.started with thread_id for resume, turn.started, item.started/updated/completed, turn.completed, turn.failed and error. Never infer success from a single item.
- [Cloud turn handling](https://github.com/openai/codex/blob/rust-v0.177.3/codex-rs/exec/src/remote.rs) selects a saved environment or tries to infer a project from the working directory for a new thread. Always require explicit mapping. It issues ThreadResume for an existing ID, prints the thread identity and listens for Ctrl+C.
- [Interrupt handling](https://github.com/openai/codex/blob/rust-v0.177.3/codex-rs/exec/src/lib.rs) attempts turn/interrupt with thread and task IDs for a connected cloud turn. The request can fail. This does not establish detached cancellation or confirm that remote changes stopped.
