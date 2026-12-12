# Decisions
- Keep SQLite and one Uvicorn worker for a single-owner Pi. Persist events atomically with status to avoid losing fast transitions. Revisit blocking I/O before scaling.
- Use HTTP submission plus finite newline-delimited JSON for one-way updates. This allows replay without a socket broker. Persist a client outbox before real dispatch.
- Restrict Android to verified TLS on tailnet hostnames. One manually provisioned bearer grants access across projects for this owner. Add individual identities before multi-user access.
- Ship only a mock until provider terms, authentication and control semantics pass the gates in FEASIBILITY.md. No fallback to paid API usage.
