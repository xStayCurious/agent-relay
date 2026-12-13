# Phase 3 proposal: configurable agents, models and cloud conversations

**Status:** proposal plus isolated prototypes. Nothing here changes Phase 2A files, enables live execution or touches a provider. Docs: [capability matrix](capabilities.md), [data model](data-model.md), [interfaces](interfaces.md), [Android UI](android-ui.md).

## Goal
AgentRelay becomes a customizable phone interface for AI coding agents, not only an automatic orchestrator. The owner chooses how much to delegate.

## Four execution modes (switchable without a new project)
1. **Automatic orchestration.** A manager selects providers, models, effort, agents and assignments **inside owner-defined constraints**.
2. **Manual orchestration.** The manager proposes. The owner overrides provider, model, effort, conversation and environment per task before approving.
3. **Direct agent.** The owner talks to one provider and model with no manager.
4. **Existing conversation.** The owner selects or imports a provider-side conversation and continues it.

## Principles
- **Honesty over convenience.** Unsupported or unknown capabilities are visible, labeled and disabled, never faked. A model is never replaced silently. Requested and provider-confirmed configuration are stored and shown separately.
- **No credentials on Android and none in profiles.** Sign-in stays in the provider's official flow on the relay host or the provider's site. No credential is ever a field, parameter or log line in this design.
- **Owner policy is a filter, not a layer.** No override, profile or router can exceed it or skip approval.
- **No hardcoded model catalog.** Discovered entries where a provider supports it, labeled manual entries otherwise.
- **No separately billed API.** Both providers stay on subscription-based official tools.
- **Only documented mechanisms.** No private endpoints, no browser-session scraping, no terminal automation, no credential interception.
- **Phase 2A first.** All of this is additive and gated behind the Phase 2A pilot.

## What research changed in the design (details in the [matrix](capabilities.md))
1. Codex Cloud via the CLI sets the model **at thread creation only** and sets **no effort**; resume requires a thread UUID.
2. Claude's GitHub-triggered sessions cannot take a model or effort per dispatch (they belong to the saved task), so "per-task model" becomes **choose among owner-declared executor slots**.
3. Claude follow-up (`claude -p … --cloud <id>`) is documented but needs a Claude login on the relay host. It is a **separate, gated** capability, not part of the trigger path, and gives no reply or transcript.
4. Neither provider lists cloud conversations non-interactively. **Import by ID** is the supported route, plus conversations AgentRelay dispatched itself (Codex returns a thread UUID; Claude trigger returns none, so the owner imports the session URL from the claude.ai run history).
5. Claude documents a **silent effort downgrade**; the relay must validate effort per model itself.
6. Codex model catalogs differ in their effort vocabulary per model; Claude lists levels per model in documentation only. **Both facts rule out fixed effort enums.**
7. Branching is unsupported for cloud conversations on both providers (documented for Claude, source-proven for Codex exec), so "new conversation seeded from the old one" is labeled **reconstructed**, not continued.

## What this PR contains
| Path | Purpose |
| --- | --- |
| `docs/phase3/*` | Proposal, matrix, data model, interfaces, UI design |
| `phase3/python/` | Mock capability, catalog, configuration-precedence, profile, routing, conversation and connection models with tests |
| `phase3/fixtures/` | Shared test vectors consumed by Python **and** Kotlin so both stay in agreement |
| `phase3/android-prototype/` | Pure-Kotlin state logic (tested locally) and Compose prototype screens (compiled and rendered by CI) |
| `.github/workflows/phase3.yml` | New workflow for the above. Does not edit `check.yml`. |

No Phase 2A path is modified. It imports nothing from `server/`.

## Ownership and shared files (requests for Codex, tracked in the coordination issue)
| Shared file or area | Needed change | Proposed owner |
| --- | --- | --- |
| `server/dispatch_contract.py`, `CONTRACTS.md` | Bind requested configuration into the approved spec (`task-spec/2`) | Codex |
| `server/main.py`, new `server/config_store.py` | Config, profile, conversation and per-task override endpoints and SQLite tables | Codex |
| `server/role_ipc.py`, `codex_cli.py` | Read-only discovery methods (`model/list`, thread inspection) in the isolated Codex role | Codex |
| `server/claude_trigger.py` | Executor-slot selection (branch prefix per slot) | Claude (already mine) |
| `android/` (`MainActivity.kt`, `ConnectionStore.kt`, navigation) | Real screens replacing the prototype | Transfer to Claude for Phase 3 UI, after Phase 2A merges |
| `.github/workflows/check.yml` | None. A separate workflow is added instead. | n/a |

