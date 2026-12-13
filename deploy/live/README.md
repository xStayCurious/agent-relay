# Live agents on the Pi (prototype)

What you get: the **Agents** tab in the app talks to your real Codex Cloud and Claude Cloud accounts through the
official `codex` and `claude` tools on the Pi. Your provider logins stay on the Pi. The phone only holds the relay
key. This replaces the simulation relay on port 8765 (the old Orchestration tab will not work until it is
integrated again). Rollback is at the bottom.

## What you must do by hand (nothing here can be automated)
1. **Sign in to Codex** (device code, approve on your phone). 2. **Sign in to Claude** (paste code). 3. In claude.ai,
**create one routine** and copy its API token (needed only to *start new* Claude sessions). 4. Edit one config file.

## Steps (about 15 minutes)
```bash
# 1. Get this branch onto the Pi and install the gateway
git fetch origin proto/live-agents && git checkout proto/live-agents
sudo bash deploy/live/install.sh

# 2. Install the official tools (Codex binary + Claude Code)
codex_ver=rust-v0.177.4; codex_asset=codex-aarch64-unknown-linux-musl.tar.gz
tmp=$(mktemp -d); curl -fL "https://github.com/openai/codex/releases/download/$codex_ver/$codex_asset" -o "$tmp/c.tgz"
echo "191243322a421a9d6004051abae7258438566b726ac748d91a10c6aaf01bfeff  $tmp/c.tgz" | sha256sum -c - && tar -xzf "$tmp/c.tgz" -C "$tmp"
sudo install -d /opt/agentrelay/bin && sudo install -m 0755 "$tmp/${codex_asset%.tar.gz}" /opt/agentrelay/bin/codex
sudo apt-get install -y nodejs npm && sudo npm install -g @anthropic-ai/claude-code   # skip if you only want Codex

# 3. Sign in as the service user (official flows; open the printed URL on your phone)
sudo -u agentrelay -H /opt/agentrelay/bin/codex -c 'cli_auth_credentials_store="file"' login --device-auth
sudo -u agentrelay -H claude auth login          # skip if you only want Codex
```
4. **Claude routine** (only to start *new* Claude sessions; skip to only import and continue existing ones):
   claude.ai/code/routines → New → prompt: *"Carry out the task described in the routine-fire-payload block."* →
   pick the repository and environment → add an **API** trigger → copy the **Fire URL** and **token**. Then:
   ```bash
   sudo install -o agentrelay -g agentrelay -m 0600 /dev/stdin /etc/agentrelay/claude-routine.token   # paste token, Enter, Ctrl-D
   ```
5. **Relay key.** Reuse the key your phone already has:
   `sudo install -o agentrelay -g agentrelay -m 0600 /etc/agentrelay/relay.key /etc/agentrelay/live-relay.key`
   (or write any new 64-hex key there and enter it in the app).
6. **Edit `/etc/agentrelay/live.json`.** Paste the routine's Fire URL. Delete the `claude` block if you skipped Claude.
   For Codex, `"default": null` uses your account's default cloud environment; to use a specific one add
   `"myrepo": "<environment id>"` (the ID shown in the Codex web settings for that environment).
7. **Switch the relay over and start it:**
   ```bash
   cd <the checkout that runs the simulation> && docker compose stop relay      # frees 127.0.0.1:8765
   sudo systemctl enable --now agentrelay-live
   curl -s -H "Authorization: Bearer $(sudo cat /etc/agentrelay/live-relay.key)" http://127.0.0.1:8765/live/status
   ```
   Tailscale Serve already points at port 8765, so nothing else changes.
8. **Phone:** install the APK from the latest successful **Check** run of this branch (artifact `AgentRelay-debug`),
   open **Agents**. The cards must say *Signed in*. New conversation → pick provider → send.

## What is and is not supported (so nothing surprises you)
- **Codex:** new cloud conversations (optional model), real replies streamed to the phone, import by thread UUID,
  follow-ups, Stop. **No reasoning-effort setting** (the Codex Cloud CLI cannot set one) and the model of an
  existing thread cannot be changed.
- **Claude:** new sessions through your routine, import by session ID or claude.ai/code link, follow-ups. **Replies
  cannot be read back** (no supported API): the app shows an *Open in Claude* link. Model and effort are those of
  your routine.
- Cloud agents run in the provider's cloud against the repositories you connected there. Limit those connections
  at GitHub if you want to restrict what they can touch.

## Troubleshooting
`journalctl -u agentrelay-live -e`. A provider error appears verbatim in the chat. "Not signed in" means repeat the
step 3 command for that tool as `agentrelay`.

## Roll back to the simulation
`sudo systemctl disable --now agentrelay-live && cd <checkout> && docker compose up -d relay`
