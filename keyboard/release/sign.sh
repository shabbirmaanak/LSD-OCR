#!/usr/bin/env bash
# Sign the release APK with the private Lisanly key.
#   keyboard/release/sign.sh app-release-unsigned.apk lisanly-keyboard.apk /path/lisanly-release.jks
# The password is asked for (or set LISANLY_KEY_PASSWORD). The key is never kept in this repo.
set -euo pipefail
IN=$1 OUT=$2 KS=$3
HERE=$(cd "$(dirname "$0")" && pwd)
TMP=$(mktemp -d)
curl -sSfo "$TMP/apksig.jar" https://repo.maven.apache.org/maven2/com/android/tools/build/apksig/2.3.0/apksig-2.3.0.jar
javac -cp "$TMP/apksig.jar" -d "$TMP" "$HERE/Sign.java"
PW=${LISANLY_KEY_PASSWORD:-}
[ -n "$PW" ] || { read -rsp "Key password: " PW; echo; }
java --add-exports java.base/sun.security.x509=ALL-UNNAMED -cp "$TMP/apksig.jar:$TMP" Sign "$IN" "$OUT" "$KS" lisanly "$PW"
python3 "$HERE/check_align.py" "$OUT"
