# Mock relay contract

All routes require the relay bearer key. `GET /health` reports 200 when the worker is running and can access SQLite, or 503 when it is stopped or recovering from a database error. Database errors on request paths return 503.

`POST /requests` accepts a client-generated UUID, a project and a prompt.

```json
{"id":"8c32e8e9-c964-4720-a156-00fc5d47e3c7","project":"example/demo","prompt":"Review tests"}
```

Use two ASCII segments separated by one slash. Owner is at most 39 characters, with alphanumeric runs separated by single hyphens. Repo is 1–100 characters, begins with an alphanumeric or underscore and may also contain dots and hyphens. A trailing dot or case-insensitive `.git` suffix is rejected. Whitespace, controls, backslashes, percent escapes and Unicode are rejected. The relay lowercases the project and trims the prompt before comparing. Prompt length is 1–4000 after trimming.

Responses include `id`, `status` and `attempt` (starting at 1). An identical replay returns the current snapshot without queueing work. A UUID reused with another body returns 409. Invalid input returns 422. Request bodies over 64 KiB return 413. Authentication failure returns 401.

`POST /requests/{id}/attempts/{failed_attempt}/retry` creates attempt N+1 only if N is the current failed attempt. Repeating retry N returns attempt N+1's snapshot even after subsequent attempts. A future attempt or current non-failed attempt returns 409. An unknown task returns 404. Retry changes neither the task ID nor the approved request body.

`GET /requests/{id}/events?attempt=1&after=0` returns newline-delimited JSON. The attempt defaults to the current one at connection time. Each event includes `cursor`, `attempt` and `status`. Replay events after the exclusive cursor, then follow until that attempt's terminal event (`failed` or `completed`). Heartbeats are `{"type":"heartbeat"}` after roughly five seconds without an event and do not advance the cursor. Unknown task or attempt returns 404. A nonzero cursor that does not belong to that task and attempt returns 400. A cursor already at terminal returns an empty stream. On transport failure, reconnect with the same attempt and the last applied cursor. Android keeps intent identity and cursor in the activity only.

A mock interrupted by process shutdown may run again with the same attempt number. The worker preserves a finished outcome on database errors while the process survives. Task transitions and their events commit together. Older records begin at attempt 1.

## Proposed GitHub dispatch and result contract

SQLite holds task ID, attempt ID, approved specification version and digest, approving identity, provider, numeric dispatch and target repository IDs, target base SHA, allowed files, permitted branch, dependencies and budgets. Record dispatch intent and a single-use claim before authorizing mutation. Export only approved specifications. Bind the signed specification to the task, attempt, target, base SHA and expiry. GitHub issue and PR event payloads are wake-up hints. Never turn their title, body, comments, edits or attachments into instructions.

Publish results under the authorized worker identity via a scoped branch/PR or an immutable structured record. Include task and attempt IDs, spec digest, target repo ID, base and result SHAs, outcome and evidence links. Deduplicate by trusted artifact identity and revision. Re-fetch via GitHub and verify writer, target, scope, pinned result and required checks before accepting completion. A PR opening, a Claude session status or a Codex exit code alone does not prove completion.

Treat provider session IDs as optional references. Distinguish `unknown` after ambiguous dispatch and `cancel_requested` until confirmed. Duplicate delivery must fail the atomic claim for the same attempt. Expired/unknown claims require reconciliation before any new side-effecting attempt.
