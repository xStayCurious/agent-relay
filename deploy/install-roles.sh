#!/usr/bin/env bash
set -euo pipefail
test "$(id -u)" = 0
cd "$(dirname "$0")/.."
for entry in agentrelay:10001 agentrelay-manager:10002 agentrelay-codex:10003 agentrelay-dispatch:10004 agentrelay-claude:10005; do
    name=${entry%:*}
    uid=${entry#*:}
    if ! getent group "$name" >/dev/null; then groupadd --gid "$uid" "$name"; fi
    test "$(getent group "$name" | cut -d: -f3)" = "$uid"
    if ! id "$name" >/dev/null 2>&1; then
        useradd --uid "$uid" --gid "$name" --home-dir "/var/lib/$name" --shell /usr/sbin/nologin "$name"
    fi
    test "$(id -u "$name")" = "$uid"
    test "$(id -g "$name")" = "$uid"
    test "$(id -G "$name")" = "$uid"
done
install -d -o root -g root -m 0755 /opt/agentrelay /opt/agentrelay/server /etc/agentrelay
python3 -m venv /opt/agentrelay/venv
/opt/agentrelay/venv/bin/python -m pip install --requirement server/requirements-runtime.txt
install -o root -g root -m 0644 server/{role_ipc,codex_cli,claude_local,dispatch_contract,dispatch,owner_actions,manager,projects,claude_trigger,github_dispatch,github_evidence,direct}.py /opt/agentrelay/server/
for entry in manager:10002 codex:10003 dispatch:10004 claude:10005; do
    role=${entry%:*}
    uid=${entry#*:}
    config="/etc/agentrelay/$role.json"
    if test -e "$config"; then
        python3 -c 'import json,sys; assert json.load(open(sys.argv[1])).get("enable_live") is False' "$config"
    else
        staging=$(mktemp)
        printf '{"role_uid":%s,"relay_uid":10001,"enable_live":false,"binary":"/opt/agentrelay/bin/codex","binary_sha256":"","home":"/var/lib/agentrelay-%s","cwd":"/var/lib/agentrelay-%s"}\n' "$uid" "$role" "$role" > "$staging"
        install -o root -g "$uid" -m 0640 "$staging" "$config"
        rm "$staging"
    fi
done
install -o root -g root -m 0644 deploy/systemd/agentrelay-role@.{socket,service} /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now agentrelay-role@{manager,codex,dispatch}.socket
