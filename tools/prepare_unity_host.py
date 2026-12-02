#!/usr/bin/env python3
"""Stage a compiled nonproprietary AAR into Unity 2020.3.30f1 sample. NOT Unity compilation."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import zipfile

UNITY_VERSION = "2020.3.30f1"
AAR_LIB_PATH = "jni/arm64-v8a/libgos_unity_bridge.so"
DEST_AAR = Path("Assets/Plugins/Android/libs/GoSUnityBridge.aar")

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check_arm64_16k_elf(data: bytes) -> list[int]:
    if len(data) < 64 or data[:6] != b"\x7fELF\x02\x01":
        raise ValueError("AAR native library is not little-endian ELF64")
    if struct.unpack_from("<H", data, 16)[0] != 3 or struct.unpack_from("<H", data, 18)[0] != 183:
        raise ValueError("AAR native library is not AArch64 ET_DYN")
    offset = struct.unpack_from("<Q", data, 32)[0]
    entry = struct.unpack_from("<H", data, 54)[0]
    count = struct.unpack_from("<H", data, 56)[0]
    if count < 1 or entry < 56 or offset + entry * count > len(data):
        raise ValueError("Malformed ELF program header table")
    alignment = []
    for i in range(count):
        base = offset + i * entry
        if struct.unpack_from("<I", data, base)[0] == 1:
            align = struct.unpack_from("<Q", data, base + 48)[0]
            if align < 16384 or align % 16384:
                raise ValueError("ELF PT_LOAD not aligned for 16-KB pages")
            alignment.append(align)
    if not alignment:
        raise ValueError("ELF has no PT_LOAD segment")
    return alignment

def validate_aar(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"Missing compiled AAR: {path}")
    if not zipfile.is_zipfile(path):
        raise ValueError("Input is not an AAR ZIP")
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate entries in AAR")
        if any(n.startswith("/") or ".." in n.split("/") for n in names):
            raise ValueError("Unsafe AAR ZIP paths")
        for entry in ("AndroidManifest.xml", "classes.jar", AAR_LIB_PATH):
            if entry not in names:
                raise ValueError(f"Missing required AAR entry: {entry}")
        native_libs = [n for n in names if n.endswith(".so")]
        if native_libs != [AAR_LIB_PATH]:
            raise ValueError(f"Unexpected native libraries in AAR: {native_libs}")
        align = check_arm64_16k_elf(archive.read(AAR_LIB_PATH))
        if not archive.read("classes.jar").startswith(b"PK\x03\x04"):
            raise ValueError("AAR classes.jar is not a JAR")
    return {"native_path": AAR_LIB_PATH, "native_load_alignments": align, "aar_sha256": sha256(path)}

def prepare(aar: Path, project: Path, report_path: Path) -> dict:
    version_file = project / "ProjectSettings/ProjectVersion.txt"
    if not version_file.is_file() or version_file.read_text().strip() != f"m_EditorVersion: {UNITY_VERSION}":
        raise ValueError(f"Unity project must be pinned to exactly {UNITY_VERSION}")
    for relative in ("Assets/Editor/GoSAndroidHostExport.cs", "Assets/GoSAndroid/GoSBridgeProbe.cs", "Packages/manifest.json"):
        if not (project / relative).is_file():
            raise ValueError(f"Unity host source missing: {relative}")
    details = validate_aar(aar)
    target = project / DEST_AAR
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.resolve() != aar.resolve():
        shutil.copyfile(aar, target)
    if sha256(target) != details["aar_sha256"]:
        raise ValueError("Staged AAR differs from compiled input")
    result = {
        "classification": "UNITY HOST STAGING ONLY — no Unity Editor build or Android device test",
        "unity_editor_version_required": UNITY_VERSION,
        "android_arch": "ARM64", "game_content": "none", "game_ready": False,
        "source_aar": str(aar), "staged_aar": str(target), **details, "status": "PASS",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--aar", required=True, type=Path)
    p.add_argument("--project", required=True, type=Path)
    p.add_argument("--report", required=True, type=Path)
    args = p.parse_args()
    try:
        result = prepare(args.aar, args.project, args.report)
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        print(f"UNITY HOST STAGING FAILED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
