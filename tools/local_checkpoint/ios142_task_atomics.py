"""Repair exclusive counter updates in the iOS 1.4.2 SPFX task driver."""
from hashlib import sha256


# Normalized source digests identify the reviewed private iOS 1.4.2 units.
# The sites are the load-exclusive instructions of the task ticket/completion loops.
TASK_UNITS = {
    "recomp_000": ("392f8a36876e6f3c5886da982a18ec755d6259a0bfceee0dafca9c8b509b5cab", (0xf50378, 0xf503a8)),
    "recomp_001": ("be192eed63f59ccd1d4baf4c8c0ea0654356c287a500078f0ea7a0764ef42b0e", (0xf503f0, 0xf50420)),
    "recomp_002": ("e065a1514f9393273da1bc83550e9964100bfbed3c01408eb968a5e0d95bbda0", (0xf50500, 0xf50530)),
    "recomp_003": ("035329c676f11fe6cbb68ab8bd8b6246486a9d1bf8d6b3ad58febcf67ef7dff0", (0xf50598,)),
    "recomp_010": ("e660192923eaae5a611e9943e03f7daf60b70cbdaaa84c75c01045fe2c8d1131", (0xf4feb0, 0xf4fee0, 0xf4ff04)),
    "recomp_015": ("a8e480b2162ee88e4e1a50384da8abb5b9d819c59a3b4465414568a74c656d5f", (0xf50304,)),
}


def bind_task_atomics(unit, source):
    digest, sites = TASK_UNITS[unit]
    if sha256(source.encode()).hexdigest() != digest:
        raise ValueError(f"Recheck iOS 1.4.2 SPFX task translation in {unit}")
    for address in sites:
        begin = source.index(f"    // {address:x}: ldaxr ")
        end = source.index(f"    // {address + 12:x}: cbnz ", begin)
        lines = source[begin:end].splitlines(keepends=True)
        op = "sub" if ": sub " in lines[2] else "add"
        # fetch returns the old value. Keep the generated guest arithmetic and
        # the successful store's status write so all live registers match.
        lines[1] = lines[1].replace("__atomic_load_n", f"__atomic_fetch_{op}").replace(
            "__ATOMIC_ACQUIRE", "1u, __ATOMIC_ACQ_REL")
        _, status = lines[5].split("; ", 1)
        lines[5] = "    " + status
        source = source[:begin] + "".join(lines) + source[end:]
    return source
