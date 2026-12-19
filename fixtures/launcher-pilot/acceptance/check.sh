#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
classes="$(mktemp -d)"
trap 'rm -rf -- "$classes"' EXIT
source_dir="$root/app/src/main/java/org/agentrelay/pilot"
javac --release 17 -d "$classes" "$source_dir/Launcher.java" "$source_dir/Game.java" "$root/acceptance/LauncherAcceptance.java"
java -cp "$classes" org.agentrelay.pilot.LauncherAcceptance
