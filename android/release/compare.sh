#!/usr/bin/env bash
# Check that NEW can install over OLD: the same application ID, the same signing certificate, a higher version code.
#   compare.sh OLD.apk NEW.apk
set -euo pipefail
here=$(dirname "$0")
old=$(EXPECTED_CERT_SHA256= EXPECTED_VERSION_CODE= "$here/verify.sh" "$1")
new=$(EXPECTED_CERT_SHA256= EXPECTED_VERSION_CODE= EXPECTED_PACKAGE="$(jq -r .package <<<"$old")" "$here/verify.sh" "$2")
[ "$(jq -r .cert_sha256 <<<"$old")" = "$(jq -r .cert_sha256 <<<"$new")" ] \
  || { echo "compare: signing certificates differ; NEW cannot update OLD" >&2; exit 1; }
[ "$(jq .version_code <<<"$new")" -gt "$(jq .version_code <<<"$old")" ] \
  || { echo "compare: NEW's version code is not higher than OLD's" >&2; exit 1; }
jq -n --argjson old "$old" --argjson new "$new" '{compatible: true, package: $new.package, cert_sha256: $new.cert_sha256,
  old_version_code: $old.version_code, new_version_code: $new.version_code}'
