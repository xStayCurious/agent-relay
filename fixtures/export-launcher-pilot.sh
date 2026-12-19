#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 2 ]]; then
    echo "Usage: bash fixtures/export-launcher-pilot.sh COMMIT NEW_DIRECTORY" >&2
    exit 2
fi
root="$(git -C "$(dirname -- "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
commit="$(git -C "$root" rev-parse --verify --end-of-options "$1^{commit}")"
git -C "$root" cat-file -e "$commit:fixtures/launcher-pilot/TASK.md"
mkdir -- "$2"
git -C "$root" archive --format=tar "$commit:fixtures/launcher-pilot" | tar -xf - -C "$2"
printf 'Exported fixture from %s to %s\n' "$commit" "$2"
