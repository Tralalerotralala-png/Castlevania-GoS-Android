#!/usr/bin/env python3
"""Fail-closed source-locked IL2CPP v27 virtual input slot proof.

Use only with a privately held 1.4.1 build93 UnityFramework + metadata.
Never publish original files or raw dumps. This proves *static candidates*, not a
captured receiver, MethodInfo pointer, native ABI, Android call or gameplay.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from verify_ios141_source_contract import (
    FRAMEWORK_SHA, METADATA_SHA, inspect as source_inspect,
    macho_segments, map_vm,
)

# Each witness is an observed *instruction identity* in the authenticated
# method body, not a portable C++ object-layout or callable function address.
INSTRUCTION_WITNESSES = (
    (0x11D5A4C, 0xF9405C08, "load static_fields at Il2CppClass + 0xb8"),
    (0x11D5A50, 0xF9400100, "load first static field activeInput"),
    (0x11D5A58, 0xF9400008, "load receiver klass"),
    (0x11D5A5C, 0xA95C8903, "load method pointer and metadata at klass + 0x1c8"),
    (0x11D5A60, 0xAA1303E1, "forward managed name in x1"),
    (0x11D5A70, 0xD61F0060, "tail branch through x3"),
)

# Public contract: class, metadata token, method index and slot, not game code.
EXPECTED = (
    ("CrossPlatformInputManager", "UnityStandardAssets.CrossPlatformInput", 0x06000A6D, 0xFFFF),
    ("VirtualInput", "UnityStandardAssets.CrossPlatformInput", 0x06000AC0, 9),
    ("MobileInput", "UnityStandardAssets.CrossPlatformInput.PlatformSpecific", 0x06000ACD, 9),
    ("StandaloneInput", "UnityStandardAssets.CrossPlatformInput.PlatformSpecific", 0x06000AE0, 9),
)


def virtual_slot(metadata: bytes, *, source_locked: bool = True) -> dict:
    """Return only fixed-whitelist G3 facts. No arbitrary source text emitted."""
    if source_locked and hashlib.sha256(metadata).hexdigest() != METADATA_SHA:
        raise ValueError("metadata SHA-256 mismatch: not pinned original")
    if len(metadata) < 256 or struct.unpack_from("<II", metadata) != (0xFAB11BAF, 27):
        raise ValueError("not supported IL2CPP v27 metadata")

    def section(header_at: int, stride: int, label: str) -> tuple[int, int]:
        start, size = struct.unpack_from("<II", metadata, header_at)
        if size % stride or start < 256 or start > len(metadata) or size > len(metadata) - start:
            raise ValueError("invalid " + label + " table bounds or stride")
        return start, size // stride

    str_start, str_size = section(24, 1, "strings")
    methods_start, method_count = section(48, 32, "methods")
    fields_start, field_count = section(96, 12, "fields")
    vtable_start, vtable_count = section(144, 4, "vtable")
    types_start, type_count = section(160, 88, "types")
    if type_count > 500000 or method_count > 1000000 or vtable_count > 1000000:
        raise ValueError("implausible metadata table cardinality")

    def name_at(index: int) -> str:
        if index < 0 or index >= str_size:
            raise ValueError("metadata string index out of range")
        at = str_start + index
        end = metadata.find(b"\x00", at, min(str_start + str_size, at + 512))
        if end < 0:
            raise ValueError("metadata string unterminated or oversized")
        try:
            return metadata[at:end].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("invalid UTF-8 metadata name") from exc

    wanted = {(name, ns): (token, slot) for name, ns, token, slot in EXPECTED}
    types: dict[str, tuple[int, tuple[int, ...]]] = {}
    for index in range(type_count):
        at = types_start + index * 88
        name_index, ns_index = struct.unpack_from("<II", metadata, at)
        if name_index >= str_size or ns_index >= str_size:
            raise ValueError("type name index out of bounds")
        name = name_at(name_index)
        if name not in {x[0] for x in EXPECTED}:
            continue
        ns = name_at(ns_index)
        if (name, ns) not in wanted:
            continue
        if name in types:
            raise ValueError("ambiguous duplicated input class identity")
        types[name] = (index, struct.unpack_from("<16I8H2I", metadata, at))
    if len(types) != len(EXPECTED):
        raise ValueError("missing original input class identity")

    def method_at(index: int) -> tuple[int, ...]:
        if index < 0 or index >= method_count:
            raise ValueError("method index out of bounds")
        return struct.unpack_from("<IiiiiIHHHH", metadata, methods_start + index * 32)

    methods = {}
    for name, ns, token, slot in EXPECTED:
        type_index, t = types[name]
        first, count = t[9], t[16]
        if count == 0 or first > method_count or count > method_count - first:
            raise ValueError("invalid method range for " + name)
        matches = [(i, m) for i in range(first, first + count)
                   if (m := method_at(i))[1] == type_index and name_at(m[0]) == "SetButtonDown"]
        if len(matches) != 1:
            raise ValueError("missing or ambiguous SetButtonDown for " + name)
        i, method = matches[0]
        if method[5] != token or method[8] != slot or method[9] != 1:
            raise ValueError("SetButtonDown token/slot/arity mismatch: " + name)
        methods[name] = i

    # Source metadata confirms CrossPlatformInputManager's *first* static field
    # is activeInput. The companion instruction explicitly reads offset 0 of
    # static_fields; neither fact proves which concrete class owns the instance.
    _, manager = types["CrossPlatformInputManager"]
    if manager[18] < 1 or manager[8] >= field_count:
        raise ValueError("activeInput field is missing")
    active_field_name, _, _ = struct.unpack_from("<IiI", metadata, fields_start + manager[8] * 12)
    if name_at(active_field_name) != "activeInput":
        raise ValueError("activeInput is not first declared field")

    _, base = types["VirtualInput"]
    for concrete in ("MobileInput", "StandaloneInput"):
        _, t = types[concrete]
        if t[4] != base[2]:
            raise ValueError(concrete + " does not derive from VirtualInput")
        start, count = t[14], t[21]
        if count <= 9 or start > vtable_count or count > vtable_count - start:
            raise ValueError("virtual slot 9 not present for " + concrete)
        encoded = struct.unpack_from("<I", metadata, vtable_start + (start + 9) * 4)[0]
        # IL2CPP v27 EncodedMethodIndex: 0x60000000 | (method_index<<1) | 1
        if encoded != (0x60000001 | methods[concrete] << 1):
            raise ValueError("virtual slot 9 override is not authenticated: " + concrete)

    return {
        "status": "PASS", "classification": "source-authenticated STATIC method candidates ONLY",
        "manager_field": "CrossPlatformInputManager.activeInput (first static field)",
        "virtual_base_method": "VirtualInput.SetButtonDown",
        "slot_index": 9,
        "concrete_overrides": [
            {"method": name + ".SetButtonDown", "token": hex(token), "slot": 9}
            for name, _, token, _ in EXPECTED[2:]
        ],
        "runtime_concrete_type_identified": False,
        "runtime_pointer_or_methodinfo_captured": False,
        "android_game_method_executed": False,
    }


def inspect_dispatch(binary: bytes, metadata: bytes) -> dict:
    source_inspect(binary, metadata)  # fail closed on both private file hashes and 3 body hashes
    dispatch = virtual_slot(metadata)
    segments = macho_segments(binary)
    for va, word, identity in INSTRUCTION_WITNESSES:
        at = map_vm(segments, va, va + 4)
        if struct.unpack_from("<I", binary, at)[0] != word:
            raise ValueError("source dispatch instruction mismatch: " + identity)
    dispatch["static_receiver_klass_to_slot_proven"] = True
    dispatch["class_static_fields_offset_observed"] = "0xb8"
    dispatch["class_slot_pair_offset_observed"] = "0x1c8"
    dispatch["class_vtable_base_offset_inferred"] = "0x138"
    dispatch["note"] = "slot index 9 authenticated; dynamic receiver/selected implementation unproven"
    return dispatch


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unityframework", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--report", type=Path, help="optional SAFE status-only JSON; no source bytes")
    args = parser.parse_args()
    try:
        result = inspect_dispatch(args.unityframework.read_bytes(), args.metadata.read_bytes())
        exit_code = 0
    except (ValueError, OSError) as exc:
        result = {"status": "BLOCKED", "classification": "no playable-game claim", "error": str(exc)}
        exit_code = 2
    report = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding="utf-8")
    print(report, end="")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
