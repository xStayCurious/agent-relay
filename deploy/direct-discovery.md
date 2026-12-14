# Direct discovery

AgentRelay's Cloud catalog lists session IDs already imported or observed by the
relay. You can still import an ID or URL directly. To find sessions outside this
catalog, use the official [Codex Cloud workspace](https://chatgpt.com/codex) or
[Claude Code](https://claude.ai/code), then copy the conversation link.

## Provider support checked

| Interface | Scope and behavior |
| --- | --- |
| Codex 0.177.4 `codex agents --cloud` | The official interactive Cloud browser. It has no documented machine-readable listing mode. |
| Codex 0.177.4 `codex app-server --stdio` | `thread/list` reads the role's local store, including titles, Git metadata and saved model when available. `currentAccountOnly` filters visibility. `thread/read` reads local metadata and can hydrate legacy history. For paginated history use `thread/turns/list` and `thread/items/list`. AgentRelay uses bounded item pages to return chat text. |
| Codex native Cloud client | The official interactive client internally supports Cloud `thread/list`, `thread/turns/list`, and `model/list`. Its `thread/read` reads attached thread metadata and rejects inline turns. The shipped CLI rejects `--cloud app-server`, so these native Cloud requests have no documented stdio bridge in this release. |
| Codex `model/list` over stdio | Returns the configured app-server catalog. It may have cached or bundled entries. Show these as candidate model IDs, with Cloud availability unverified. Profiles can also use the provider default or an owner-entered ID. |
| Claude `--teleport` | The interactive picker lists Cloud sessions. Selecting one pulls a local copy into a matching repository checkout. Earlier compacted messages may be absent. `claude agents --json` lists local background sessions. The documented subscription CLI provides no programmatic Cloud catalog or transcript export. |

Sources: [pinned Codex CLI dispatch](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/cli/src/main.rs),
[app-server protocol](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/app-server-protocol/src/protocol/v2/thread.rs),
[native Cloud requests](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/app-server-client/src/cloud_backend/requests.rs),
[native Cloud model catalog](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/app-server-client/src/cloud.rs),
[Claude Code CLI](https://code.claude.com/docs/en/cli-reference), and
[Claude Teleport](https://code.claude.com/docs/en/claude-code-on-the-web#from-cloud-to-terminal).

## Android contract

Use the existing Direct relay and owner keys.

- `GET /direct/discovery/{codex|claude}/conversations?scope=cloud&q=…&cursor=…`
  lists known Cloud IDs with `source: "relay"` and `provider_listing: false`.
  The list is searchable by ID. Select an ID with the existing
  `POST /direct/profiles/{id}/sessions` import. Provider titles, repository and
  model are null in this catalog.
- `scope=local` for Codex lists recent local threads with
  `source: "codex_app_server"`. The search query targets local titles. Repository
  is an optional GitHub owner/repository without raw remote URLs or local
  paths. Local IDs are read-only here.
- `GET /direct/discovery/codex/local/{id}/history?cursor=…` pages local text
  messages with roles `user` and `assistant`. The role checks that the thread
  is visible to the current account before reading. Tool output and
  attachments stay with the provider client. Text is capped at 2,500 characters
  per item.
- `GET /direct/discovery/codex/models?cursor=…` returns model IDs, labels,
  descriptions and the default flag. `cloud_availability_verified` is false.
  The profile's configured model list controls what the existing sender can use.

Use each response's `next_cursor` with the same query until it is null. Re-fetch
the first page when the picker opens or refreshes. Follow a history cursor even
if a page only contained filtered-out tool items. The Cloud list reads the
relay's current state on each request. Local reads fail independently of
manual Cloud import.

## Deploy on an existing Direct Pi

Check out the discovery build and install its role files.

```bash
sudo install -o root -g root -m 0644 server/{codex_cli,direct,role_ipc}.py /opt/agentrelay/server/
sudo systemctl restart agentrelay-role@codex.service
```

Rebuild the relay using the [same Direct Compose project and overlays](direct-chat.md#enable-the-selected-roles).
Android picker integration is tracked in [issue #17](https://github.com/xStayCurious/agent-relay/issues/17).
