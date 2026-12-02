#!/usr/bin/env python3
"""Verify private original iOS 1.4.1 build93 source identity and bounded input code.

No IPA, executable, metadata, disassembly, source bytes, or keys are uploaded or
written. This tool only emits hashes and PASS/BLOCKED evidence. It does NOT
resolve the BR x3 runtime receiver/vtable or prove callable Android game code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

FRAMEWORK_SHA = "8bf42e69297c290bc84426228f63e50630a4d9fea387b6bd50ed22679fa49a15"
METADATA_SHA = "3a29db46bffaef7b897c6d564a2b11e43a42510ba5b48d4910cb4353fae1cb02"
# Pre-existing method identities/ranges/hashes from the nonproprietary G3 handoff.
METHODS = (
    ("ButtonHandler_SimpleButton.OnPointerDown", 0x11D5F38, 0x11D5F3C, "74ff26183673fedb845ae93363c2cb873d063b1cc8d0748ba4517ab506f826a3"),
    ("ButtonHandler.SetDownState", 0x11D5988, 0x11D59F4, "c70bbea8e87b7addd5f932d8136e3df8d49428179d386bca4ce85c6cf8575243"),
    ("CrossPlatformInputManager.SetButtonDown", 0x11D59F4, 0x11D5A78, "5b6940a77c0a978db2c562c9e7948218d158f40f4d6b60f02407dc83487526c2"),
)
BR_X3_VA = 0x11D5A70
BR_X3_WORD = 0xD61F0060


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def macho_segments(binary: bytes) -> list[tuple[int, int, int]]:
    """Return only file-backed (VM start, VM end, file offset) Mach-O segments."""
    if len(binary) < 32:
        raise ValueError("Mach-O header truncated")
    magic, cpu, _, _, count, commands_size, _, _ = struct.unpack_from("<IiiIIIII", binary)
    if magic != 0xFEEDFACF or cpu != 0x0100000C:
        raise ValueError("Expected 64-bit little-endian ARM64 Mach-O")
    if count > 65536 or commands_size > len(binary) - 32:
        raise ValueError("Invalid load commands")
    cursor = 32
    limit = cursor + commands_size
    segments = []
    for _ in range(count):
        if cursor + 8 > limit:
            raise ValueError("Truncated Mach-O load command")
        cmd, size = struct.unpack_from("<II", binary, cursor)
        if size < 8 or cursor + size > limit:
            raise ValueError("Invalid Mach-O load command size")
        if cmd == 0x19:
            if size < 72:
                raise ValueError("Truncated LC_SEGMENT_64")
            _, _, _, va, vm_size, off, file_size, _, _, _, _ = struct.unpack_from("<II16sQQQQiiII", binary, cursor)
            if file_size > vm_size or off > len(binary) or file_size > len(binary) - off:
                raise ValueError("Invalid segment file mapping")
            if file_size:
                segments.append((va, va + file_size, off))
        cursor += size
    if not segments:
        raise ValueError("No file-backed Mach-O segments")
    return segments


def map_vm(segments: list[tuple[int, int, int]], va: int, end: int) -> int:
    if end <= va:
        raise ValueError("Invalid address range")
    matches = [off + va - a for a, b, off in segments if a <= va and end <= b]
    if len(matches) != 1:
        raise ValueError("Address range not uniquely mapped")
    return matches[0]


def inspect(binary: bytes, metadata: bytes, *, framework_sha: str = FRAMEWORK_SHA, metadata_sha: str = METADATA_SHA) -> dict:
    if sha256(binary) != framework_sha:
        raise ValueError("UnityFramework SHA-256 mismatch: not pinned original")
    if sha256(metadata) != metadata_sha:
        raise ValueError("IL2CPP metadata SHA-256 mismatch: not pinned original")
    if len(metadata) < 8 or struct.unpack_from("<II", metadata) != (0xFAB11BAF, 27):
        raise ValueError("Not supported IL2CPP metadata v27")
    segments = macho_segments(binary)
    results = []
    for name, a, b, expected in METHODS:
        pos = map_vm(segments, a, b)
        if sha256(binary[pos:pos + b - a]) != expected:
            raise ValueError("Original method body SHA-256 mismatch: " + name)
        results.append({"method": name, "start_va": hex(a), "end_va_exclusive": hex(b), "body_sha256_verified": True})
    pos = map_vm(segments, BR_X3_VA, BR_X3_VA + 4)
    if struct.unpack_from("<I", binary, pos)[0] != BR_X3_WORD:
        raise ValueError("BR x3 instruction witness mismatch")
    return {"status": "PASS", "classification": "private static provenance ONLY; NOT callable Android game code",
            "source": "original iOS v1.4.1 build93", "metadata_version": 27,
            "framework_sha256": framework_sha, "metadata_sha256": metadata_sha,
            "verified_methods": results, "branch_site": hex(BR_X3_VA), "branch_form_verified": "BR x3",
            "runtime_receiver_proven": False, "vtable_target_proven": False,
            "native_abi_proven": False, "gameplay_proven": False}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--unityframework", type=Path, required=True, help="private local original; never upload")
    p.add_argument("--metadata", type=Path, required=True, help="private local original; never upload")
    p.add_argument("--report", type=Path, help="optional safe status-only JSON")
    args = p.parse_args()
    try:
        result = inspect(args.unityframework.read_bytes(), args.metadata.read_bytes())
        code = 0
    except (OSError, ValueError) as exc:
        result = {"status": "BLOCKED", "classification": "source validation only", "error": str(exc),
                  "runtime_receiver_proven": False, "gameplay_proven": False}
        code = 2
    safe = json.dumps(result, indent=2, sort_keys=True)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(safe + "\n", encoding="utf-8")
    print(safe)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