## Dependency-ordered tasks
| ID | Task | Owner | Depends on | Notes |
| --- | --- | --- | --- | --- |
| P3-00 | Proposal, matrix, mock models, prototypes (this PR) | Claude | none | No shared files |
| P3-01 | Contract: requested configuration in the approved spec (`/2`) and per-task override rules | Codex | Phase 2A merged | Blocks everything that sets model or effort |
| P3-02 | Relay config store and read-only API for connections, profiles, projects, conversations | Codex | P3-01 | Metadata only, no credential columns |
| P3-03 | Precedence and policy resolver in the approval path | Codex (port of the reference in this PR) | P3-01 | Shared vectors in `phase3/fixtures` |
| P3-04 | Codex read-only discovery in the isolated role: catalog, thread inspection | Codex | P3-02, isolation proof on the Pi | Live-account gate |
| P3-05 | Claude executor slots, manual model entries, slot selection in the adapter | Claude | P3-01 | Owner creates one scheduled task per slot |
| P3-06 | Android Phase 3 screens wired to the API | Claude | P3-02, android ownership transfer | Replaces the prototype |
| P3-07 | Conversation import and verify, Codex resume | Codex | P3-02, P3-04 | Live-account gate |
| P3-08 | Claude follow-up role | Claude (design) and Codex (role) | Terms clearance, new isolated role | **Separate decision** |
| P3-09 | Agent profile routing in the manager prompt and router | Codex | P3-03 | Router never bypasses approval |
| P3-10 | Live pilot per capability, matrix updated to "live-account verified" | Owner | all above | One row at a time |

P3-00 can merge at any time. Everything else waits for the Phase 2A pilot to be accepted.

## Open questions for the owner
1. May a Claude login exist on the relay host in an isolated role for follow-ups (P3-08), or should Claude stay trigger-only?
2. Should manual (undiscovered) models be allowed in **automatic** orchestration, or only in manual and direct modes?
3. What approval floor applies to Direct agent messages: none, per message, or per profile?
4. How many Claude executor slots do you want to pre-create?

## Screenshots
Real Compose renders of the prototype (CI, Compose Desktop, headless). The first row is the composer in Direct mode and the same composer when the chosen model is unavailable; the second is plan approval, where a task with an unavailable model keeps **Approve plan** disabled.

| Direct composer | Unavailable model blocks Send | Plan approval |
| --- | --- | --- |
| ![](screenshots/compose/01-chat-direct.png) | ![](screenshots/compose/02-chat-direct-unavailable-model.png) | ![](screenshots/compose/05-plan-approval.png) |

| Automatic mode | Existing conversation, wrong project | Connections |
| --- | --- | --- |
| ![](screenshots/compose/03-chat-automatic.png) | ![](screenshots/compose/04-chat-existing-cross-project.png) | ![](screenshots/compose/06-connections.png) |

| Agent profiles | Cloud conversations | Navigation |
| --- | --- | --- |
| ![](screenshots/compose/07-agent-profiles.png) | ![](screenshots/compose/08-cloud-conversations.png) | ![](screenshots/compose/09-navigation.png) |

The same nine screens as HTML design mockups generated from the Python reference models are in `screenshots/mockups/`. Neither set is an Android emulator capture. See [android-ui.md](android-ui.md).

## Verification in this PR
```sh
cd phase3/python && python -m pytest -q                      # reference models
python -m agentrelay_config.export                          # regenerates fixtures/capabilities.json (CI fails on drift)
gradle -p phase3/android-prototype :core:test               # Kotlin logic against the same shared fixtures
gradle -p phase3/android-prototype :ui:renderScreens        # Compose Desktop renders (CI, needs Google Maven)
```
Coverage required by the brief, with the test that proves it:

| Requirement | Where |
| --- | --- |
| Unavailable models | `test_catalog_and_config.py` (vectors, discovery merge), `test_plans.py`, `test_modes_routing.py`, Kotlin `ComposerTest` |
| Unsupported effort levels | efforts vectors (Python and Kotlin), `test_plans.py` (provider cannot take effort), capability tests |
| Stale sessions | `test_conversations.py` (states, documented error classification, never "deleted" from "not found") |
| Invalid imports | `references.json` vectors, shared by Python and Kotlin |
| Cross-project selection | `test_conversations.py`, `test_plans.py`, Kotlin `ComposerTest` |
| Configuration precedence | `precedence.json` vectors, shared by Python and Kotlin |
| Automatic-routing restrictions | `test_modes_routing.py` (policy, manual models, fallback, concurrency, approval floor) |
| No credentials in profiles | `test_profiles_connections.py` |
| No live-account claim | `test_capabilities.py` fails if any row says live-account verified |
