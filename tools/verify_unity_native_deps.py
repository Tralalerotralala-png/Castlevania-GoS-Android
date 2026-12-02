#!/usr/bin/env python3
"""Audit DT_NEEDED dependency closure of a REAL packaged Unity ARM64 APK.

Static only: successful ELF dependency resolution does not prove dlopen, JNI or
game startup on Android. Uses caller-provided AArch64 readelf (GNU or LLVM) from an Android NDK.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

REQUIRED = {"libunity.so", "libil2cpp.so", "libgos_unity_bridge.so"}
GAME_REQUIRED = {"libunity.so", "libil2cpp.so", "libmain.so"}
# Android platform public native libraries, not APK-bundled app dependencies.
SYSTEM = {
    "libc.so", "libm.so", "libdl.so", "liblog.so", "libandroid.so",
    "libEGL.so", "libGLESv1_CM.so", "libGLESv2.so", "libGLESv3.so",
    "libOpenSLES.so", "libz.so", "libjnigraphics.so", "libmediandk.so",
    "libvulkan.so", "libaaudio.so", "libnativewindow.so", "libsync.so",
}
NEEDED = re.compile(r"\(NEEDED\)\s+Shared library:\s*\[([^\]]+)\]")
SONAME = re.compile(r"\(SONAME\)\s+Library soname:\s*\[([^\]]+)\]")

def parse_dynamic(text):
    names = NEEDED.findall(text)
    if len(names) != len(set(names)):
        raise ValueError("Duplicate DT_NEEDED entries")
    if any("/" in x or "\\" in x or not x.endswith(".so") for x in names):
        raise ValueError("Invalid DT_NEEDED name")
    sonames = SONAME.findall(text)
    if len(sonames) > 1:
        raise ValueError("Multiple DT_SONAME entries")
    return names, sonames[0] if sonames else None

def evaluate(entries, *, profile="unity-probe"):
    if profile not in ("unity-probe", "game"):
        raise ValueError("Unsupported audit profile")
    required = REQUIRED if profile == "unity-probe" else GAME_REQUIRED
    packaged = set(entries)
    if not required.issubset(packaged):
        raise ValueError("Missing required Unity native libraries: " + repr(sorted(required - packaged)))
    report = {}
    unresolved = {}
    for filename, item in sorted(entries.items()):
        needed, soname = parse_dynamic(item["dynamic"])
        if soname and soname != filename:
            raise ValueError(f"DT_SONAME mismatch for {filename}: {soname}")
        missing = sorted(set(needed) - packaged - SYSTEM)
        if missing:
            unresolved[filename] = missing
        report[filename] = {
            "sha256": item["sha256"],
            "dt_needed": needed,
            "dt_soname": soname,
            "packaged_dependencies": sorted(set(needed) & packaged),
            "platform_dependencies": sorted(set(needed) & SYSTEM),
            "unresolved_dependencies": missing,
        }
    if unresolved:
        raise ValueError("Unresolved APK native DT_NEEDED dependencies: " + json.dumps(unresolved, sort_keys=True))
    return report

def hash_stream(stream, dest=None, initial=b""):
    digest = hashlib.sha256(initial)
    if dest is not None:
        dest.write(initial)
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            return digest.hexdigest()
        digest.update(chunk)
        if dest is not None:
            dest.write(chunk)


# GNU-style output is also the default for llvm-readelf. Keep version ownership
# separate from symbol names: two libraries can define the same version name.
SYMBOL = re.compile(r"^\s*\d+:\s+[0-9a-fA-F]+\s+\d+\s+\S+\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+\((\d+)\))?\s*$", re.M)
VERSION_FILE = re.compile(r"\bFile:\s+(\S+)\s+Cnt:\s+\d+")
VERSION_NEED = re.compile(r"\bName:\s+(\S+)\s+Flags:.*?\bVersion:\s+(\d+)")


def readelf_text(readelf, path, *options):
    result = subprocess.run([str(readelf), *options, str(path)], capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise ValueError("readelf could not inspect native ELF")
    return result.stdout


def symbol_rows(symbols):
    if "Symbol table '.dynsym'" not in symbols:
        raise ValueError("readelf dynamic symbol table not found")
    for line in symbols.splitlines():
        match = SYMBOL.fullmatch(line)
        if match:
            yield match.groups()
        elif re.search(r"\bGLOBAL\s+\S+\s+UND\s+\S+@", line):
            raise ValueError("Could not parse strong ELF versioned import")


def versioned_imports(symbols, versions):
    owners = {}
    owner = None
    for line in versions.splitlines():
        if "Version needs section" in line:
            owner = None
        match = VERSION_FILE.search(line)
        if match:
            owner = match[1]
        match = VERSION_NEED.search(line)
        if match and owner:
            index = int(match[2])
            if index in owners:
                raise ValueError("Duplicate ELF version requirement index")
            owners[index] = (owner, match[1])
    imports = set()
    for bind, _, ndx, name, index in symbol_rows(symbols):
        if bind != "GLOBAL" or ndx != "UND" or "@" not in name:
            continue
        symbol, version = name.rsplit("@", 1)
        matches = {value for value in owners.values() if value[1] == version}
        resolved = owners.get(int(index)) if index else next(iter(matches)) if len(matches) == 1 else None
        if not resolved or resolved[1] != version:
            raise ValueError("Could not resolve strong ELF versioned import ownership")
        imports.add((resolved[0], symbol, version))
    return imports


def versioned_exports(symbols):
    return {tuple(name.replace("@@", "@").rsplit("@", 1))
            for bind, vis, ndx, name, _ in symbol_rows(symbols)
            if bind in ("GLOBAL", "WEAK", "UNIQUE") and vis in ("DEFAULT", "PROTECTED")
            and ndx != "UND" and "@" in name}


class ApiStubAudit:
    """Verify public DT_NEEDED libraries and strong versioned imports against one NDK API."""

    def __init__(self, sysroot, api, readelf):
        if not isinstance(api, int) or api < 21:
            raise ValueError("Android ARM64 requires API 21 or newer")
        self.directory = Path(sysroot) / "usr/lib/aarch64-linux-android" / str(api)
        if not self.directory.is_dir():
            raise ValueError(f"NDK ARM64 stub directory missing for API {api}")
        self.api = api
        self.readelf = readelf
        self.exports = {}
        self.checked = {}

    def inspect(self, filename, path, dynamic, packaged):
        needed, _ = parse_dynamic(dynamic)
        platform = set(needed) & SYSTEM
        if platform & packaged:
            raise ValueError(f"Ambiguous packaged platform dependency in {filename}")
        for library in sorted(platform):
            if library not in self.exports:
                stub = self.directory / library
                if not stub.is_file():
                    raise ValueError(f"{filename}: {library} not in NDK ARM64 API {self.api} stubs")
                self.exports[library] = versioned_exports(readelf_text(self.readelf, stub, "-W", "--dyn-syms"))
        count = 0
        if platform:
            imports = versioned_imports(readelf_text(self.readelf, path, "-W", "--dyn-syms"),
                                        readelf_text(self.readelf, path, "-W", "-V"))
            for library, symbol, version in sorted(imports):
                if library not in platform:
                    continue
                if (symbol, version) not in self.exports[library]:
                    raise ValueError(f"{filename}: {library} lacks {symbol}@{version} in NDK ARM64 API {self.api} stubs")
                count += 1
        self.checked[filename] = count

    def report(self):
        return {"android_api": self.api, "platform_libraries_checked": sorted(self.exports),
                "strong_versioned_platform_imports_checked": self.checked,
                "scope": "NDK API stubs only; unversioned imports, weak imports, dlopen/dlsym, private/vendor APIs and runtime not verified"}


def inspect(apk, readelf, *, profile="unity-probe", ndk_sysroot=None, android_api=None):
    apk, readelf = Path(apk), Path(readelf)
    if not apk.is_file() or not readelf.is_file():
        raise ValueError("APK or AArch64 readelf executable missing")
    if (ndk_sysroot is None) != (android_api is None):
        raise ValueError("Supply both NDK sysroot and Android API")
    api_audit = ApiStubAudit(ndk_sysroot, android_api, readelf) if ndk_sysroot is not None else None
    entries = {}
    with zipfile.ZipFile(apk) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate APK ZIP members")
        native = [n for n in names if n.endswith(".so")]
        if not native or any(not n.startswith("lib/arm64-v8a/") or n.count("/") != 2 for n in native):
            raise ValueError("APK contains no ARM64 native libraries or has unsupported ABI")
        packaged = {member.rsplit("/", 1)[-1] for member in native}
        with tempfile.TemporaryDirectory(prefix="gos-native-deps-") as temp:
            for member in native:
                filename = member.rsplit("/", 1)[-1]
                # Fixed scratch filename, never an archive-controlled path.
                path = Path(temp) / "native.so"
                with archive.open(member) as stream, path.open("wb") as dest:
                    header = stream.read(20)
                    if len(header) < 20 or header[:6] != b"\x7fELF\x02\x01" or header[16:20] != b"\x03\x00\xb7\x00":
                        raise ValueError(f"Not AArch64 ELF64 ET_DYN: {member}")
                    digest = hash_stream(stream, dest, header)
                p = subprocess.run([str(readelf), "-d", str(path)], capture_output=True, text=True, timeout=30)
                if p.returncode:
                    raise ValueError(f"readelf failed for {filename}: {p.stderr[-400:]}")
                entries[filename] = {"sha256": digest, "dynamic": p.stdout}
                if api_audit is not None:
                    api_audit.inspect(filename, path, p.stdout, packaged)
                path.unlink()
    with apk.open("rb") as stream:
        apk_digest = hash_stream(stream)
    return {
        "status": "PASS",
        "classification": "Packaged Unity ARM64 DT_NEEDED static closure; NOT runtime/device QA",
        "apk_sha256": apk_digest,
        "profile": profile,
        "native_libraries": evaluate(entries, profile=profile),
        "platform_allowlist": sorted(SYSTEM),
        "api_stub_audit": api_audit.report() if api_audit is not None else "NOT REQUESTED",
        "device_test_observed": False,
        "game_ready": False,
    }

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--apk", required=True)
    p.add_argument("--readelf", required=True, help="Android NDK AArch64 readelf executable (GNU or LLVM)")
    p.add_argument("--report", required=True)
    p.add_argument("--profile", choices=("unity-probe", "game"), default="unity-probe")
    p.add_argument("--ndk-sysroot", help="Android NDK unified sysroot; requires --android-api")
    p.add_argument("--android-api", type=int, help="Exact ARM64 API stub level to audit; requires --ndk-sysroot")
    args = p.parse_args()
    path = Path(args.report)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = inspect(args.apk, args.readelf, profile=args.profile,
                         ndk_sysroot=args.ndk_sysroot, android_api=args.android_api)
        status = 0
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.TimeoutExpired) as e:
        report = {"status": "BLOCKED", "classification": "Native dependency closure not verified",
                  "error": str(e), "device_test_observed": False, "game_ready": False}
        status = 2
    path.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(json.dumps(report, sort_keys=True))
    return status

if __name__ == "__main__":
    sys.exit(main())
