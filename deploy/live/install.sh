#!/usr/bin/env bash
# Installs the live gateway on the Pi. Run from the repository checkout: sudo bash deploy/live/install.sh
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
id agentrelay >/dev/null 2>&1 || useradd --system --create-home --home-dir /home/agentrelay --shell /usr/sbin/nologin agentrelay
install -d -o root -g root -m 0755 /opt/agentrelay-live /opt/agentrelay-live/server
install -d -o agentrelay -g agentrelay -m 0700 /var/lib/agentrelay-live
install -d -o root -g root -m 0755 /etc/agentrelay
install -m 0644 "$repo/server/live_agents.py" /opt/agentrelay-live/server/live_agents.py
python3 -m venv /opt/agentrelay-live/venv
/opt/agentrelay-live/venv/bin/pip install --quiet fastapi==0.116.1 uvicorn==0.35.0
install -m 0644 "$repo/deploy/live/agentrelay-live.service" /etc/systemd/system/agentrelay-live.service
if [ ! -f /etc/agentrelay/live.json ]; then
  install -o root -g agentrelay -m 0640 "$repo/deploy/live/live.example.json" /etc/agentrelay/live.json
  echo "Wrote /etc/agentrelay/live.json from the example. Edit it before starting the service."
fi
systemctl daemon-reload
echo "Installed. Follow deploy/live/README.md from step 3."
