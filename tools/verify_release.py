#!/usr/bin/env python3
"""Fail-closed verification of real Android build outputs; never claims gameplay."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile

EXPECTED_APK_LIBS = {
    "lib/arm64-v8a/libgos_preflight.so": ("Java_org_gosrecomp_diagnostic_MainActivity_nativeStatus",),
    "lib/arm64-v8a/libgos_unity_bridge.so": (
        "JNI_OnLoad",
        "gos_unity_bridge_abi_version",
        "gos_unity_bridge_game_ready",
        "gos_unity_bridge_touch_contract_version",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeTouchContractVersion",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeRecordTouch",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeTouchSnapshot",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeAbiVersion",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeGameReady",
        "gos_unity_bridge_multitouch_contract_version",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeMultiTouchContractVersion",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeRecordMultiTouch",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeCancelAllTouches",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeMultiTouchSnapshot",
        "gos_unity_bridge_g3_input_contract_version",
        "gos_unity_bridge_g3_named_lifecycle_version",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedLifecycleVersion",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonDown",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonUp",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonExit",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3InputVersion",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3RegisterButton",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3BeginFrame",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonDown",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonUp",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3CancelButtons",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ResetButtons",
        "Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonSnapshot",
    ),
}
ALLOWED_NEEDED = {"libc.so", "libm.so", "libdl.so", "liblog.so", "libc++_shared.so"}

def run(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise ValueError("command failed: " + " ".join(map(str, cmd)) + "\n" + p.stdout + "\n" + p.stderr)
    return p.stdout + p.stderr

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def elf64_arm64(data):
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("not little-endian ELF64")
    if struct.unpack_from("<H", data, 16)[0] != 3 or struct.unpack_from("<H", data, 18)[0] != 183:
        raise ValueError("not an AArch64 ET_DYN ELF")
    phoff = struct.unpack_from("<Q", data, 32)[0]
    phentsize = struct.unpack_from("<H", data, 54)[0]
    phnum = struct.unpack_from("<H", data, 56)[0]
    if phnum < 1 or phentsize < 56 or phoff + phentsize * phnum > len(data):
        raise ValueError("invalid ELF program headers")
    loads = []
    for i in range(phnum):
        off = phoff + i * phentsize
        if struct.unpack_from("<I", data, off)[0] == 1:
            align = struct.unpack_from("<Q", data, off + 48)[0]
            if align < 16384 or align % 16384:
                raise ValueError("PT_LOAD p_align does not support 16-KB pages")
            loads.append(align)
    if not loads:
        raise ValueError("ELF has no PT_LOAD segments")
    return loads

def inspect_zip(zippath, expected, readelf, nm, page_aligned=False):
    report = {}
    with zipfile.ZipFile(zippath) as archive:
        members = archive.namelist()
        if len(set(members)) != len(members) or any(p.startswith("/") or ".." in p.split("/") for p in members):
            raise ValueError("unsafe or duplicate archive members")
        if not set(expected).issubset(set(members)):
            raise ValueError("missing native libraries: " + repr(sorted(set(expected) - set(members))))
        native = [p for p in members if p.endswith(".so")]
        if any(not (p.startswith("lib/arm64-v8a/") or p.startswith("jni/arm64-v8a/")) for p in native):
            raise ValueError("non-ARM64 library in artifact")
        for lib, exports in expected.items():
            data = archive.read(lib)
            aligns = elf64_arm64(data)
            info = archive.getinfo(lib)
            if page_aligned and info.compress_type == zipfile.ZIP_STORED:
                # ZIP native-library mapping offset includes the local header and extra field.
                raw = Path(zippath).read_bytes()
                p = info.header_offset
                if raw[p:p+4] != b"PK\x03\x04":
                    raise ValueError("broken ZIP local header")
                name_len, extra_len = struct.unpack_from("<HH", raw, p + 26)
                data_offset = p + 30 + name_len + extra_len
                if data_offset % 16384:
                    raise ValueError("native library ZIP offset is not 16-KB aligned")
            import tempfile
            with tempfile.TemporaryDirectory(prefix="gos-verify-") as d:
                f = Path(d) / Path(lib).name
                f.write_bytes(data)
                dynsym = run(str(nm), "-D", "--defined-only", str(f))
                for symbol in exports:
                    if not re.search(r"\b" + re.escape(symbol) + r"\b", dynsym):
                        raise ValueError("missing defined JNI/C export: " + symbol)
                dynamic = run(str(readelf), "-d", str(f))
                if re.search(r"\bTEXTREL\b", dynamic):
                    raise ValueError("ELF text relocations detected")
                needed = re.findall(r"Shared library:\s*\[([^\]]+)\]", dynamic)
                forbidden = set(needed) - ALLOWED_NEEDED
                if forbidden:
                    raise ValueError("unexpected DT_NEEDED dependencies: " + repr(sorted(forbidden)))
            report[lib] = {"sha256": hashlib.sha256(data).hexdigest(), "load_alignments": aligns, "dt_needed": needed, "exports": list(exports), "zip_compression": info.compress_type}
    return report

def main():
    p = argparse.ArgumentParser()
    for arg in ("app", "test", "aar", "sdk", "out"):
        p.add_argument("--" + arg, required=True)
    args = p.parse_args()
    sdk = Path(args.sdk)
    aapt = sdk / "build-tools/35.0.0/aapt"
    apksigner = sdk / "build-tools/35.0.0/apksigner"
    zipalign = sdk / "build-tools/35.0.0/zipalign"
    ndkbin = sdk / "ndk/27.2.12479018/toolchains/llvm/prebuilt/linux-x86_64/bin"
    readelf = ndkbin / "llvm-readelf"
    nm = ndkbin / "llvm-nm"
    report = {
        "classification": "Android build/static artifacts only; DEVICE NOT TESTED, GAME NOT PLAYABLE",
        "source_identity": "Run27 SHA256 fd6fe4d2bb9e80c64f8090eeb1ccb87465d5df46932ab04779fbd4afc39e9956; initial GitHub core-source CI subset",
        "user_reported_game_target": "iOS 1.4.2 (internal provider profile: ios-1.4.2), Unity 2020.3.30f1 IL2CPP v27",
        "diagnostic_android_package": "org.gosrecomp.touchprobe",
        "diagnostic_version": "0.2-touch",
        "android_device_test": "NOT RUN",
        "files": {},
    }
    try:
        for name, path in (("app", args.app), ("test", args.test), ("aar", args.aar)):
            if not Path(path).is_file():
                raise ValueError("Missing build output: " + path)
            report["files"][name] = {"name": Path(path).name, "sha256": sha(path), "bytes": Path(path).stat().st_size}
        badging = run(str(aapt), "dump", "badging", args.app)
        m = re.search(r"^package:\s+name='([^']+)'\s+versionCode='([^']+)'\s+versionName='([^']+)'", badging, re.M)
        if not m or m.groups() != ("org.gosrecomp.touchprobe", "2", "0.2-touch"):
            raise ValueError("Unexpected diagnostic APK package/version: " + (m.group(0) if m else "<missing>"))
        app_sign = run(str(apksigner), "verify", "--print-certs", args.app)
        test_sign = run(str(apksigner), "verify", "--print-certs", args.test)
        pattern = r"Signer #1 certificate SHA-256 digest:\s*([0-9a-fA-F]{64})"
        app_cert = re.search(pattern, app_sign)
        test_cert = re.search(pattern, test_sign)
        if not app_cert or not test_cert or app_cert.group(1).lower() != test_cert.group(1).lower():
            raise ValueError("APK signing identities missing or different")
        report["debug_signer_cert_sha256"] = app_cert.group(1).lower()
        run(str(zipalign), "-c", "-P", "16", "-v", "4", args.app)
        report["app_native"] = inspect_zip(args.app, EXPECTED_APK_LIBS, readelf, nm, page_aligned=True)
        report["aar_native"] = inspect_zip(args.aar, {
            "jni/arm64-v8a/libgos_unity_bridge.so": EXPECTED_APK_LIBS["lib/arm64-v8a/libgos_unity_bridge.so"]
        }, readelf, nm)
        with zipfile.ZipFile(args.aar) as z:
            if "classes.jar" not in z.namelist():
                raise ValueError("AAR missing classes.jar")
        with zipfile.ZipFile(args.test) as z:
            if not any(n.endswith(".dex") for n in z.namelist()):
                raise ValueError("androidTest APK missing DEX")
        report["static_verification"] = "PASS"
    except Exception as e:
        report["static_verification"] = "FAIL"
        report["error"] = str(e)
        code = 1
    else:
        code = 0
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return code

if __name__ == "__main__":
    sys.exit(main())
