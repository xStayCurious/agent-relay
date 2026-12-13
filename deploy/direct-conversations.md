# Direct chat: saved conversations, import, Stop, new Claude sessions

Applies on top of [direct-chat.md](direct-chat.md). Nothing in the Docker, role-identity or key setup changes.

**In the app (Direct tab):** a list of saved conversations (newest first, with the last reply), Rename, Remove from list
(the provider's conversation is untouched), **Import** by Codex thread ID or Claude session ID/link, full history per
conversation (kept on the Pi, so it survives app reinstalls), **Stop** for a running Codex turn, and **Start new** for
Codex threads and Claude sessions. Imported conversations are owner-authorized by the owner key you already use.

**Stop is Codex only.** It sends the official CLI its Ctrl-C interrupt. The app says plainly that the cloud task may
still be running. Claude sends return at once, so there is nothing to stop.

**Long Codex tasks.** Direct Codex turns may now run up to 25 minutes (other role calls keep the 120 s cap).

## Starting new Claude sessions (optional, one-time)
Claude's CLI cannot create a cloud session non-interactively. The supported way is a routine's API trigger:
1. claude.ai/code/routines → New. Prompt: *Carry out the task described in the routine-fire-payload block.* Choose the
   repository and environment. Add an **API** trigger. Copy the **fire URL** and **token**.
2. Store the token where only the Claude role can read it:
   `sudo install -o agentrelay-claude -g agentrelay-claude -m 0600 /dev/stdin /etc/agentrelay/claude-routine.token`
   (paste, Enter, Ctrl-D).
3. In `/etc/agentrelay/claude.json` add (keep the existing keys):
   `"routines": {"general": {"fire_url": "https://api.anthropic.com/v1/claude_code/routines/trig_.../fire", "token_file": "/etc/agentrelay/claude-routine.token"}}`
   then `sudo systemctl restart agentrelay-role@claude.service`.
4. In `/etc/agentrelay/direct.json` add `"routine": "general"` to the Claude profile (`sessions` may then be empty).

The token is only ever read by the Claude role. It is never in the relay container or on the phone. The relay learns
the new session ID and the app shows *Open in Claude to read replies*. A 4xx from Claude means nothing started. Any
other failure is reported as uncertain and is never retried automatically.
