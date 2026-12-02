#!/usr/bin/env python3
"""Audit that Unity's exported Gradle project retained the exact compiled bridge AAR.

This is export provenance, not proof that the bridge is linked or loads on device.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def audit(export, source):
    export, source = Path(export), Path(source)
    if not (export / "unityLibrary").is_dir() or not (export / "launcher").is_dir():
        raise ValueError("Not a Unity Android Gradle export")
    if not source.is_file():
        raise ValueError("Missing compiled source AAR")
    with zipfile.ZipFile(source) as z:
        required = "jni/arm64-v8a/libgos_unity_bridge.so"
        if required not in z.namelist():
            raise ValueError("Source AAR missing ARM64 native bridge")
        native_hash = hashlib.sha256(z.read(required)).hexdigest()
    candidates = sorted((export / "unityLibrary").rglob("*.aar"))
    matches = [p for p in candidates if digest(p) == digest(source)]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one byte-identical bridge AAR in unityLibrary, found {len(matches)}")
    # Report rather than assume Gradle packaging or native loading.
    return {
        "status": "PASS",
        "classification": "Unity Gradle export AAR provenance only; not an APK or device test",
        "source_aar_sha256": digest(source),
        "source_native_sha256": native_hash,
        "exported_aar_path": str(matches[0].relative_to(export)),
        "exported_aar_sha256": digest(matches[0]),
        "other_aar_count": len(candidates)-1,
        "native_packaging_verified": False,
        "device_test_observed": False,
        "game_ready": False
    }

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--export", required=True)
    p.add_argument("--source-aar", required=True)
    p.add_argument("--report", required=True)
    a = p.parse_args()
    out = Path(a.report)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = audit(a.export, a.source_aar)
        code = 0
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        result = {"status": "BLOCKED", "error": str(e), "device_test_observed": False, "game_ready": False}
        code = 2
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
    return code

if __name__ == "__main__":
    sys.exit(main())
