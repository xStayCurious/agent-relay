#!/usr/bin/env bash
# Align, sign and verify an unsigned AgentRelay release APK; prints verify.sh's JSON.
#   sign.sh app-release-unsigned.apk AgentRelay.apk
# Credentials are read from the environment only (never arguments, so they stay out of process listings):
#   ANDROID_KEYSTORE           path to the keystore file
#   ANDROID_KEYSTORE_PASSWORD  keystore password
#   ANDROID_KEY_ALIAS          key alias
#   ANDROID_KEY_PASSWORD       key password (defaults to the keystore password, as in PKCS12 keystores)
# verify.sh's EXPECTED_* checks apply to the result.
set -euo pipefail
in=$1 out=$2
: "${ANDROID_KEYSTORE:?}" "${ANDROID_KEYSTORE_PASSWORD:?}" "${ANDROID_KEY_ALIAS:?}"
export ANDROID_KEYSTORE_PASSWORD ANDROID_KEY_PASSWORD="${ANDROID_KEY_PASSWORD:-$ANDROID_KEYSTORE_PASSWORD}"
bt=${ANDROID_BUILD_TOOLS:-$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)}
aligned=$(mktemp --suffix=.apk)
trap 'rm -f "$aligned"' EXIT
"$bt/zipalign" -p -f 4 "$in" "$aligned"
"$bt/apksigner" sign --ks "$ANDROID_KEYSTORE" --ks-pass env:ANDROID_KEYSTORE_PASSWORD \
  --ks-key-alias "$ANDROID_KEY_ALIAS" --key-pass env:ANDROID_KEY_PASSWORD \
  --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true --v4-signing-enabled false \
  --out "$out" "$aligned"
exec "$(dirname "$0")/verify.sh" "$out"
