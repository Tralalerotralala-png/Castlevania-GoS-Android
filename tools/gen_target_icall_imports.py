#!/usr/bin/env python3
"""Emit target-specific native icall registrations from owner-local analysis.

Compatible with the upstream icall_targets.py JSON and Unity libil2cpp.icalls
catalogue formats. No embedded donor addresses. A generated C++ file contains
private donor-derived addresses and must stay outside Git. Candidate matches
are not proof of ABI correctness: compile and validate against the actual
Unity version. No network, no original binary contents, no upload.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
CPP_NAME = re.compile(rf"{IDENT}(?:::{IDENT})*")
HEADER = re.compile(r"[A-Za-z0-9_./+-]+\.h")


def outside_git(path: Path) -> None:
    """Keep private donor analysis and generated imports outside checkouts."""
    for parent in (path, *path.parents):
        if (parent / ".git").exists() or (parent / ".git").is_symlink():
            raise ValueError("Private import paths must be outside every Git checkout")


def address(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"(?:0x)?[0-9a-fA-F]+", value):
        raise ValueError("Expected a hexadecimal guest address")
    n = int(value, 16)
    if not 0 < n < 2**64 or n % 4:
        raise ValueError("Invalid aligned AArch64 guest address")
    return n


def read_catalogue(text: str) -> dict:
    catalogue = {}
    header = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("/"):
            continue
        if line.startswith(">"):
            header = line[1:].strip()
            if not HEADER.fullmatch(header) or ".." in header.split("/") or header.startswith("/"):
                raise ValueError("Invalid icall catalogue header")
            continue
        managed, cpp = line.rsplit(None, 1)
        if not header or not CPP_NAME.fullmatch(cpp):
            raise ValueError("Unsupported icall catalogue entry; inspect privately")
        entry = (cpp, header)
        if managed in catalogue and catalogue[managed] != entry:
            raise ValueError("Conflicting managed icall catalogue entry")
        catalogue[managed] = entry
    return catalogue


def unique_addresses(mapping: dict) -> dict:
    result = {}
    for key, value in mapping.items():
        n = address(key)
        if n in result:
            raise ValueError("Duplicate normalized guest address")
        result[n] = value
    return result


def emit(catalogue_text: str, targets: dict, policy: dict,
         allow_unresolved: bool = False) -> tuple[str, dict]:
    """Generate source plus non-sensitive counts. Explicit policy is target-local.

    overrides: {hex-address: managed-signature}; exclude: {hex-address: reason}.
    Exclusions mean a target is owned elsewhere, never that it is proven bound.
    """
    catalogue = read_catalogue(catalogue_text)
    if not isinstance(policy, dict) or set(policy) - {"overrides", "exclude"}:
        raise ValueError("Unknown target policy fields")
    targets = unique_addresses(targets)
    overrides = unique_addresses(policy.get("overrides", {}))
    excludes = unique_addresses(policy.get("exclude", {}))
    if set(overrides) & set(excludes):
        raise ValueError("Conflicting override and exclusion")
    if (set(overrides) | set(excludes)) - set(targets):
        raise ValueError("Policy refers to target not present in this analysis")
    if any(not isinstance(reason, str) or not reason.strip() for reason in excludes.values()):
        raise ValueError("Every excluded address requires a local ownership reason")
    bindings = []
    unresolved = 0
    for addr, info in sorted(targets.items()):
        if addr in excludes:
            continue
        candidates = {}
        for candidate in info["candidates"]:
            name, cpp = candidate["managed"], candidate["cpp"]
            if name not in catalogue or catalogue[name][0] != cpp:
                raise ValueError("Analysis and Unity icall catalogue disagree")
            candidates[name] = catalogue[name]
        if addr in overrides:
            name = overrides[addr]
            if name not in candidates:
                raise ValueError("Override must name a candidate in this target's analysis")
            cpp, header = candidates[name]
        elif len(set(candidates.values())) == 1:
            cpp, header = next(iter(candidates.values()))
        else:
            unresolved += 1
            continue
        fn = cpp if cpp.startswith("ves_icall") or "::" not in cpp else "il2cpp::icalls::" + cpp
        bindings.append((addr, fn, header))
    if unresolved and not allow_unresolved:
        raise ValueError(f"{unresolved} ambiguous or missing icall targets; resolve privately or explicitly request a partial boot build")
    lines = ['// OWNER-PRIVATE generated import table. Never commit this file.',
             '#include "il2cpp-config.h"']
    lines += [f'#include "{h}"' for h in sorted({b[2] for b in bindings})]
    lines += ['#include "native_adapter.h"', '', 'namespace recomp {',
              'void RegisterIcallImports() {', '    using native::N;']
    lines += [f'    RegisterImport(0x{a:x}, N<&{fn}>);' for a, fn, _ in bindings]
    lines += ['}', '}', '']
    return "\n".join(lines), {
        "targets": len(targets), "bindings_emitted": len(bindings),
        "excluded_owner_elsewhere_unverified": len(excludes),
        "unresolved": unresolved, "partial": bool(unresolved or excludes),
        "runtime_abi_verified": False, "device_execution_verified": False,
    }


def no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON key")
        obj[key] = value
    return obj


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicate_keys)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, required=True)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--allow-unresolved", action="store_true",
                        help="Explicit incomplete boot experiment; never claim import closure")
    args = parser.parse_args(argv)
    try:
        for p in (args.targets, args.policy, args.out):
            if p is not None:
                if p.is_symlink():
                    raise ValueError("Refuse symlinked private path")
                outside_git(p.resolve())
        if args.out.exists():
            raise ValueError("Refuse overwriting existing private output")
        source, summary = emit(args.catalogue.read_text(encoding="utf-8"),
                               load_json(args.targets),
                               load_json(args.policy) if args.policy else {},
                               args.allow_unresolved)
        with args.out.open("x", encoding="utf-8", newline="\n") as file:
            file.write(source)
        print(json.dumps(summary, sort_keys=True))
        return 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        # No exception detail from arbitrary private JSON/catalogue contents.
        print("BLOCKED: private input, policy or output failed; inspect locally. No import closure claimed.",
              file=sys.stderr)
        if isinstance(exc, ValueError) and re.fullmatch(
                r"\d+ ambiguous or missing icall targets; resolve privately or explicitly request a partial boot build",
                str(exc)):
            print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
