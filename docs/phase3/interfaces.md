# Phase 3 interface requirements

## Provider capability interface
A provider descriptor states what an adapter can do **before** any control is shown. Each operation returns either a result or `NotSupported(class, reason)` where `class` is `unsupported` or `unknown`. UI and routing read the descriptor; nothing probes by trying.

```python
class ProviderDescriptor(Protocol):
    kind: str                        # "codex_cloud", "claude_trigger", "claude_followup", "local_codex", ...
    def capabilities(self) -> CapabilityMatrix: ...          # static, with evidence class per cell

class ProviderOperations(Protocol):
    # All read-only unless marked. Each may raise NotSupported.
    async def auth_status(self, conn) -> AuthStatus
    async def discover_models(self, conn) -> ModelCatalog                   # discovered entries only
    async def discover_environments(self, conn) -> list[Environment]
    async def list_conversations(self, conn, query) -> Page[ConversationSummary]
    async def inspect_conversation(self, conn, ref) -> ConversationStatus   # no side effect
    async def open_url(self, ref) -> str | None
    # Writes. Gated, fenced, audited (Phase 2A rules).
    async def start(self, spec, requested: RequestedConfig) -> ExternalRef
    async def continue_conversation(self, ref, instruction, requested) -> Ack   # provider-side continuation only
    async def branch(self, ref) -> ExternalRef                                 # where supported
```

Rules: a `start` or `continue_conversation` is a Phase 2A dispatch (fence first, never retried on ambiguity). `inspect_conversation` must not send a message; where the only probe is a send (Claude follow-up) the descriptor says `inspect: unsupported` and staleness is learned from the send error taxonomy only. Operations never accept a credential argument.

## Differences the interface must absorb
| Axis | Codex Cloud | Claude trigger | Claude follow-up | Local session |
| --- | --- | --- | --- | --- |
| Starts new work | `exec --cloud` | PR opened | n/a | `exec` / `-p` |
| Continues | thread resume | **no** | queue a message | resume |
| Model per dispatch | creation only | **no**, pick a pre-configured executor | n/a | yes |
| Effort per dispatch | **no** | **no** | n/a | yes |
| Handle returned | thread UUID | PR number only | session ID given by owner | session ID |
| Status, cancel | interrupt while connected | none | none | process |
| Credential on relay | role login | none | role login (**gated**) | role login |

A **Claude executor slot** is an owner-configured scheduled task with fixed model and effort. The slot is selected per task by a head-branch prefix (one trigger filter per slot), so "choose Claude model per task" means "choose among declared slots". Slot facts are `owner_declared`, never provider-confirmed.

## Relay API additions (proposal, owner-gated like Phase 2A)
`GET /connections`, `POST /connections/{id}/refresh` (read-only discovery), `GET /connections/{id}/catalog`, `PUT /connections/{id}/models` (manual entries), `GET/POST/PUT/DELETE /profiles`, `POST /profiles/{id}/duplicate`, `GET/PUT /projects/{id}/defaults`, `GET/POST /conversations`, `POST /conversations/import` (parse and bind, no provider write), `POST /conversations/{id}/verify`, `POST /conversations/{id}/messages` (fenced follow-up), `PUT /plans/{id}/tasks/{task}/config` (per-task override, revalidated against policy, re-digested, re-approved). Every endpoint validates, never trusts provider text, and records owner actions in the existing audit table.

**The one contract change this needs.** Phase 2A binds the approved scope into `agentrelay.task-spec/1`. Model, effort, connection and conversation are not in those bytes, so an owner's approval would not bind them. Phase 3 needs a `/2` document (or an `execution` object) that includes the requested configuration. That is a change to Codex-owned `dispatch_contract.py`, relay approval and adapters, and is requested through the coordination issue, not made here.

## Android requirements
Sections: Chats, Projects, Agent profiles, Connections, Cloud conversations, Tasks, Approvals, Settings.
- The composer carries: mode, project, agent profile, provider and model, effort, conversation. Advanced controls (environment, permissions, timeout, fallback) sit behind one expander.
- A control the provider cannot honor is **shown disabled with the reason and its class** (`unsupported`, `unknown`), never hidden and never faked.
- Effort choices come from the selected model. Changing model re-validates effort. An unavailable model blocks sending and offers the owner an explicit choice; the app never swaps it.
- Each plan task exposes provider, model, effort, conversation and environment with the inherited source layer shown. Edits revalidate against policy before the Approve button enables.
- Requested and effective values are shown side by side on attempts, with `unconfirmed` or `mismatch` markers.
- Connection profiles hold no secret. Sign-in instructions point to the relay host or the provider's own site. Saved preferences go in the existing Android Keystore-backed store; selection state survives rotation and process death.
- All provider-originated text (model names, descriptions, conversation titles) is rendered as plain text with control and bidirectional characters stripped.
