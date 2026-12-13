# Architecture

Android Compose → Tailscale Serve HTTPS → loopback FastAPI → SQLite volume. The mock worker reads outstanding work from SQLite. One relay process owns execution. Short SQLite transactions atomically record requests, attempts and events. Recovery uses capped backoff and degraded health during database outages. A writable database and the same single-worker model are required for the private pilot.

## Manager and privilege boundaries

SQLite is authoritative for approved tasks, attempts, events, policy decisions and project summaries. Rebuild a compact project state packet for every manager turn. A resumed conversation is optional. Store provider session references separately by account, project and attempt, and discard them on expiry or mismatch. Feed the local official Codex CLI a sanitized task packet and a read-only checkout. Validate its schema-constrained proposal as untrusted data and require independent dispatcher authorization.

| Identity | Access |
| --- | --- |
| Relay | Runtime SQLite and phone-facing bearer. No provider home or target write credentials. |
| Manager | Private Codex login for its supported local CLI flow, curated context and read-only project snapshot. No SQLite writer, dispatcher files, policy edits, provider credential files or Docker socket. |
| Deterministic dispatcher | Approved-task interface and scoped GitHub application identity. Service code and policy installed root-owned. Maintains the repository allowlist and validates task specifications. |
| Codex Cloud adapter | Separate UID and private CLI home for the owner-approved official sign-in. Fixed, version-pinned invocation and sanitized environment. No manager home, relay key or GitHub dispatcher credential. |
| Claude scheduled task | User-configured Anthropic-hosted session under a separately scoped GitHub identity. No relay-side Claude credential. |

Use filesystem or namespace confinement to hide CLI state from model-executed tools even under the manager's UID. A read-only CLI sandbox and OS user separation alone do not hide that user's login. Prove effective denial of credential reads and policy writes using the actual deployed UIDs and subprocess confinement. Give the manager only a proposal channel. Deny it relay-network access, including the local listener, in a colocated deployment. Use a permissions-controlled Unix socket with a trusted proxy or a dedicated network namespace for the relay path after verifying the chosen Tailscale integration.

Checkouts come from an explicit server-side registry keyed by numeric GitHub repo ID. Resolve registered paths under a protected root, reject missing targets and symlink escapes, and keep parent directories immutable to workers to prevent check/use races. Project syntax validation does not authorize access.

## Proposed Claude scheduled-task dispatch

1. The dispatcher commits approved intents with immutable, signed specifications to a private dispatch repository. Limit event-producing write access and protect the specification ref. Configure the Claude task under the user's account for a narrow native GitHub event on that repository, subject to the documented configuration and account gates in FEASIBILITY.md.
2. A trigger can wake a session, including through replay or unrelated edits. Accept work only after independently validating the repo ID, authenticated dispatcher identity, exact commit, specification digest and signature. Ignore issue text. Require a trusted atomic claim on task ID and attempt ID before granting target write authority. A model instruction or a label cannot enforce this gate. Verification and credential scoping must live outside the prompt.
3. Give a claimed job access only to the approved target and branch. The session reads the specification and submits evidence through GitHub. If the hosted integration cannot enforce the claim before writes or cannot access both repos with acceptable scope, the design is blocked. A per-target private dispatch design is a separate option to evaluate.
4. Reconcile GitHub evidence into SQLite. Codex Cloud would use the official CLI for execution and the same GitHub result contract. Protect main, verify scope and required checks against the exact resulting commit, and require human review. Never accept provider output as authorization.
