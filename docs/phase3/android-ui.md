# Phase 3 Android interface

Two kinds of images are in this PR and they are labeled differently on purpose.

- **Compose renders** (`screenshots/compose/`): the actual prototype screens in `phase3/android-prototype/ui`, rendered headlessly by CI with Compose Desktop. They are not an Android emulator capture and use a different font stack, so spacing differs slightly from a device.
- **Design mockups** (`screenshots/mockups/`): HTML renderings generated from the Python reference models (`phase3/python/render_mockups.py`). They show what the capability, catalog, policy and conversation rules do to each screen.

## Structure
Eight sections: **Chats, Projects, Agent profiles, Connections, Cloud conversations, Tasks, Approvals, Settings.** The bottom bar carries the four used every day (Chats, Projects, Tasks, Approvals) plus **More**, which opens the rest.

## The composer (Chats)
The first row is all that normal use needs: **mode**, then **project, agent profile, provider and model, effort**, plus the **conversation** in Existing mode. One **Advanced** expander holds environment, permissions and timeout.

| Mode | Model and effort controls | What blocks Send |
| --- | --- | --- |
| Automatic | Shown disabled: "chosen by the manager" | Nothing on the composer. Policy applies at plan validation. |
| Manual | Shown disabled: "per task, on the plan" | Nothing on the composer. Each task is edited on the plan. |
| Direct | Enabled only if the provider can honor them. Effort choices come from the selected model. | No connection, no model, unavailable or unknown model, unsupported effort, or an effort on a provider that cannot take one |
| Existing | Disabled: "inherited from the conversation" | No conversation, conversation bound to another project, unbound, or archived, expired, inaccessible, deleted or stale |

Rules, all implemented and tested in `phase3/android-prototype/core` (the Kotlin side) and `phase3/python` (the reference):
- **Switching mode keeps the chat and the project.** Selections the new mode cannot honor are cleared and listed in a notice.
- **Changing the model re-validates the effort.** The effort is cleared with a notice if the new model does not offer it. **The model is never changed for you.**
- **An unavailable model blocks sending** and lists the available alternatives for you to pick. Nothing is swapped.
- **A control the provider cannot honor is visible, disabled, and states the evidence class** (`unsupported`, `unknown`) and the reason, for example *"The cloud CLI passes no reasoning effort."*
- Requested and provider-confirmed values appear side by side on a sent message (`effective: unconfirmed`), never merged.

## Plan approval (Manual and Automatic)
Each task card shows connection, model, effort and session. The model label names **which layer set it** (account, project, profile, session or task). Rules:
- A task whose model is unavailable, unknown, or outside policy is marked **blocked** and **Approve plan stays disabled** until it is fixed.
- Effort on a provider that cannot take one is shown disabled with the reason.
- For Claude trigger tasks the model and effort come from an **owner-declared executor slot** and are labeled *owner-declared, not provider-confirmed*.
- Any override changes the plan digest, so approval must be repeated on the edited plan.

## Connections
A card per saved connection: display name, role (manager, worker, both), authentication status, identity if discoverable, last connection, and four feature chips (models, effort, follow-up, branch) each in its evidence class. A connection that is not verified says **sign-in happens on the relay host or the provider's site, never here**. The app has no field for a token, key or password. A test fails if a profile field name looks like a credential.

## Agent profiles
Create, edit, duplicate, disable and delete. Shipped examples (lead engineer, creative developer, independent security reviewer, architecture specialist, project manager, quick bug fixer) are ordinary copies with provider and model left on **auto**, so no model name is baked in. Each profile shows provider, model, permissions, approval requirement, concurrency and timeout.

## Cloud conversations
Import by identifier (Claude session ID or `claude.ai/code` URL; Codex thread UUID). Import records a reference only: the conversation starts **unverified** and **not bound to a project**. States shown: active, unverified, stale, archived, expired, inaccessible, deleted. Rename, folder and tags are local, and a conversation can never be moved to another project. An unbound conversation offers **Bind to a project first**, not Use. "Open in provider" appears only where the provider documents the URL (`claude.ai/code/<id>`). A conversation in another project cannot be selected.

## Persistence and security
- Connection references and preferences use the existing Android Keystore-backed store pattern from Phase 2A. This design adds no new secret.
- The Phase 2A recommendations carry over: require user authentication for the owner approval key, and render all provider-originated text (model names, titles) as plain text with control and bidirectional characters stripped. The reference models already sanitize it, and a test covers it.
- Selection state (mode, project, picks, plan digest) survives rotation and process death through saved state. Nothing is persisted that the relay does not already hold.

## Not in this prototype
Navigation, API calls, saving, editing forms and animation. The screens are static renderings of the state logic. The real screens replace `android/` after the Phase 2A merge and an ownership transfer (see the proposal).
