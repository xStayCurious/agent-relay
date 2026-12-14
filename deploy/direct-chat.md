# Direct Cloud on the Pi

Use the Android **Direct** tab. A new Codex conversation uses the Cloud default or a saved environment you select, and shows replies. You can continue its threads or
add an existing Cloud UUID to the profile. The Claude profile queues
messages into existing sessions and opens the official Claude session for
replies. Start a Claude session on Claude's site first. The CLI does not
return the reply or create a fresh non-interactive session in this mode.

## Update an existing Direct deployment

For the profile validation update, rebuild the relay with the same Compose
project, Direct overlays, and existing environment settings. Install the
matching APK over the current app. This update needs only the relay container
and APK. In **Agent profiles**, create a Claude profile with an ID and name,
save it, then use **Check account**.

Once the new revision is checked out, update the Pi’s host role code before
rebuilding the relay if the revision also changes role code:

```bash
sudo install -o root -g root -m 0644 server/{codex_cli,direct,role_ipc}.py /opt/agentrelay/server/
sudo systemctl restart agentrelay-role@codex.service
# If you also enabled Claude:
# sudo systemctl restart agentrelay-role@claude.service
```

Then run the Compose build command below and install the matching APK. Your
existing sign-in, profiles, keys, and Tailscale configuration stay in place.

If Codex signs in but Direct reports **Delivery uncertain**, check
`sudo journalctl -u agentrelay-role@codex.service -n 40 --no-pager`. CLI
failures report the exit status, failing stage and allowlisted stderr hints.
For Ubuntu hosts using systemd-resolved's `127.0.0.53` or `127.0.0.54` stub,
point the pinned musl CLI at the upstream nameservers inside the Codex unit.
This keeps the localhost and Tailscale restrictions in effect.

```bash
if awk '$1 == "nameserver" && $2 ~ /^127\.0\.0\.(53|54)$/ {found=1} END {exit !found}' /etc/resolv.conf &&
   test -s /run/systemd/resolve/resolv.conf; then
  sudo install -D -m 0644 deploy/systemd/codex-upstream-dns.conf \
    /etc/systemd/system/agentrelay-role@codex.service.d/20-upstream-dns.conf
  sudo systemctl daemon-reload
  sudo systemctl restart agentrelay-role@codex.service
fi
```

Restart the role when upstream DNS changes so the bind mount picks up the
updated resolver file. Check the provider for any previous uncertain send
before manually submitting another request.

## Set up once

1. Use rootful Docker without UID remapping for the role sockets. Keep Tailscale Serve on the existing private hostname and retain the relay
   and owner keys. Check out the reviewed direct branch revision and run
   `sudo bash deploy/install-roles.sh` on the Pi. This installs isolated users
   and role services with activation off.
2. For Codex, use the pinned ARM64 CLI installation and official device sign-in
   in [the Codex setup](codex-first-pilot.md#2-install-and-sign-in-with-the-official-cli).
   Only sign in as `agentrelay-codex` for Direct. A planner login, GitHub reader
   token and Phase 3 setup are unnecessary. In Codex Cloud, choose a saved
   environment limited to a disposable or explicitly authorized repository.
   If you use the Cloud default, confirm that its repository access is appropriate.
3. For Claude, confirm your account and intended private use are authorized
   under [Anthropic's credential rules](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use).
   Use the [official native CLI](https://code.claude.com/docs/en/setup) and
   install the verified executable as `/opt/agentrelay/bin/claude`, root-owned
   and mode 0755. Sign in to your own claude.ai account in the unmodified CLI.
   Leave Claude off if the intended use is not authorized. Run these commands
   on the Pi after installing the role and binary:

   ```bash
   sudo install -d -o agentrelay-claude -g agentrelay-claude -m 0700 /var/lib/agentrelay-claude
   sudo -u agentrelay-claude env HOME=/var/lib/agentrelay-claude \
     /opt/agentrelay/bin/claude auth login --claudeai
   sudo -u agentrelay-claude env HOME=/var/lib/agentrelay-claude \
     /opt/agentrelay/bin/claude auth status --json
   ```

   Complete the provider login in the browser opened or linked by the CLI.
   Keep login codes, tokens, and API keys out of the relay and app.
4. In each intended Cloud environment or existing conversation, check the
   repository and collaborators. Protect the default branch with provider/GitHub
   rules. Grant only the access needed for that conversation.

## Enable the selected roles

Run only for profiles you want enabled. Set `roles=(codex)` for Codex first
or `roles=(codex claude)` after both provider logins are ready.

```bash
roles=(codex)
for role in "${roles[@]}"; do
  sudo python3 - "$role" <<'PY' || exit 1
import hashlib, json, sys
from pathlib import Path
role = sys.argv[1]
binary = Path("/opt/agentrelay/bin") / role
with binary.open("rb") as source:
    digest = hashlib.file_digest(source, "sha256").hexdigest()
config = Path("/etc/agentrelay") / (role + ".json")
data = json.loads(config.read_text())
data.update(binary=str(binary), binary_sha256=digest, enable_live=True, enable_direct=True)
config.write_text(json.dumps(data, indent=2) + "\n")
PY
  sudo systemctl enable --now "agentrelay-role@$role.socket" || exit 1
  sudo systemctl restart "agentrelay-role@$role.service" || exit 1
done
```

Save or edit the relay hostname and the two existing keys in Android under
**Connection settings**. Profiles now live in SQLite and can be created or
edited from **Direct → New profile** without editing JSON. Legacy profile
files are imported if you keep exporting their existing path during upgrade.
After that, Android edits take precedence.

```bash
read -rp 'Existing Compose project name: ' relay_project
export AGENTRELAY_RELAY_KEY_FILE=/etc/agentrelay/relay.key
export AGENTRELAY_OWNER_KEY_FILE=/etc/agentrelay/owner.key
export AGENTRELAY_ENABLE_LIVE=owner-approved
export AGENTRELAY_DIRECT_PROVIDERS=codex
overlays=(-f compose.yaml -f compose.direct.yaml)
# To enable both configured roles instead:
# export AGENTRELAY_DIRECT_PROVIDERS=codex,claude
# overlays+=(-f compose.direct.claude.yaml)
docker compose -p "$relay_project" "${overlays[@]}" up -d --build --wait relay
curl -f -o /dev/null http://127.0.0.1:8765/live
```

Leave the Codex environment blank to use the account’s Cloud default. To select a saved environment, paste its ID or dedicated ChatGPT environment link. Add optional model IDs,
a default model and reusable agent instructions. To import a conversation,
paste the provider's session ID or link into **Conversation ID or link** and
tap **Import conversation**. Only import sessions you authorize this relay to
access. A continuation keeps the provider's existing model and environment.

In the Android workspace, open **Agent profiles**, create a profile for the
enabled provider, and tap **Check account**. For Codex, add your Cloud model IDs,
optionally choose a profile default, and select a model when starting a new
chat. An existing thread keeps its model.

For the Claude smoke test, start a Cloud session in [Claude](https://claude.ai/code)
using a disposable or explicitly authorized repository. Copy its link, then use
**Import conversation** with your Claude profile. Send a short follow-up and
look for **Queued in Claude session**. Tap **Open in Claude** to confirm the
message and read the reply there. Select the model in Claude for that session.
If delivery is uncertain, open the same session before sending again. Check the
role journal with `sudo journalctl -u agentrelay-role@claude.service -n 40 --no-pager`.

To restore simulation, restart the same Compose project with
`-f compose.yaml -f compose.simulation.yaml` and its original simulation
registry. That profile does not mount direct sockets or send messages.
