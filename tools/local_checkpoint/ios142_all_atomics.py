# Upgrade ALL remaining ldxr/ldaxr/stxr/stlxr/clrex sites in the iOS 1.4.2 SPFX C++ units
# to real hardware CAS via spfx_exclusive_monitor.h.
from __future__ import annotations

import re

_LOAD_COMMENT = re.compile(r"^\s*//\s*[0-9a-fA-F]+:\s*ld(a)?xr([bh])?\b")
_STORE_COMMENT = re.compile(r"^\s*//\s*[0-9a-fA-F]+:\s*st(l)?xr([bh])?\b")
_CLREX_COMMENT = re.compile(r"^\s*//\s*[0-9a-fA-F]+:\s*clrex\b")

_LOAD_CALL = re.compile(r"__atomic_load_n\(")
_STORE_STMT = re.compile(
    r"__atomic_store_n\((?P<args>.*?)\)\s*;\s*"
    r"(?P<status>(?:c\.x\[\d+\]\s*=\s*(?:uint32_t\(|uint64_t\()?0u?l?l?\)?|\(void\)\([^)]*\)))\s*;"
)


def has_unpatched_exclusives(source: str) -> bool:
    lines = source.splitlines()
    for i, ln in enumerate(lines):
        if _LOAD_COMMENT.match(ln) and i + 1 < len(lines) and "__atomic_load_n(" in lines[i + 1]:
            return True
        if _STORE_COMMENT.match(ln) and i + 1 < len(lines) and "__atomic_store_n(" in lines[i + 1]:
            return True
    return False


def bind_all_exclusive_atomics(source: str) -> tuple[str, int, int]:
    lines = source.splitlines(keepends=True)
    loads = 0
    stores = 0
    clrexes = 0
    i = 0
    while i < len(lines):
        ln = lines[i]
        if _LOAD_COMMENT.match(ln) and i + 1 < len(lines):
            nxt = lines[i + 1]
            if "__atomic_load_n(" in nxt:
                lines[i + 1] = _LOAD_CALL.sub("gos_spfx::loadExclusive(", nxt, count=1)
                loads += 1
                i += 2
                continue
        elif _STORE_COMMENT.match(ln) and i + 1 < len(lines):
            nxt = lines[i + 1]
            m = _STORE_STMT.search(nxt)
            if m:
                status_expr = m.group("status").strip()
                indent = nxt[: len(nxt) - len(nxt.lstrip())]
                eol = "\r\n" if nxt.endswith("\r\n") else ("\n" if nxt.endswith("\n") else "")
                if status_expr.startswith("c.x["):
                    reg = status_expr.split("=", 1)[0].strip()
                    lines[i + 1] = f"{indent}{reg} = gos_spfx::storeExclusive({m.group('args')});{eol}"
                else:
                    lines[i + 1] = f"{indent}(void)gos_spfx::storeExclusive({m.group('args')});{eol}"
                stores += 1
                i += 2
                continue
        elif _CLREX_COMMENT.match(ln):
            if i + 1 >= len(lines) or "gos_spfx::clearExclusive()" not in lines[i + 1]:
                indent = ln[: len(ln) - len(ln.lstrip())]
                eol = "\r\n" if ln.endswith("\r\n") else ("\n" if ln.endswith("\n") else "")
                lines.insert(i + 1, f"{indent}gos_spfx::clearExclusive();{eol}")
                clrexes += 1
                i += 2
                continue
        i += 1

    if loads == 0 and stores == 0 and clrexes == 0:
        return source, 0, 0

    out = "".join(lines)
    if '#include "spfx_exclusive_monitor.h"' not in out:
        out = '#include "spfx_exclusive_monitor.h"\n' + out
    return out, loads, stores
