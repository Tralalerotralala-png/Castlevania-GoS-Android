#!/usr/bin/env python3
"""Fail-closed audit of a REAL Unity Android Gradle export; not a gameplay test."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

ENGINE_LIBS = ("libunity.so", "libil2cpp.so")
BRIDGE_LIB = "libgos_unity_bridge.so"

def inspect_elf(path):
    data = path.read_bytes()
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError(f"{path.name}: expected little-endian ELF64")
    if struct.unpack_from("<HH", data, 16) != (3, 183):
        raise ValueError(f"{path.name}: expected AArch64 ET_DYN")
    offset = struct.unpack_from("<Q", data, 32)[0]
    size, count = struct.unpack_from("<HH", data, 54)
    if count < 1 or size < 56 or offset + size * count > len(data):
        raise ValueError(f"{path.name}: malformed program header table")
    alignments = []
    for i in range(count):
        ph = offset + i * size
        if struct.unpack_from("<I", data, ph)[0] == 1:
            align = struct.unpack_from("<Q", data, ph + 48)[0]
            alignments.append(align)
    if not alignments:
        raise ValueError(f"{path.name}: no PT_LOAD")
    return {"sha256": hashlib.sha256(data).hexdigest(),
            "pt_load_alignments": alignments,
            "compatible_16kb_elf_alignment": all(x >= 16384 and x % 16384 == 0 for x in alignments)}

def audit(root):
    root = Path(root)
    if not (root / "launcher").is_dir() or not (root / "unityLibrary").is_dir():
        raise ValueError("Missing launcher/unityLibrary: no genuine Unity Gradle export")
    if not any((root / name).is_file() for name in ("settings.gradle", "settings.gradle.kts")):
        raise ValueError("Missing Gradle settings")
    libs = list((root / "unityLibrary").rglob("*.so"))
    if not libs:
        raise ValueError("No Unity native player libraries in export")
    unexpected = [str(p.relative_to(root)) for p in libs if "arm64-v8a" not in p.parts]
    if unexpected:
        raise ValueError("Non-ARM64 native libraries: " + ", ".join(unexpected))
    by_name = {}
    for p in libs:
        if p.name in by_name:
            raise ValueError("Duplicate native library " + p.name)
        by_name[p.name] = p
    missing = [name for name in ENGINE_LIBS if name not in by_name]
    if missing:
        raise ValueError("Unity engine library missing: " + ", ".join(missing))
    details = {name: {"path": str(p.relative_to(root)), **inspect_elf(p)} for name, p in sorted(by_name.items())}
    engine_aligned = all(details[name]["compatible_16kb_elf_alignment"] for name in ENGINE_LIBS)
    return {"status": "PASS", "classification": "Real Unity Gradle export static audit; NOT compiled APK, installation, or gameplay",
            "unity_engine_libs_present": list(ENGINE_LIBS),
            "bridge_native_lib_present": BRIDGE_LIB in details,
            "unity_engine_16kb_elf_alignment": "PASS" if engine_aligned else "FAIL",
            "complete_16kb_android_compatibility": "NOT VERIFIED: APK ZIP alignment, other dependencies and device runtime untested",
            "native_libraries": details, "device_test_observed": False, "game_ready": False}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--export", required=True)
    p.add_argument("--report", required=True)
    args = p.parse_args()
    path = Path(args.report)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = audit(args.export)
        code = 0
    except (ValueError, OSError) as exc:
        result = {"status": "BLOCKED", "error": str(exc), "classification": "Unity Gradle export static audit NOT verified", "device_test_observed": False, "game_ready": False}
        code = 2
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
    return code

if __name__ == "__main__":
    sys.exit(main())
