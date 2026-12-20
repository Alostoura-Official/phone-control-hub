#!/usr/bin/env bash
# Phone Control Hub — Agent APK builder (offline, mirrors tools/build_apk.sh)
# Output: dist/PhoneControlHubAgent.apk — install on the phone TO BE CONTROLLED.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
SRC="$ROOT/agent-apk"
OUT="${1:-$ROOT/dist/PhoneControlHubAgent.apk}"
BT_DIR="${BT_DIR:-}"; PLATFORM="${PLATFORM:-}"
if [[ -z "$BT_DIR" ]]; then for c in aapt2 d8 apksigner zipalign; do command -v $c >/dev/null || { echo "✗ set BT_DIR"; exit 1; }; done; AAPT2=aapt2; D8=d8; APS=apksigner; ZA=zipalign; else AAPT2="$BT_DIR/aapt2"; D8="$BT_DIR/d8"; APS="$BT_DIR/apksigner"; ZA="$BT_DIR/zipalign"; fi
[[ -z "$PLATFORM" && -f "$ROOT/../.android-build-tools/android-34/android.jar" ]] && PLATFORM="$ROOT/../.android-build-tools/android-34/android.jar"
[[ -f "$PLATFORM" ]] || { echo "✗ set PLATFORM=<android.jar>"; exit 1; }
DIST="$(dirname "$OUT")"; WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$DIST" "$WORK/assets/agent" "$WORK/compiled" "$WORK/gen" "$WORK/obj" "$WORK/dex"
# bundle the agent page + QR lib as assets
cp "$ROOT/agent/agent.html" "$WORK/assets/agent/agent.html"
mkdir -p "$WORK/assets/agent/assets" && cp "$ROOT/assets/qr.js" "$WORK/assets/agent/assets/qr.js"
"$AAPT2" compile --dir "$SRC/app/src/main/res" -o "$WORK/compiled.zip"
"$AAPT2" link -o "$WORK/base.apk" -I "$PLATFORM" --manifest "$SRC/app/src/main/AndroidManifest.xml" --java "$WORK/gen" --auto-add-overlay -A "$WORK/assets" "$WORK/compiled.zip"
echo "✓ resources linked"
javac --release 11 -classpath "$PLATFORM" -d "$WORK/obj" $(find "$SRC/app/src/main/java" "$WORK/gen" -name '*.java')
"$D8" --release --min-api 24 --lib "$PLATFORM" --output "$WORK/dex" $(find "$WORK/obj" -name '*.class')
cp "$WORK/base.apk" "$WORK/unsigned.apk"
(cd "$WORK/dex" && zip -q -j "$WORK/unsigned.apk" classes.dex)
"$ZA" -f 4 "$WORK/unsigned.apk" "$WORK/aligned.apk"
KS_PASS="${KS_PASS:-phone-control-hub}"; KEYSTORE="${KEYSTORE:-$DIST/release.keystore}"
[[ -f "$KEYSTORE" ]] || keytool -genkeypair -v -keystore "$KEYSTORE" -alias pch -keyalg RSA -keysize 2048 -validity 10950 -storepass "$KS_PASS" -keypass "$KS_PASS" -dname "CN=Phone Control Hub, OU=Apps, O=Alostoura, C=EG" >/dev/null 2>&1
"$APS" sign --ks "$KEYSTORE" --ks-key-alias pch --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" --out "$OUT" "$WORK/aligned.apk"
"$APS" verify --print-certs "$OUT" >/dev/null
echo "🎉 Agent APK ready: $OUT ($(du -h "$OUT" | cut -f1))"
echo "   install on the TARGET phone: adb install -r $OUT   (or sideload it)"
echo "   then: Settings → Accessibility → Phone Control Hub Agent → On"
