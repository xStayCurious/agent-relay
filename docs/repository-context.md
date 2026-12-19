# Repository context for development agents

## What went wrong (Pegs and Jokers, t17)

In relay delivery, a worker saw only the source the relay put in its prompt:
- a word-ranked handful of files;
- a path list clipped to 2,500 characters.

It could edit only files it had been shown. In Pegs and Jokers, the long package paths pushed `MainActivity.kt`, the
manifest and the engine files out of the path list. So the worker could not wire the game into the launcher. Instead
it committed status documents: `ab980d0` (PR #13) and PR #14 merged nothing but `.md` files. Each
passed CI and the task counted as done.

A more capable model would have hit the same wall. The relay, not the model, decided what could be seen.

## Scoped follow-ups

In relay delivery an owner can include `PR #3@b35db41f` in the idea or feedback. Prefer a full commit SHA.
The worker can ask for `{"status":"need_context","example_pr":3}` and then the same request with
`"read":["path"]`. Both sides must belong to the authorized repository and the head must match the supplied
prefix. Examples never grant edit rights. Always compare with the active branch before porting code.
For a large eligible file, use `{"status":"need_context","read":["path"],"line":250}`. The relay permits
a unique exact replacement within a supplied excerpt. The 128 KiB source cap remains. Text with unsafe controls
is skipped. Edits preserve consistent CRLF endings. A new correction gets a fresh list of supplied files.

## Delivery methods

| Method | Repository access | Providers | State |
|---|---|---|---|
| **Relay edit with context rounds** (default) | Whole authorized repository through the relay: index, read, search, list | Codex and Claude | Implemented |
| Relay edit, single turn | The files shown first only (`max_rounds: 0`) | Codex and Claude | Kept as the lightweight option |
| **Codex Cloud push** | Full checkout in the Codex Cloud environment; Codex pushes `agent/*` | Codex only | Supported; needs a Codex Cloud environment with the repository |
| Isolated Claude Code workspace | Per-task checkout with Claude Code's file tools | Claude | Designed below; not implemented |

In every method the relay alone holds the GitHub token, verifies the commit, opens the pull request and merges under
the project's approval policy. Agents never receive the token.

## Relay edit with context rounds

Each worker turn now gets:
- an index of every authorized text file, as a compact tree. Long package paths collapse to one line. Over the limit,
  the deepest folders become counts the agent can list.
- the most relevant files in full. Relevance comes from paths named in failure notes or owner guidance, files the
  manager named for the task, entry points (`MainActivity.kt`, manifests, build files) and word overlap. For
  implementation tasks, documentation comes last.

The worker replies with exactly one JSON object:

```json
{"status": "need_context", "read": ["path"], "search": ["literal text"], "list": ["folder"], "reason": "..."}
{"status": "done", "summary": "...", "files": [...], "edits": [...]}
{"status": "blocked", "reason": "...", "missing": ["..."]}
```

- **`need_context`:** the relay answers in the same thread. It sends the files, search hits (`path:line: text`) and
  listings, all from the same pinned commit.
  - Rounds do not count as attempts or iterations. They do appear in usage and in the task's `context_rounds`.
  - `max_rounds` bounds them.
  - Protected paths (`.github`, `.env`, `AGENTS.md`) and binaries are never shown or edited.
- **`done`:** edits may target any file shown in the conversation, including those requested in rounds.
- **`blocked`:** if the missing items are files that exist, the relay shows them instead. Otherwise the task goes to
  the manager once to be replanned. The manager sees the diagnosis and the repository index, splits the task and
  names the files each part needs. If a replanned part is blocked again, it waits for you (Retry, Skip, Replan or
  Address feedback).

**Documentation-only gate:** a task of kind `code` cannot complete with a change to documentation only (`.md`,
`.txt`, `docs/`, README and similar).
- The manager now labels tasks `code` or `docs`. Unlabelled tasks count as `code` unless the title is about
  documentation.
- A docs-only delivery is refused in the same thread, before anything is committed, and the worker is asked for the
  code or the files it needs. If rounds run out, the task is replanned.
- In push delivery, a docs-only commit is refused before a pull request is opened.

### Limits

Limits are independent of the quality preset. Set them per project in the project's **Configure** sheet (Custom context), globally with `POST /projects/settings`,
or per project with `POST /projects/{id}/policy` and `{"context": {...}}`. An omitted field inherits.

| Field | Default | Range | Meaning |
|---|---|---|---|
| `max_files` | preset (6, 10 or 14) | 0–40 | Files shown first |
| `max_source_chars` | preset (12k, 20k or 28k) | 0–28,000 | Characters of those files |
| `max_rounds` | 4 | 0–8 | Request rounds per attempt (0 = single-turn relay edit) |
| `round_chars` | 24,000 | 2,000–28,000 | Characters returned per round |
| `index_chars` | 9,000 | 0–20,000 | Characters of the repository index |

## Codex Cloud push (supported alternative)

With `delivery: "push"` and a Codex Cloud environment that has the repository, the Codex worker works in a full
checkout. It reads what it needs and pushes one commit to its `agent/<task>` branch. The relay checks the commit
marker, base and workflow, refuses docs-only commits for code tasks, and opens the pull request itself.

Constraints:
- Every role that writes (worker and troubleshooter) must be Codex. Claude cannot push from Cloud.
- The environment needs write access to the repository.
- Delivery is chosen when a project is created. Switching an existing project is not offered yet.

For Pegs and Jokers, the relay edit with context rounds works with the existing project and either provider.

## Isolated Claude Code workspace (design, not implemented)

How it would work:
1. The relay clones the authorized repository at the pinned base into a per-task directory, using its own token. The
   clone keeps no remote credentials.
2. The directory is handed to the Claude role.
3. `claude -p` runs with the directory as its working directory and only the file tools `Read`, `Grep`, `Glob`,
   `Edit` and `Write`. `Bash`, web and MCP tools stay off, and the permission rules deny paths outside the directory.
4. After the turn, the relay diffs the directory and applies the same checks as relay edit: allowed paths, size and
   the documentation gate. It then commits through the GitHub API.

Why it is not shipped yet:
- It changes the Claude role's sandbox on the Pi. The role needs a writable work directory. Today the relay refuses
  any Claude turn that reports tools.
- That is a change to the running installation, so it needs your authorization.
- It needs a live check with the real CLI.

The context rounds above already give Claude whole-repository access without these changes.

## Recovering a project

At relay start, each project is audited once, read-only:
1. Completed implementation tasks have their merged pull request files read.
2. A task whose PR changed documentation only is flagged `docs_only`.
3. The app lists flagged tasks under **Completed without implementation**, each with a **Reopen** button.

**Reopen** (`POST /projects/{id}/control` with `{"action": "reopen", "task": "t17"}`) runs the task again ahead of
the backlog, with the full repository available. The merged PR stays in the repository and in the task's
`merged_prs` and history. Nothing else changes: completed work, other tasks, sessions and usage stay as they are.
