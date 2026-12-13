# Phase 3 data model

Nine nouns that must never be merged into one record. Each answers a different question and has a different owner and lifetime.

| Noun | Answers | Lives where | Never holds |
| --- | --- | --- | --- |
| **Connection** | *Which authenticated provider account, in which role, on which relay?* | Relay database. Android keeps only a connection ID and the display name. | A credential of any kind |
| **Provider** | *What can this kind of backend do?* | Code (capability descriptor) | Account or user data |
| **Model** | *Which model identifier, with which effort levels?* | Catalog snapshot per connection, discovered or manual | Choice of who uses it |
| **Agent profile** | *How should this kind of worker behave?* | Relay database, owner-edited | Repository or account identifiers (it only constrains them) |
| **Execution environment** | *Which provider-side sandbox or executor slot?* | Per connection | Instructions |
| **Project** | *Which repositories, defaults and limits?* | Relay database | A conversation |
| **Conversation** | *Which provider-side thread, and what does AgentRelay know about it?* | Relay database (metadata only) | The transcript |
| **Task** | *What work was approved?* | Relay database, bound by the approved spec digest | A provider session |
| **Execution attempt** | *One dispatch of a task and what the provider confirmed.* | Relay database (Phase 2A attempt records) | Anything editable after dispatch |

A **chat** is the owner's message thread inside the app. It is not a provider conversation. A chat has a mode and a project and may *point at* a conversation.

## Relationships
```
Connection ──has──> Environment*          Connection ──has──> ModelCatalog (snapshot)
Project ──authorizes──> Repository*       Project ──defaults──> ConfigLayer
Chat ──mode, project──> (optional) Conversation
Conversation ──belongs to──> Connection, Project
Plan ──contains──> Task* ──requests──> RequestedConfig ──refs──> AgentProfile?, Connection, Model, Environment?, Conversation?
Task ──has──> ExecutionAttempt* ──records──> RequestedConfig (frozen) + EffectiveConfig (provider-confirmed)
OwnerPolicy ──constrains──> every selection, including automatic routing
```

## Entities
**Connection.** `id`, `display_name` (owner text), `provider`, `role` (`manager`, `worker`, `both`), `relay` (reference to the relay profile), `auth_method` (a label such as `device_login`; never a secret), `auth_status` (`not_configured`, `needs_login`, `verified`, `expired`, `unknown`), `identity` (discovered label or `null`), `environments`, `repositories` (numeric IDs authorized to **AgentRelay's own** Apps, not guessed from the provider), `defaults` (model, effort, permissions), `capabilities` (the matrix cells, each with its class), `last_connected_at`. Manager and worker are separate connections even for one provider.

**ModelCatalog.** Per connection: entries `{id, display_name, source: discovered|manual, efforts[], default_effort, availability: available|unavailable|unverified, seen_at}`. Display text from a provider is data, never trusted markup. A manual entry is labeled **manual** and starts **unverified**. Discovery can only mark entries `available` or `unavailable`; it never deletes manual entries.

**AgentProfile.** `id`, `name`, `description`, `enabled`, `provider` (`auto` or a provider), `model` (`auto` or an ID or a **model tier preference**), `effort`, `role`, `instructions` (persistent), `environment` (preference), `conversation_policy` (`new`, `continue_existing`, `ask`), `repository_scope` (numeric repository IDs or patterns), `permissions` (named set with a ceiling), `approval` (`owner_per_task`, `owner_per_plan`), `max_concurrency`, `timeout_seconds`, `fallback` (ordered list of explicit alternatives, each flagged `needs_confirmation`), `review_required`, `testing_required`. Profiles are templates the owner owns. Shipped examples (lead engineer, creative developer, independent security reviewer, architecture specialist, project manager, quick bug fixer) are ordinary copies, deletable and editable.

**Project.** `id`, `display_name`, `repositories` (numeric IDs), `defaults` (a ConfigLayer), `policy` (OwnerPolicy slice), `default_profile`.

**Conversation.** `id` (local UUID), `connection_id`, `project_id` or `unbound`, `provider`, `external_ref` (opaque ID or `null`), `origin` (`dispatched`, `imported`, `discovered`), `state` (below), `continuation` (`provider_resume`, `reconstructed`, `none`), `title` (local), `folder`, `tags`, `created_at`, `last_verified_at`. AgentRelay stores **metadata only**.

**Task and ExecutionAttempt.** As Phase 2A, plus a `RequestedConfig` on the task and a frozen copy plus an `EffectiveConfig` on each attempt. A replacement attempt may use different configuration only through the same audited owner action.

## Conversation states
`unverified` → (successful provider contact) `active`. `active` → `stale` (not contacted within the owner-set age) → `active` after a successful probe. `archived`, `expired`, `inaccessible`, `deleted` are set only from a **documented provider signal** or an owner action, never guessed. An imported conversation starts `unverified` and **unbound** to a project until the owner binds it. Selection rules: only `active` or `unverified` conversations may receive instructions; `unverified` shows a warning; every other state blocks sending and shows the reason.

## Configuration layers
Lowest to highest priority:

1. **Account default** (from the connection)
2. **Project default**
3. **Agent profile**
4. **Session override** (chat or conversation selection)
5. **Per-task override** (on the plan before approval)

Resolution is per field, so a task override of the model leaves the profile's effort in place. The result is a `RequestedConfig` that records **which layer supplied each field**. **Policy is not a layer.** The owner policy (allowed providers, models, efforts, repositories, permission ceiling, approval floor) filters the result afterwards and cannot be overridden by any layer or by automatic routing. A field outside policy is a hard error that names the layer that set it.

## Requested versus effective
`RequestedConfig` is what AgentRelay asked for. `EffectiveConfig` holds only what the **provider confirmed**: `{model, effort, environment, source, confirmed_at}` where `source` is `provider_response`, `owner_declared` (for example a Claude executor slot the owner described) or `none`. Each field is displayed as `confirmed`, `unconfirmed` or `mismatch`. If a provider silently changes a value (documented for Claude effort downgrade), the attempt records `mismatch` and the UI shows both values. Nothing is back-filled from the request.

## Modes
| Mode | Who picks provider, model, effort, session | Plan | Approval |
| --- | --- | --- | --- |
| **Automatic orchestration** | The manager, only within the owner policy and the profiles allowed for the project | Proposed and validated | Owner approves the plan (floor from policy) |
| **Manual orchestration** | Manager proposes. The owner overrides each task's provider, model, effort, conversation and environment | Proposed, edited, revalidated | Owner approves the **edited** plan |
| **Direct agent** | The owner, per message | None | Per profile and policy |
| **Existing conversation** | Fixed by the conversation (provider, connection, project). Model and effort changes only where the provider supports them. | None | Per profile and policy |

Switching mode keeps the chat and the project. It never creates a project. A switch clears any selection the new mode cannot honor and says so.

## Automatic routing rules
The router picks among **owner-allowed** candidates only: provider and connection verified, model available (not merely unverified unless the policy permits manual models), effort supported, repository inside scope, concurrency below the profile maximum. It never contacts an unavailable model and never substitutes one silently. A configured fallback may be used only if the profile lists it, and the use is recorded and shown; if policy requires confirmation, the task waits for the owner. If no candidate qualifies the result is an explicit refusal with the reasons per candidate. Routing output is **input to approval**, never a bypass of it.
