# Phase 1 wire contract
All operations require Authorization Bearer with the relay key. JSON POST /requests accepts
```json
{"id":"8c32e8e9-c964-4720-a156-00fc5d47e3c7","project":"example/demo","prompt":"Review tests"}
```
The client generates a fresh UUID per intent. Project consists of two 1–100 character word/dot/dash segments. Prompt is trimmed to a nonempty value of at most 4000 characters (longer input rejected). HTTP 200 returns id and status. Same ID and normalized body return current state. A changed body conflicts (409). Invalid input returns 422 and missing or wrong auth returns 401.

GET /requests/{id}/events returns 404 if missing or 200 application/x-ndjson. Replay from the beginning then follow until EOF after completed or failed. Each line is an object like `{"status":"running"}`. Expect queued, running, terminal. Restart may repeat running. On interruption retry with the original ID and rebuild state from replay. Android retains that ID only for the unchanged form in the same activity. No background delivery guarantee.

Provider.run(request) is async. Return signals success and an exception signals failure. A future remote contract needs a durable dispatch identity and reconciliation before enabling side effects.
