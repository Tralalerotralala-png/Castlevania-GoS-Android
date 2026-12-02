#!/usr/bin/env bash
# Run ONLY on user's attached ARM64 device. No claims are made without real logs.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/android/app/build/outputs/apk/debug/app-debug.apk"
TEST="$ROOT/android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"
OUT="$ROOT/device-evidence"
[[ -f "$APP" && -f "$TEST" ]] || { echo "Both signed APKs required; copy CI artifacts to standard build paths" >&2; exit 2; }
command -v adb >/dev/null || { echo "Android platform-tools adb required" >&2; exit 2; }
mkdir -p "$OUT"
adb devices -l > "$OUT/adb-devices.txt"
if [[ -n "${ANDROID_SERIAL:-}" ]]; then
    SERIAL="$ANDROID_SERIAL"
else
    mapfile -t DEVICES < <(adb devices | awk 'NR>1 && $2=="device" {print $1}')
    (( ${#DEVICES[@]} == 1 )) || { echo "Select exactly one authorized device via ANDROID_SERIAL" >&2; exit 2; }
    SERIAL="${DEVICES[0]}"
fi
ADB=(adb -s "$SERIAL")
ABI="$("${ADB[@]}" shell getprop ro.product.cpu.abi | tr -d '\r\n')"
[[ "$ABI" == arm64-v8a ]] || { echo "ARM64 device required: $ABI" >&2; exit 2; }
printf 'serial=%s\nabi=%s\n' "$SERIAL" "$ABI" > "$OUT/device.txt"
"${ADB[@]}" shell getprop ro.build.version.release >> "$OUT/device.txt"
"${ADB[@]}" shell getprop ro.build.version.sdk >> "$OUT/device.txt"
sha256sum "$APP" "$TEST" > "$OUT/apk.sha256"
"${ADB[@]}" logcat -c
for APK in "$APP" "$TEST"; do
    INSTALL="$("${ADB[@]}" install -r "$APK")" || { printf '%s\n' "$INSTALL" >> "$OUT/install.txt"; exit 1; }
    printf '%s\n' "$INSTALL" >> "$OUT/install.txt"
    [[ "$(printf '%s' "$INSTALL" | tr -d '\r\n')" == Success ]] || { echo "Install was not confirmed" >&2; exit 1; }
done
"${ADB[@]}" shell am force-stop org.gosrecomp.touchprobe
"${ADB[@]}" shell am start -W -n org.gosrecomp.touchprobe/org.gosrecomp.diagnostic.MainActivity > "$OUT/launch.txt"
"${ADB[@]}" shell am instrument -w org.gosrecomp.touchprobe.test/org.gosrecomp.diagnostic.NativeLoadInstrumentation > "$OUT/instrumentation.txt"
"${ADB[@]}" logcat -d -v threadtime > "$OUT/logcat.txt"
grep -q 'Status: ok' "$OUT/launch.txt" || { echo "Activity launch failed" >&2; exit 1; }
grep -q 'ARM64 JNI touch: DOWN/MOVE/UP' "$OUT/instrumentation.txt" || { echo "JNI instrumentation result missing" >&2; exit 1; }
if grep -E 'FAILURES|INSTRUMENTATION_FAILED|FATAL EXCEPTION|Fatal signal' "$OUT/instrumentation.txt" "$OUT/logcat.txt"; then
    echo "Potential crash or instrumentation failure; inspect logs" >&2
    exit 1
fi
echo "PASS: diagnostic APK installed and invoked bridge; NOT game startup" | tee "$OUT/result.txt"
