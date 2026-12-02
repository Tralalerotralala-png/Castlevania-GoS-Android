#!/usr/bin/env python3
"""Fail-closed Unity 2020 Android toolchain preflight; distinct from AGP8/NDK27."""
import argparse
import json
import re
from pathlib import Path
import sys

UNITY_VERSION = "2020.3.30f1"

def parse_property(path, key):
    if not path.is_file():
        raise ValueError(f"Missing toolchain metadata: {path}")
    match = re.search(r"^\s*" + re.escape(key) + r"\s*=\s*(.+?)\s*$", path.read_text(), re.M)
    if not match:
        raise ValueError(f"Missing {key} in {path}")
    return match.group(1).strip('"')

def inspect(project, android_root):
    project, root = Path(project), Path(android_root)
    version = project / "ProjectSettings/ProjectVersion.txt"
    if not version.is_file() or version.read_text().strip() != "m_EditorVersion: " + UNITY_VERSION:
        raise ValueError(f"Expected exact Unity project version {UNITY_VERSION}")
    if not root.is_dir():
        raise ValueError("Unity AndroidPlayer with Android Build Support not installed")
    jdk = root / "OpenJDK"
    if not (jdk / "bin/java").is_file():
        raise ValueError("Missing bundled Unity 2020 OpenJDK/bin/java")
    java_version = parse_property(jdk / "release", "JAVA_VERSION")
    if not java_version.startswith("1.8."):
        raise ValueError(f"Unity 2020 requires JDK 8; found {java_version}")
    ndk = root / "NDK"
    ndk_version = parse_property(ndk / "source.properties", "Pkg.Revision")
    if not ndk_version.startswith("19."):
        raise ValueError(f"Unity 2020.3 requires bundled NDK r19; found {ndk_version}")
    sdk = root / "SDK"
    platforms = sorted(p.name for p in (sdk / "platforms").glob("android-*") if (p / "android.jar").is_file())
    tools = sorted(p.name for p in (sdk / "build-tools").iterdir() if p.is_dir()) if (sdk / "build-tools").is_dir() else []
    compatible_tools = [v for v in tools if re.fullmatch(r"(?:2[0-9]|30)\.\d+\.\d+", v)]
    if not platforms:
        raise ValueError("Unity 2020 Android SDK needs an installed platform")
    # build_unity_export_apk.py explicitly invokes 30.0.2/aapt and 30.0.2/apksigner.
    # Do not report a green preflight for an SDK that cannot pass that build stage.
    if "30.0.2" not in compatible_tools:
        raise ValueError("Unity APK audit requires exact Android SDK build-tools 30.0.2")
    return {
        "classification": "Unity 2020 toolchain preflight only; NOT Editor compilation or device test",
        "unity_project_version": UNITY_VERSION,
        "jdk_version": java_version,
        "ndk_version": ndk_version,
        "required_ndk_major": "19",
        "compatible_android_build_tools": compatible_tools,
        "installed_sdk_platforms": platforms,
        "java_home": str(jdk.resolve()),
        "android_sdk_root": str(sdk.resolve()),
        "android_ndk_root": str(ndk.resolve()),
        "agp8_ndk27_diagnostic_toolchain_not_reused": True,
        "unity_editor_version_verified": False,
        "game_playability_verified": False,
        "status": "PASS",
    }

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    p.add_argument("--android-root", required=True)
    p.add_argument("--report", required=True)
    a = p.parse_args()
    report = Path(a.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = inspect(a.project, a.android_root)
        code = 0
    except (OSError, ValueError) as e:
        result = {"status": "BLOCKED", "classification": "Unity 2020 toolchain preflight, not a build", "error": str(e)}
        code = 2
    report.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
    return code

if __name__ == "__main__":
    sys.exit(main())
