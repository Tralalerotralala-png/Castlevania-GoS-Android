#!/usr/bin/env bash
# One command for BOTH native Android AAR and diagnostic APK pair.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
: "$ANDROID_HOME"
: "${ANDROID_HOME:?Set ANDROID_HOME to the Android SDK root}"
[[ -d "$ANDROID_HOME/ndk/27.2.12479018" ]] || { echo "Missing NDK 27.2.12479018" >&2; exit 2; }
[[ -f "$ANDROID_HOME/platforms/android-35/android.jar" ]] || { echo "Missing SDK 35" >&2; exit 2; }
[[ -x "$ANDROID_HOME/build-tools/35.0.0/apksigner" ]] || { echo "Missing build-tools 35.0.0" >&2; exit 2; }
command -v gradle >/dev/null || { echo "Install Gradle 8.9" >&2; exit 2; }
mkdir -p build-evidence
gradle --version > build-evidence/gradle-version.txt
gradle -p android --no-daemon --stacktrace :unity-host-plugin:assembleDebug :app:assembleDebug :app:assembleDebugAndroidTest 2>&1 | tee build-evidence/gradle-build.log
python3 tools/verify_release.py   --app android/app/build/outputs/apk/debug/app-debug.apk   --test android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk   --aar android/bridge/build/outputs/aar/unity-host-plugin-debug.aar   --sdk "$ANDROID_HOME"   --out build-evidence/release-evidence.json 2>&1 | tee build-evidence/verify.log
printf 'STATIC BUILD VERIFIED — diagnostic app only; Unity game startup NOT verified.\n'
