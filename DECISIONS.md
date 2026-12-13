# Decisions

- SQLite is canonical. Conversation resume is optional. Manager turns use a compact database-derived state packet and a validated, typed proposal.
- Use one mock consumer and persist attempt state and events in one transaction. Use cursor-based NDJSON with heartbeats. A reconnect or duplicate POST replays the approved intent, while an explicit retry advances a failed attempt.
- Use case-insensitive canonical GitHub names for display and replay. Real routing requires a numeric repository registry and independent checkout containment.
- Evaluate user-configured GitHub event triggers for Claude. Headless CLI creation is unsupported per the review. Use GitHub as the evidence channel for both providers. Live dispatch requires a claim before write authority and provider-specific clearance.
- Isolate manager, dispatcher, relay and Codex adapter. Keep provider sign-in under the official tool, private to its intended identity. AgentRelay uses no automation credential seeding and provides no paid API fallback. This product constraint may rule out a provider workflow.
- Use verified TLS on the expected tailnet hostname and a manually provisioned single-owner bearer for the mock. A hostname suffix validates input format only. The owner verifies the destination out of band.
