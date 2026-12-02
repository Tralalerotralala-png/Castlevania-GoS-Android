#!/usr/bin/env python3
"""Read-only PRIVATE source verifier for original shared generic input helpers.

Requires user-owned original iOS 1.4.1 build93 UnityFramework and metadata v27.
Only derived identities/counts leave this process; no source bytes/instructions.
A shared generic function address is NOT a captured MethodInfo or Android ABI.
"""
from __future__ import annotations
import argparse
import json
import struct
from pathlib import Path
from verify_ios141_button_registry_graph import inspect as verify_registration_chain
from verify_ios141_active_input import decode_bl
from verify_ios141_source_contract import macho_segments, map_vm

CODE_REG = 0x46AB670
META_REG = 0x47D0400
# site, branch kind, compiled generic target, pointer index, original MethodDef index,
# metadata method name, declaring class, namespace, original token.
HELPERS = (
    (0x12F2014, "BL", 0x2B7B0DC, 8555, 12202, "ContainsKey", "Dictionary\x602", "System.Collections.Generic", 0x06002FAB),
    (0x12F2038, "BL", 0x2B7AE58, 8873, 12197, "Add", "Dictionary\x602", "System.Collections.Generic", 0x06002FA6),
    (0x12F2078, "B", 0x31E9AEC, 38339, 12417, "Add", "List\x601", "System.Collections.Generic", 0x06003082),
)


def qword(binary, segments, va):
    return struct.unpack_from("<Q", binary, map_vm(segments, va, va + 8))[0]


def read_registration_tables(binary, segments, code_reg=CODE_REG, meta_reg=META_REG):
    """Return 3 bounded (count, file offset) tables from generated registrations."""
    descriptors = (
        (qword(binary, segments, code_reg + 0x10), qword(binary, segments, code_reg + 0x18), 8),
        (qword(binary, segments, meta_reg + 0x20), qword(binary, segments, meta_reg + 0x28), 12),
        (qword(binary, segments, meta_reg + 0x40), qword(binary, segments, meta_reg + 0x48), 12),
    )
    out = []
    for n, va, size in descriptors:
        if not 1 <= n <= 200000:
            raise ValueError("untrusted or unbounded registration count")
        out.append((n, map_vm(segments, va, va + n * size)))
    return out


def find_method_def_users(binary, pointer_table, method_map, specs, target):
    """MethodDef indices using this shared generic compiled pointer.

    Some unrelated original method definitions can share generic compiled
    code. Never infer the exact callsite type arguments from pointer equality.
    """
    p_count, p_offset = pointer_table
    matches = [i for i in range(p_count)
               if struct.unpack_from("<Q", binary, p_offset + 8 * i)[0] == target]
    if len(matches) != 1:
        raise ValueError("generic pointer address absent or ambiguous")
    index = matches[0]
    m_count, m_offset = method_map
    s_count, s_offset = specs
    users = []
    for j in range(m_count):
        spec_index, pointer_index, _ = struct.unpack_from("<iii", binary, m_offset + j * 12)
        if pointer_index != index:
            continue
        if not 0 <= spec_index < s_count:
            raise ValueError("bad generated MethodSpec index")
        method_def_index = struct.unpack_from("<i", binary, s_offset + spec_index * 12)[0]
        if method_def_index < 0:
            raise ValueError("negative MethodDef index")
        users.append(method_def_index)
    if not users:
        raise ValueError("compiled pointer missing MethodSpec users")
    return index, users


def verify_methoddef(metadata, index, method, declaring, namespace, token):
    if len(metadata) < 256 or struct.unpack_from("<II", metadata) != (0xFAB11BAF, 27):
        raise ValueError("invalid IL2CPP metadata version")
    tables = []
    for hdr, stride in ((24, 1), (48, 32), (160, 88)):
        start, size = struct.unpack_from("<II", metadata, hdr)
        if start < 256 or start > len(metadata) or size > len(metadata) - start or size % stride:
            raise ValueError("invalid metadata table bounds")
        tables.append((start, size // stride))
    (strings, string_count), (methods, method_count), (types, type_count) = tables
    if index < 0 or index >= method_count:
        raise ValueError("MethodDef index outside metadata")
    def name(idx):
        if idx < 0 or idx >= string_count:
            raise ValueError("metadata name offset outside table")
        off = strings + idx
        end = metadata.find(b"\0", off, min(strings + string_count, off + 512))
        if end < 0:
            raise ValueError("metadata name unterminated")
        return metadata[off:end].decode("utf-8")
    name_index, declaring_type, _, _, _, original_token = struct.unpack_from(
        "<IiiiiI", metadata, methods + index * 32
    )
    if not 0 <= declaring_type < type_count:
        raise ValueError("declaring type outside metadata")
    type_name, type_namespace = struct.unpack_from("<II", metadata, types + declaring_type * 88)
    if (name(name_index), name(type_name), name(type_namespace), original_token) != (
            method, declaring, namespace, token):
        raise ValueError("original generic MethodDef identity mismatch")


def decode_direct(pc, word, kind):
    if kind == "BL":
        return decode_bl(pc, word)
    if kind != "B" or word & 0xFC000000 != 0x14000000:
        raise ValueError("expected original AArch64 B instruction")
    displacement = word & 0x03FFFFFF
    if displacement & 0x02000000:
        displacement -= 0x04000000
    return pc + displacement * 4


def inspect(binary, metadata):
    verify_registration_chain(binary, metadata)  # exact private source hashes
    segments = macho_segments(binary)
    pointer_table, generic_map, specs = read_registration_tables(binary, segments)
    if (pointer_table[0], generic_map[0], specs[0]) != (0x128D4, 0x19B93, 0x1AD41):
        raise ValueError("source-locked generic registration counts changed")
    results = []
    for site, kind, target, pointer_idx, method_idx, name, declaring, namespace, token in HELPERS:
        word = struct.unpack_from("<I", binary, map_vm(segments, site, site + 4))[0]
        if decode_direct(site, word, kind) != target:
            raise ValueError("original helper direct target mismatch")
        observed_index, users = find_method_def_users(
            binary, pointer_table, generic_map, specs, target
        )
        if observed_index != pointer_idx or method_idx not in users:
            raise ValueError("original generic MethodSpec association mismatch")
        verify_methoddef(metadata, method_idx, name, declaring, namespace, token)
        results.append({
            "helper": declaring + "." + name,
            "original_unslid_iOS_VA": hex(target),
            "original_methoddef_token": hex(token),
            "generic_code_pointer_index": observed_index,
            "matching_methodspec_count": users.count(method_idx),
            "shared_pointer_methodspec_count": len(users),
            "additional_methoddef_aliases": any(x != method_idx for x in users),
            "callsite_generic_instantiation_proven": False,
        })
    return {
        "status": "PASS",
        "classification": "original PRIVATE STATIC shared generic function associations",
        "verified_helpers": results,
        "exact_generic_type_arguments_proven": False,
        "live_methodinfo_or_receiver_proven": False,
        "complete_native_ABI_proven": False,
        "android_original_game_method_executed": False,
        "gameplay_proven": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unityframework", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--report", type=Path, help="optional SAFE status JSON")
    args = parser.parse_args()
    try:
        result = inspect(args.unityframework.read_bytes(), args.metadata.read_bytes())
        code = 0
    except (OSError, ValueError, UnicodeError, struct.error) as exc:
        result = {"status": "BLOCKED", "error": str(exc), "android_original_game_method_executed": False}
        code = 2
    safe = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(safe, encoding="utf-8")
    print(safe, end="")
    return code

if __name__ == "__main__":
    raise SystemExit(main())
