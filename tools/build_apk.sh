#!/usr/bin/env bash
# ============================================================
# Phone Control Hub — offline APK builder (no Gradle needed)
#
# Builds a signed APK from apk-source/ using only:
#   aapt2 + d8 + zipalign + apksigner  (Android build-tools)
# and android.jar (platform). Works fully offline.
#
# Usage:
#   tools/build_apk.sh [OUTPUT.apk] [UI_DIR]
#
#   OUTPUT.apk  — where to write the APK (default: dist/PhoneControlHub.apk)
#   UI_DIR      — the web UI to embed (default: . i.e. repo root:
#                 index.html + dashboard/ + html2apk.html ...)
#
# Environment:
#   BT_DIR   — build-tools dir (contains aapt2/d8/apksigner/zipalign)
#   PLATFORM — path to android.jar (default: auto-detect)
#   KEYSTORE — path to a keystore (default: dist/release.keystore, created)
#   KS_PASS  — keystore password (default: phone-control-hub)
# ============================================================
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
SRC="$ROOT/apk-source"
OUT="${1:-$ROOT/dist/PhoneControlHub.apk}"
UI_DIR="${2:-$ROOT}"

# ---- locate build tools --------------------------------------------------
BT_DIR="${BT_DIR:-}"
if [[ -z "$BT_DIR" ]]; then
  for c in aapt2 d8 apksigner zipalign; do
    if ! command -v "$c" >/dev/null 2>&1; then
      echo "✗ build-tools not on PATH (missing: $c)."
      echo "  Install Android build-tools 34+ or set BT_DIR=<build-tools dir>."
      exit 1
    fi
  done
  AAPT2=aapt2; D8=d8; APS=apksigner; ZA=zipalign
else
  AAPT2="$BT_DIR/aapt2"; D8="$BT_DIR/d8"; APS="$BT_DIR/apksigner"; ZA="$BT_DIR/zipalign"
fi

# ---- locate android.jar --------------------------------------------------
PLATFORM="${PLATFORM:-}"
if [[ -z "$PLATFORM" ]]; then
  if [[ -n "${ANDROID_HOME:-}" && -f "$ANDROID_HOME/platforms/android-34/android.jar" ]]; then
    PLATFORM="$ANDROID_HOME/platforms/android-34/android.jar"
  elif [[ -f "$ROOT/../.android-build-tools/platform/android-34/android.jar" ]]; then
    PLATFORM="$ROOT/../.android-build-tools/platform/android-34/android.jar"
  else
    # common locations
    for p in /opt/android-sdk/platforms/android-*/android.jar \
             "$HOME/Android/Sdk/platforms/android-"*"/android.jar"; do
      [[ -f "$p" ]] && PLATFORM="$p" && break
    done
  fi
fi
if [[ -z "$PLATFORM" || ! -f "$PLATFORM" ]]; then
  echo "✗ android.jar not found. Set PLATFORM=<path to android.jar>."
  exit 1
fi

DIST="$(dirname "$OUT")"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$DIST"

echo "▸ build-tools : $BT_DIR (or PATH)"
echo "▸ platform    : $PLATFORM"
echo "▸ ui dir      : $UI_DIR"
echo "▸ output      : $OUT"

# ---- 1) copy the web UI into assets/ui -----------------------------------
ASSETS="$WORK/assets/ui"
mkdir -p "$ASSETS"
if [[ -d "$UI_DIR" ]]; then
  # embed the management UI; tolerate missing optional pieces
  (cd "$UI_DIR" && tar cf - \
      index.html html2apk.html dashboard pro/dashboard 2>/dev/null || true) | (cd "$ASSETS" && tar xf - 2>/dev/null || true)
fi

# ---- 2) compile resources ------------------------------------------------
mkdir -p "$WORK/compiled" "$WORK/gen" "$WORK/obj" "$WORK/dex"
"$AAPT2" compile --dir "$SRC/app/src/main/res" -o "$WORK/compiled.zip"
"$AAPT2" link -o "$WORK/base.apk" \
  -I "$PLATFORM" \
  --manifest "$SRC/app/src/main/AndroidManifest.xml" \
  --java "$WORK/gen" \
  --auto-add-overlay \
  -A "$WORK/assets" \
  "$WORK/compiled.zip"
echo "✓ resources compiled + linked"

# ---- 3) compile java ------------------------------------------------------
javac --release 11 \
  -classpath "$PLATFORM" \
  -d "$WORK/obj" \
  $(find "$SRC/app/src/main/java" -name '*.java') \
  $(find "$WORK/gen" -name '*.java' 2>/dev/null || true)
echo "✓ java compiled"

# ---- 4) dex ---------------------------------------------------------------
"$D8" --release --min-api 24 \
  --lib "$PLATFORM" \
  --output "$WORK/dex" \
  $(find "$WORK/obj" -name '*.class')
echo "✓ dexed"

# ---- 5) assemble apk ------------------------------------------------------
cp "$WORK/base.apk" "$WORK/unsigned.apk"
(cd "$WORK/dex" && zip -q -j "$WORK/unsigned.apk" classes.dex)
"$ZA" -f 4 "$WORK/unsigned.apk" "$WORK/aligned.apk"
echo "✓ apk assembled + aligned"

# ---- 6) sign --------------------------------------------------------------
KS_PASS="${KS_PASS:-phone-control-hub}"
KEYSTORE="${KEYSTORE:-$DIST/release.keystore}"
ALIAS=pch
if [[ ! -f "$KEYSTORE" ]]; then
  keytool -genkeypair -v -keystore "$KEYSTORE" -alias "$ALIAS" \
    -keyalg RSA -keysize 2048 -validity 10950 \
    -storepass "$KS_PASS" -keypass "$KS_PASS" \
    -dname "CN=Phone Control Hub, OU=Apps, O=Alostoura, C=EG" >/dev/null 2>&1
  echo "✓ keystore created ($KEYSTORE)"
fi
"$APS" sign --ks "$KEYSTORE" --ks-key-alias "$ALIAS" \
  --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" \
  --out "$OUT" "$WORK/aligned.apk"
"$APS" verify --print-certs "$OUT" >/dev/null
echo "✓ signed + verified"
echo ""
echo "🎉 APK ready: $OUT  ($(du -h "$OUT" | cut -f1))"
echo "   install: adb install -r $OUT"
