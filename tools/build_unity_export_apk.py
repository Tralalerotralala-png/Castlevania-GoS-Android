#!/usr/bin/env python3
"""Build a REAL Unity-exported Gradle launcher APK and verify native bridge packaging.
Requires a licensed Unity 2020 Android export. Never claims device or game startup.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

PACKAGE = "org.gosrecomp.unityhostprobe"
VERSION = "0.1-unity-probe"
BRIDGE = "lib/arm64-v8a/libgos_unity_bridge.so"
ENGINE = ("lib/arm64-v8a/libunity.so", "lib/arm64-v8a/libil2cpp.so")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def run(args, cwd=None, env=None):
    result = subprocess.run([str(x) for x in args], cwd=cwd, env=env,
                            capture_output=True, text=True, timeout=600)
    if result.returncode:
        raise ValueError(f"Command failed ({result.returncode}): {args[0]}\n{result.stderr[-2000:]}")
    return result.stdout + result.stderr

def audit_apk(apk, aar, badging, signing):
    if not re.search(r"(?m)^package:\s+name='" + re.escape(PACKAGE) +
                     r"'\s+versionCode='1'\s+versionName='" + re.escape(VERSION) + r"'", badging):
        raise ValueError("APK package/version identity mismatch")
    if not re.search(r"(?mi)^Verified(?: using .*scheme.*)?:\s*true\s*$", signing):
        # apksigner --verbose reports 'Verified' as true.
        raise ValueError("APK signature not verified")
    with zipfile.ZipFile(aar) as source, zipfile.ZipFile(apk) as built:
        source_member = "jni/arm64-v8a/libgos_unity_bridge.so"
        if source_member not in source.namelist():
            raise ValueError("Source AAR missing ARM64 bridge")
        names = built.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate APK ZIP members")
        for name in (BRIDGE, *ENGINE):
            if name not in names:
                raise ValueError("APK missing required native library: " + name)
        if any(n.endswith(".so") and not n.startswith("lib/arm64-v8a/") for n in names):
            raise ValueError("APK contains non-ARM64 native library")
        expected = sha(source.read(source_member))
        actual = sha(built.read(BRIDGE))
        if expected != actual:
            raise ValueError("Packaged bridge does not match source AAR")
        native = {n: {"sha256": sha(built.read(n)), "size": len(built.read(n))}
                  for n in (BRIDGE, *ENGINE)}
        return {
            "status": "PASS", "classification": "Unity-exported Gradle APK build and static audit; NOT installed or run",
            "package": PACKAGE, "version_name": VERSION, "version_code": 1,
            "apk_sha256": sha(Path(apk).read_bytes()), "source_aar_sha256": sha(Path(aar).read_bytes()),
            "bridge_byte_identical_to_source_aar": True,
            "native_libraries": native, "apk_signature_verified": True,
            "engine_16kb_compatibility": "NOT VERIFIED; audit engine ELF and ZIP page alignment separately",
            "device_test_observed": False, "game_ready": False
        }

def build(export, aar, android_root, report):
    export, aar, root = Path(export).resolve(), Path(aar).resolve(), Path(android_root).resolve()
    if not (export / "settings.gradle").is_file() and not (export / "settings.gradle.kts").is_file():
        raise ValueError("No Unity Gradle settings")
    if not (export / "launcher").is_dir() or not (export / "unityLibrary").is_dir():
        raise ValueError("Not a Unity launcher/unityLibrary export")
    gradlew = export / "gradlew"
    if not gradlew.is_file():
        raise ValueError("Unity export missing Gradle wrapper")
    if not aar.is_file():
        raise ValueError("Missing source bridge AAR")
    jdk, sdk = root / "OpenJDK", root / "SDK"
    java, aapt, signer = jdk / "bin/java", sdk / "build-tools/30.0.2/aapt", sdk / "build-tools/30.0.2/apksigner"
    if not all(x.is_file() for x in (java, aapt, signer)):
        raise ValueError("Missing pinned Unity AndroidPlayer Java8/build-tools30.0.2")
    env = dict(os.environ, JAVA_HOME=str(jdk), ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk))
    # Avoid an AGP8/Gradle8 system installation: invoke only Unity's exported wrapper.
    log = run(["bash", str(gradlew), "--no-daemon", ":launcher:assembleDebug"], cwd=export, env=env)
    report.parent.mkdir(parents=True, exist_ok=True)
    (report.parent / "unity-gradle-build.log").write_text(log)
    apks = sorted((export / "launcher/build/outputs/apk/debug").glob("*.apk"))
    if len(apks) != 1:
        raise ValueError(f"Expected exactly one Unity launcher debug APK; found {len(apks)}")
    apk = apks[0]
    badging = run([aapt, "dump", "badging", apk])
    signing = run([signer, "verify", "--verbose", "--print-certs", apk])
    result = audit_apk(apk, aar, badging, signing)
    result["apk_path"] = str(apk)
    result["gradle_wrapper"] = str(gradlew)
    return result

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--export", required=True)
    p.add_argument("--source-aar", required=True)
    p.add_argument("--android-root", required=True)
    p.add_argument("--report", required=True)
    a = p.parse_args()
    path = Path(a.report)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = build(a.export, a.source_aar, a.android_root, path)
        code = 0
    except (OSError, ValueError, subprocess.TimeoutExpired, zipfile.BadZipFile) as e:
        result = {"status": "BLOCKED", "classification": "Unity exported APK not verified",
                  "error": str(e), "device_test_observed": False, "game_ready": False}
        code = 2
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
    return code

if __name__ == "__main__":
    sys.exit(main())
