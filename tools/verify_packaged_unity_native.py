#!/usr/bin/env python3
"""Stream-audit packaged ARM64 ELF and ZIP alignment for 4/16 KiB Android; not device QA."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile

REQUIRED = ("lib/arm64-v8a/libunity.so", "lib/arm64-v8a/libil2cpp.so", "lib/arm64-v8a/libgos_unity_bridge.so")

GAME_REQUIRED = ("lib/arm64-v8a/libunity.so", "lib/arm64-v8a/libil2cpp.so", "lib/arm64-v8a/libmain.so")
HEADER_LIMIT = 128 * 1024


def inspect_elf(data, total_size=None):
    total_size = len(data) if total_size is None else total_size
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4:6] != b"\x02\x01":
        raise ValueError("Expected little-endian ELF64")
    if struct.unpack_from("<HH", data, 16) != (3, 183):
        raise ValueError("Expected AArch64 ET_DYN")
    off = struct.unpack_from("<Q", data, 32)[0]
    size, count = struct.unpack_from("<HH", data, 54)
    if size < 56 or count < 1 or off + size * count > len(data):
        raise ValueError("Malformed ELF program header table")
    aligns = []
    for i in range(count):
        p = off + i * size
        ptype, _, file_off, virtual, _, filesz, memsz, align = struct.unpack_from("<IIQQQQQQ", data, p)
        if ptype == 1:
            if filesz > memsz or file_off + filesz > total_size:
                raise ValueError("Invalid ELF PT_LOAD file or memory extent")
            if align > 1 and (align & (align - 1) or file_off % align != virtual % align):
                raise ValueError("Invalid ELF PT_LOAD alignment or offset congruence")
            aligns.append(align)
    if not aligns:
        raise ValueError("ELF has no PT_LOAD segments")
    return aligns

def zipalign_flags(page_size):
    """Use legacy 4 KiB or modern 16 KiB native alignment, not both."""
    if page_size == 4096:
        return ["-p", "4"]
    if page_size == 16384:
        return ["-P", "16", "4"]
    raise ValueError("Unsupported target page size")


def preflight_game_elf(apk, *, page_size):
    """Reject incompatible input libraries before expensive APK construction.

    Reads bounded ELF headers, not the whole game APK. Final APK audit is
    still required after signing, including the actual ZIP data offsets.
    """
    zipalign_flags(page_size)
    with zipfile.ZipFile(apk) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate APK members")
        native = sorted(n for n in names if n.endswith(".so"))
        if not set(GAME_REQUIRED).issubset(native):
            raise ValueError("Missing required game native libraries")
        if any(not n.startswith("lib/arm64-v8a/") or n.count("/") != 2 for n in native):
            raise ValueError("Non-ARM64 native library packaged")
        incompatible = []
        for name in native:
            info = archive.getinfo(name)
            with archive.open(info) as stream:
                aligns = inspect_elf(stream.read(HEADER_LIMIT), info.file_size)
            if any(a < page_size or a % page_size for a in aligns):
                incompatible.append(name.rsplit("/", 1)[-1])
        if incompatible:
            raise ValueError("Native ELF segments do not support the requested page size: "
                             + ", ".join(incompatible) + ". Rebuild those libraries; ZIP alignment alone cannot fix them.")
        return len(native)


def hash_stream(stream, initial=b""):
    digest = hashlib.sha256(initial)
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            return digest.hexdigest()
        digest.update(chunk)


def inspect(apk, *, page_size=16384, profile="unity-probe", require_stored_native=False):
    if page_size not in (4096, 16384):
        raise ValueError("Unsupported target page size")
    if profile not in ("unity-probe", "game"):
        raise ValueError("Unsupported audit profile")
    required = REQUIRED if profile == "unity-probe" else GAME_REQUIRED
    apk = Path(apk)
    with apk.open("rb") as raw, zipfile.ZipFile(apk) as z:
        apk_size = apk.stat().st_size
        apk_digest = hash_stream(raw)
        names = z.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate APK members")
        native = sorted(n for n in names if n.endswith(".so"))
        if not set(required).issubset(native):
            raise ValueError("Missing Unity native libraries: " + repr(sorted(set(required) - set(native))))
        if any(not n.startswith("lib/arm64-v8a/") or n.count("/") != 2 for n in native):
            raise ValueError("Non-ARM64 native library packaged")
        details = {}
        for name in native:
            info = z.getinfo(name)
            with z.open(info) as stream:
                header = stream.read(HEADER_LIMIT)
                aligns = inspect_elf(header, info.file_size)
                library_digest = hash_stream(stream, header)
            raw.seek(info.header_offset)
            local = raw.read(30)
            if len(local) != 30 or local[:4] != b"PK\x03\x04":
                raise ValueError("Invalid ZIP local header")
            nlen, xlen = struct.unpack_from("<HH", local, 26)
            offset = info.header_offset + 30 + nlen + xlen
            if offset + info.compress_size > apk_size:
                raise ValueError("Invalid ZIP member extent")
            stored = info.compress_type == zipfile.ZIP_STORED
            details[name] = {
                "sha256": library_digest,
                "pt_load_alignments": aligns,
                "elf_4kb_aligned": all(a >= 4096 and a % 4096 == 0 for a in aligns),
                "elf_16kb_aligned": all(a >= 16384 and a % 16384 == 0 for a in aligns),
                "zip_stored": stored,
                "zip_data_offset": offset,
                "zip_4kb_aligned_if_stored": (offset % 4096 == 0) if stored else None,
                "zip_16kb_aligned_if_stored": (offset % 16384 == 0) if stored else None,
            }
    elf4 = all(x["elf_4kb_aligned"] for x in details.values())
    elf16 = all(x["elf_16kb_aligned"] for x in details.values())
    zip4 = all(x["zip_4kb_aligned_if_stored"] is not False for x in details.values())
    zip16 = all(x["zip_16kb_aligned_if_stored"] is not False for x in details.values())
    stored_all = all(x["zip_stored"] for x in details.values())
    aligned = elf4 and zip4 if page_size == 4096 else elf16 and zip16
    compatible = aligned and (stored_all or not require_stored_native)
    return {
        "status": "PASS" if compatible else "FAIL",
        "classification": "Packaged Unity APK native static audit; NOT a device test",
        "apk_sha256": apk_digest,
        "profile": profile,
        "target_page_size_bytes": page_size,
        "native_libraries": details,
        "all_native_libraries_stored": stored_all,
        "native_storage_policy": "require direct-map ZIP_STORED" if require_stored_native else "alignment only; manifest extraction policy not verified",
        "all_native_elf_4kb_alignment": "PASS" if elf4 else "FAIL",
        "all_native_elf_16kb_alignment": "PASS" if elf16 else "FAIL",
        "all_stored_native_zip_4kb_alignment": "PASS" if zip4 else "FAIL",
        "all_stored_native_zip_16kb_alignment": "PASS" if zip16 else "FAIL",
        "complete_16kb_runtime_compatibility": "NOT VERIFIED; Android loader and device runtime not tested",
        "device_test_observed": False,
        "game_ready": False,
    }

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--apk", required=True)
    p.add_argument("--report", required=True)
    p.add_argument("--page-size", type=int, choices=(4096, 16384), default=16384)
    p.add_argument("--profile", choices=("unity-probe", "game"), default="unity-probe")
    p.add_argument("--require-stored-native", action="store_true",
                   help="Require uncompressed native libraries for APKs using extractNativeLibs=false; verify the manifest separately")
    a = p.parse_args()
    report = Path(a.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = inspect(a.apk, page_size=a.page_size, profile=a.profile, require_stored_native=a.require_stored_native)
        code = 0 if result["status"] == "PASS" else 1
    except (OSError, ValueError, zipfile.BadZipFile, struct.error) as exc:
        result = {"status": "BLOCKED", "error": str(exc), "device_test_observed": False, "game_ready": False}
        code = 2
    report.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
    return code

if __name__ == "__main__":
    sys.exit(main())
