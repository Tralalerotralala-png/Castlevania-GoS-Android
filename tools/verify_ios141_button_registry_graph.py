#!/usr/bin/env python3
"""Source-lock the original iOS 1.4.1 build93 button *registration* call chain.

Only private owner-supplied UnityFramework + global-metadata.dat may be read.
Emit derived class/method identities and hashes, never game instructions/bytes.
Proves a STATIC chain only: native imports/IL2CPP managed objects not ported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from verify_ios141_codegen_module import (
    inspect_codegen, firstpass_metadata_range, read_module_table,
    read_original_method_va, FIRSTPASS_NAME,
)
from verify_ios141_source_contract import macho_segments, map_vm

# Original firstpass MethodDefinition indices, metadata tokens, and SHA-locked
# method-body spans, all unslid iOS VAs. NO code bytes are embedded.
METHODS = (
    ("MobileInput.SetButtonDown", 50217, 0x06000ACD, 0x1291520, 0x12915C4, "ddfb252b5bcadb6aea93fac286456b702f32fe45e26cb4a8bb03d13e8d230509"),
    ("MobileInput.AddButton", 50214, 0x06000ACA, 0x129134C, 0x12913E4, "3354aada4819b17f7bba247a0ac994f06fb045cb0ecd9bde075d7aacfa21f46c"),
    ("VirtualButton..ctor", 50147, 0x06000A87, 0x1213F64, 0x1213FBC, "4b5ed372fad8ebd4a4e0654989c7ac93bec9aa14b7f80f861a2ebfef83e2295b"),
    ("CrossPlatformInputManager.RegisterVirtualButton", 50110, 0x06000A62, 0x11E548C, 0x11E550C, "0e79137a2cc9d2e3b2ae63a7fd6712d43a5eeee6e221db72ff8a479717db91d1"),
    ("VirtualInput.RegisterVirtualButton", 50192, 0x06000AB4, 0x12F1FA8, 0x12F2080, "d16a2fbb116b3f8b34d8977ad42ff4fe9b0e5e5f025d724956f9784b1b642f57"),
)

# Four source-authenticated direct transitions; import/callee closure beyond
# the last method is NOT claimed. The original B/BL opcode is checked, too.
EDGES = (
    (0x1291588, "BL", 0x129134C, "MobileInput.SetButtonDown -> MobileInput.AddButton"),
    (0x12913B0, "BL", 0x1213F64, "MobileInput.AddButton -> VirtualButton..ctor"),
    (0x12913E0, "B",  0x11E548C, "MobileInput.AddButton -> CrossPlatformInputManager.RegisterVirtualButton"),
    (0x11E5504, "B",  0x12F1FA8, "CrossPlatformInputManager.RegisterVirtualButton -> VirtualInput.RegisterVirtualButton"),
)

EXPECTED_FIELDS = (
    "<virtualMousePosition>k__BackingField",
    "m_VirtualAxes",
    "m_VirtualButtons",
    "m_AlwaysUseVirtual",
)


def branch_target(pc: int, opcode: int, kind: str) -> int:
    prefix = {"B": 0x14000000, "BL": 0x94000000}.get(kind)
    if prefix is None:
        raise ValueError("unsupported branch kind")
    if opcode & 0xFC000000 != prefix:
        raise ValueError("original branch kind mismatch")
    imm26 = opcode & 0x03FFFFFF
    if imm26 & 0x02000000:
        imm26 -= 0x04000000
    return pc + imm26 * 4


def check_edges(opcodes: dict[int, int]) -> list[dict]:
    out = []
    for pc, kind, target, label in EDGES:
        if pc not in opcodes:
            raise ValueError("missing source branch witness at " + hex(pc))
        if branch_target(pc, opcodes[pc], kind) != target:
            raise ValueError("source branch target mismatch: " + label)
        out.append({"edge": label, "branch_site": hex(pc), "target_va": hex(target), "branch_kind": kind})
    return out


def virtual_input_fields(metadata: bytes) -> tuple[str, ...]:
    if len(metadata) < 256 or struct.unpack_from("<II", metadata) != (0xFAB11BAF, 27):
        raise ValueError("not supported IL2CPP metadata v27")
    def section(h: int, stride: int) -> tuple[int, int]:
        first, size = struct.unpack_from("<II", metadata, h)
        if first < 256 or size % stride or first > len(metadata) or size > len(metadata) - first:
            raise ValueError("invalid metadata section bounds")
        return first, size // stride

    names_first, names_size = section(24, 1)
    types_first, type_count = section(160, 88)
    fields_first, field_count = section(96, 12)

    def name(index: int) -> str:
        if index < 0 or index >= names_size:
            raise ValueError("metadata string index outside table")
        start = names_first + index
        end = metadata.find(b"\x00", start, min(start + 512, names_first + names_size))
        if end < 0:
            raise ValueError("unterminated metadata string")
        try:
            return metadata[start:end].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("invalid metadata UTF-8") from exc

    matches = []
    for i in range(type_count):
        row = struct.unpack_from("<16I8H2I", metadata, types_first + i * 88)
        if name(row[0]) != "VirtualInput" or name(row[1]) != "UnityStandardAssets.CrossPlatformInput":
            continue
        first_field, number = row[8], row[18]
        if number != len(EXPECTED_FIELDS) or first_field > field_count or number > field_count - first_field:
            raise ValueError("VirtualInput field range/count mismatch")
        actual = tuple(name(struct.unpack_from("<I", metadata, fields_first + 12 * k)[0])
                       for k in range(first_field, first_field + number))
        matches.append(actual)
    if matches != [EXPECTED_FIELDS]:
        raise ValueError("VirtualInput.m_VirtualButtons field order is not source-authenticated")
    return matches[0]


def inspect(binary: bytes, metadata: bytes) -> dict:
    inspect_codegen(binary, metadata)  # strong SHA locks, previous 3 body hashes, slot 9, module
    fields = virtual_input_fields(metadata)
    first, count = firstpass_metadata_range(metadata)
    table = read_module_table(binary, FIRSTPASS_NAME, count)
    segs = macho_segments(binary)
    methods_off, methods_size = struct.unpack_from("<II", metadata, 48)
    out = []
    for label, idx, token, start, end, wanted_sha in METHODS:
        if idx < 0 or idx >= methods_size // 32:
            raise ValueError("original method index outside metadata")
        if struct.unpack_from("<I", metadata, methods_off + idx * 32 + 20)[0] != token:
            raise ValueError("original method token mismatch: " + label)
        if read_original_method_va(binary, metadata, first, count, idx, table=table) != start:
            raise ValueError("original codegen function address mismatch: " + label)
        off = map_vm(segs, start, end)
        if hashlib.sha256(binary[off:off + (end - start)]).hexdigest() != wanted_sha:
            raise ValueError("original function body hash mismatch: " + label)
        out.append({"method": label, "token": hex(token),
                    "unslid_iOS_start": hex(start), "body_sha256_verified": True})
    opcodes = {pc: struct.unpack_from("<I", binary, map_vm(segs, pc, pc + 4))[0]
               for pc, _, _, _ in EDGES}
    edges = check_edges(opcodes)
    return {"status": "PASS",
            "classification": "PRIVATE static source registration-path evidence ONLY",
            "virtual_input_registry_field": fields[2],
            "verified_methods": out,
            "verified_direct_edges": edges,
            "complete_helper_imports_proven": False,
            "dynamic_managed_receiver_or_methodinfo_proven": False,
            "android_original_game_method_executed": False,
            "gameplay_proven": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unityframework", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--report", type=Path, help="optional status-only JSON")
    args = parser.parse_args()
    try:
        result = inspect(args.unityframework.read_bytes(), args.metadata.read_bytes())
        code = 0
    except (OSError, ValueError) as exc:
        result = {"status": "BLOCKED", "classification": "private static verification only",
                  "error": str(exc), "android_original_game_method_executed": False}
        code = 2
    output = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(output, encoding="utf-8")
    print(output, end="")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
