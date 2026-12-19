#!/usr/bin/env bash
# Verify a signed AgentRelay APK and print its identity as JSON.
#   verify.sh APP.apk
# Optional expectations (any mismatch exits non-zero):
#   EXPECTED_CERT_SHA256   signing certificate SHA-256 (colons and case are ignored)
#   EXPECTED_PACKAGE       application ID (default org.agentrelay)
#   EXPECTED_VERSION_CODE  exact version code
set -euo pipefail
apk=$1
bt=${ANDROID_BUILD_TOOLS:-$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)}
fail() { echo "verify: $*" >&2; exit 1; }
norm() { tr -d ': \n' | tr 'A-F' 'a-f'; }

certs=$("$bt/apksigner" verify --verbose --print-certs "$apk") || fail "signature verification failed"
grep -Eq '^Verified using v(2|3|3\.1) scheme.*: true' <<<"$certs" || fail "no APK Signature Scheme v2 or v3 signature"
[ "$(grep -c '^Signer #[0-9]* certificate DN:' <<<"$certs")" = 1 ] || fail "expected exactly one signer"
cert=$(sed -n 's/^Signer #1 certificate SHA-256 digest: //p' <<<"$certs" | norm)
[ ${#cert} = 64 ] || fail "could not read the signing certificate digest"

badging=$("$bt/aapt2" dump badging "$apk") || fail "could not read the manifest"
package=$(sed -n "s/^package: name='\([^']*\)'.*/\1/p" <<<"$badging")
code=$(sed -n "s/^package: .* versionCode='\([0-9]*\)'.*/\1/p" <<<"$badging")
name=$(sed -n "s/^package: .* versionName='\([^']*\)'.*/\1/p" <<<"$badging")
min_sdk=$(sed -n "s/^minSdkVersion:'\([0-9]*\)'.*/\1/p" <<<"$badging")
! grep -q '^application-debuggable' <<<"$badging" || fail "release APK is debuggable"

[ "$package" = "${EXPECTED_PACKAGE:-org.agentrelay}" ] || fail "package is $package"
if [ -n "${EXPECTED_CERT_SHA256:-}" ]; then
  [ "$cert" = "$(printf '%s' "$EXPECTED_CERT_SHA256" | norm)" ] || fail "signed by $cert, not the pinned certificate"
fi
if [ -n "${EXPECTED_VERSION_CODE:-}" ]; then
  [ "$code" = "$EXPECTED_VERSION_CODE" ] || fail "version code is $code, expected $EXPECTED_VERSION_CODE"
fi
jq -n --arg package "$package" --argjson version_code "$code" --arg version_name "$name" \
  --argjson min_sdk "${min_sdk:-0}" --arg cert_sha256 "$cert" --arg apk_sha256 "$(sha256sum "$apk" | cut -d' ' -f1)" \
  --argjson size "$(stat -c %s "$apk")" \
  '{package: $package, version_code: $version_code, version_name: $version_name, min_sdk: $min_sdk,
    cert_sha256: $cert_sha256, apk_sha256: $apk_sha256, size: $size}'
