#!/usr/bin/env bash
# A licensed exact Unity 2020.3.30f1 Android editor is required.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
: "${UNITY_EDITOR:?Set UNITY_EDITOR to the executable of licensed Unity 2020.3.30f1 with Android support}"
[[ -x "$UNITY_EDITOR" ]] || { echo "Unity editor not executable: $UNITY_EDITOR" >&2; exit 2; }
# Keep Unity 2020's Java 8 / NDK r19 / SDK build-tools 30.0.2 separate from diagnostic AGP8/NDK27.
UNITY_ANDROID_PLAYER_ROOT="${UNITY_ANDROID_PLAYER_ROOT:-$(dirname "$UNITY_EDITOR")/Data/PlaybackEngines/AndroidPlayer}"
AAR="${GOS_UNITY_AAR:-$ROOT/android/bridge/build/outputs/aar/unity-host-plugin-debug.aar}"
PROJECT="$ROOT/android/sample"
EVIDENCE="$ROOT/build-evidence"
mkdir -p "$EVIDENCE"
python3 "$ROOT/tools/verify_unity2020_toolchain.py" --project "$PROJECT" --android-root "$UNITY_ANDROID_PLAYER_ROOT" --report "$EVIDENCE/unity2020-toolchain.json"
python3 "$ROOT/tools/prepare_unity_host.py" --aar "$AAR" --project "$PROJECT" --report "$EVIDENCE/unity-host-staging.json"
export GOS_UNITY_EXPORT="${GOS_UNITY_EXPORT:-$EVIDENCE/unity-android-gradle-export}"
JAVA_HOME="$UNITY_ANDROID_PLAYER_ROOT/OpenJDK" ANDROID_HOME="$UNITY_ANDROID_PLAYER_ROOT/SDK" \
ANDROID_SDK_ROOT="$UNITY_ANDROID_PLAYER_ROOT/SDK" "$UNITY_EDITOR" -batchmode -quit -nographics -buildTarget Android -projectPath "$PROJECT" \
  -executeMethod GoSAndroidHostExport.Export -logFile "$EVIDENCE/unity-editor.log"
[[ -f "$GOS_UNITY_EXPORT/settings.gradle" || -f "$GOS_UNITY_EXPORT/settings.gradle.kts" ]] || {
  echo "Unity export did not contain Gradle settings. Inspect unity-editor.log" >&2; exit 1;
}
[[ -d "$GOS_UNITY_EXPORT/unityLibrary" ]] || { echo "Unity export missing unityLibrary module" >&2; exit 1; }
[[ -d "$GOS_UNITY_EXPORT/launcher" ]] || { echo "Unity export missing launcher module" >&2; exit 1; }
python3 "$ROOT/tools/verify_unity_export.py" --export "$GOS_UNITY_EXPORT" --report "$EVIDENCE/unity-export-audit.json"
python3 "$ROOT/tools/verify_unity_bridge_export.py" --export "$GOS_UNITY_EXPORT" --source-aar "$AAR" --report "$EVIDENCE/unity-bridge-export-audit.json"
# Build a real launcher APK with Unity's own Gradle wrapper, then verify APK identity,
# debug signing and byte-identical ARM64 bridge packaging. NOT a device test.
python3 "$ROOT/tools/build_unity_export_apk.py" --export "$GOS_UNITY_EXPORT" --source-aar "$AAR" --android-root "$UNITY_ANDROID_PLAYER_ROOT" --report "$EVIDENCE/unity-gradle-apk-audit.json"
# Audit the *packaged* Unity player libraries, not only the staged bridge.
UNITY_APK="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["apk_path"])' "$EVIDENCE/unity-gradle-apk-audit.json")"
python3 "$ROOT/tools/verify_packaged_unity_native.py" --apk "$UNITY_APK" --report "$EVIDENCE/unity-packaged-native-audit.json"
# Verify every DT_NEEDED dependency resolves to an APK library or known Android platform library.
# NDK r19 still ships triple-prefixed GNU binutils; newer NDKs may include llvm-readelf.
UNITY_NDK_BIN="$UNITY_ANDROID_PLAYER_ROOT/NDK/toolchains/llvm/prebuilt/$(uname -s | tr '[:upper:]' '[:lower:]')-x86_64/bin"
UNITY_READELF="$UNITY_NDK_BIN/aarch64-linux-android-readelf"
if [[ ! -x "$UNITY_READELF" ]]; then
  UNITY_READELF="$UNITY_NDK_BIN/llvm-readelf"
fi
[[ -x "$UNITY_READELF" ]] || { echo "Unity NDK r19 AArch64 readelf missing under: $UNITY_NDK_BIN" >&2; exit 2; }
python3 "$ROOT/tools/verify_unity_native_deps.py" --apk "$UNITY_APK" --readelf "$UNITY_READELF" --report "$EVIDENCE/unity-native-deps-audit.json"
printf 'UNITY-EDITOR EXPORT COMPLETED: %s (NOT game startup, no device test)\n' "$GOS_UNITY_EXPORT"
