"""Build the private standalone APK from the local V6 APK and verified asset pack."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from verify_packaged_unity_native import inspect, preflight_game_elf, zipalign_flags
ROOT = Path(os.environ["GOS_PRIVATE_ROOT"])
HOST = Path(os.environ["GOS_UNITY_EXPORT"])
PLAYER = Path(os.environ["GOS_ANDROID_PLAYER"])
TOOLS = PLAYER / "SDK/build-tools/30.0.2"
JAVA = PLAYER / "OpenJDK/bin"
PLATFORM = PLAYER / "SDK/platforms/android-30/android.jar"
BASE = Path(os.environ["GOS_BASE_APK"])
PACK = Path(os.environ["GOS_ASSET_PACK"])
IMAGE = ROOT / "ios142/extracted/UnityFramework"
NS = "{http://schemas.android.com/apk/res/android}"
PKG = "org.gosrecomp.unityhostprobe"

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def run(*args):
    subprocess.run([str(x) for x in args], check=True)

def select_zipalign(page_size, override):
    if override is not None:
        candidates = [override]
    elif page_size == 4096:
        candidates = [TOOLS / "zipalign.exe"]
    else:
        candidates = sorted((PLAYER / "SDK/build-tools").glob("*/zipalign.exe"), reverse=True)
    for candidate in candidates:
        if not candidate.is_file():
            continue
        if page_size == 4096:
            return candidate
        try:
            help_result = subprocess.run([str(candidate), "-h"], capture_output=True,
                                         text=True, errors="replace", timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if re.search(r"(?<!\S)-P(?=\s|$)", help_result.stdout + "\n" + help_result.stderr):
            return candidate
    raise ValueError("The requested native page size needs a compatible SDK zipalign tool. "
                     "For 16 KiB, select modern Android build-tools with --zipalign.")

def build_manifest(tmp):
    ET.register_namespace("android", NS[1:-1])
    launcher = ET.parse(HOST / "launcher/src/main/AndroidManifest.xml").getroot()
    lib = ET.parse(HOST / "unityLibrary/src/main/AndroidManifest.xml").getroot()
    app = launcher.find("application")
    app.set(NS+"name", "org.gosrecomp.local.GameApplication")
    app.set(NS+"label", "Castlevania: Grimoire of Souls")
    app.set(NS+"appCategory", "game")
    app.set(NS+"isGame", "true")
    app.set(NS+"largeHeap", "true")
    for node in lib:
        if node.tag != "application":
            launcher.append(node)
    for node in lib.find("application"):
        app.append(node)
    unity = app.find("activity")
    unity.set(NS+"exported", "false")
    unity.set(NS+"configChanges", "mcc|mnc|locale|touchscreen|keyboard|keyboardHidden|navigation|orientation|screenLayout|uiMode|screenSize|smallestScreenSize|layoutDirection|density|fontScale")
    entry = ET.SubElement(app, "activity", {NS+"name":"org.gosrecomp.local.PrepareActivity", NS+"exported":"true",
        NS+"screenOrientation":"sensorLandscape", NS+"theme":"@android:style/Theme.Material.NoActionBar.Fullscreen",
        NS+"configChanges":"mcc|mnc|locale|touchscreen|keyboard|keyboardHidden|navigation|orientation|screenLayout|uiMode|screenSize|smallestScreenSize|layoutDirection|density|fontScale", NS+"launchMode":"singleTop"})
    filt = unity.find("intent-filter")
    unity.remove(filt)
    entry.append(filt)
    for node in app.findall("meta-data"):
        if node.get(NS+"name") == "unity.build-id":
            node.set(NS+"value", os.environ["GOS_UNITY_BUILD_ID"])
    manifest = tmp / "AndroidManifest.xml"
    ET.ElementTree(launcher).write(manifest, encoding="utf-8", xml_declaration=True)
    compiled = tmp / "resources.zip"
    linked = tmp / "manifest.apk"
    run(TOOLS/"aapt2.exe", "compile", "--dir", HOST/"launcher/src/main/res", "-o", compiled)
    run(TOOLS/"aapt2.exe", "link", "-o", linked, "-I", PLATFORM, "--manifest", manifest,
        "--min-sdk-version", "26", "--target-sdk-version", "30", "--version-code", "1",
        "--version-name", "1.4.2-local", compiled)
    def ids(apk):
        output = subprocess.check_output([str(TOOLS/"aapt2.exe"), "dump", "resources", str(apk)], text=True)
        return set(re.findall(r"resource (0x[0-9a-f]+ \S+)", output))
    assert ids(BASE) == ids(linked) and ids(linked), "Resource IDs differ"
    with zipfile.ZipFile(linked) as apk:
        return apk.read("AndroidManifest.xml")

def compile_launcher(tmp):
    classes = tmp / "classes"
    classes.mkdir()
    run(JAVA/"javac.exe", "-source", "8", "-target", "8", "-classpath", PLATFORM,
        "-d", classes, *sorted(HERE.glob("*.java")),
        *sorted((HERE.parents[1]/"android/bootstrap/src/main/java/org/gosrecomp/bootstrap").glob("*.java")))
    jar = tmp / "launcher.jar"
    run(JAVA/"jar.exe", "cf", jar, "-C", classes, ".")
    dex = tmp / "dex"
    dex.mkdir()
    run(JAVA/"java.exe", "-cp", TOOLS/"lib/d8.jar", "com.android.tools.r8.D8", "--min-api", "26", "--lib", PLATFORM,
        "--output", dex, jar)
    return (dex / "classes.dex").read_bytes()

def write_apk(args, tmp, manifest, dex):
    unsigned = tmp / "unsigned.apk"
    files = json.loads((PACK / "manifest.json").read_text())["files"]
    files["UnityFramework"] = {"bytes": 83016656, "sha256": "8bf42e69297c290bc84426228f63e50630a4d9fea387b6bd50ed22679fa49a15"}
    assert len(files) == 7599
    overrides = {p.name:p for p in args.bundle}
    matched = set()
    core = {}
    if args.gles:
        for name in ("globalgamemanagers.assets", "sharedassets1.assets"):
            data = bytearray((ROOT / "build-m4/converted_data" / name).read_bytes())
            if struct.unpack_from(">I", data, 8)[0] != 22:
                raise ValueError("Unexpected Unity serialization version")
            platform = data.index(b"2020.3.30f1\x00", 48, 96) + len(b"2020.3.30f1\x00")
            if struct.unpack_from("<I", data, platform)[0] != 9:
                raise ValueError("Unexpected serialized source platform")
            struct.pack_into("<I", data, platform, 13)
            core["assets/bin/Data/" + name] = data
    with zipfile.ZipFile(BASE) as src, zipfile.ZipFile(unsigned, "x", allowZip64=False) as out:
        for e in src.infolist():
            if e.filename.startswith("META-INF/") or e.filename == "AndroidManifest.xml": continue
            if e.filename in {"classes2.dex", "assets/gos-index.tsv"} or e.filename.startswith("assets/gos-payload/"):
                raise ValueError("Source APK already contains a launcher")
            if e.filename in core:
                out.writestr(e, core.pop(e.filename))
                continue
            with src.open(e) as f, out.open(e, "w") as dest:
                shutil.copyfileobj(f, dest, 1024 * 1024)
        out.writestr("AndroidManifest.xml", manifest, zipfile.ZIP_DEFLATED)
        out.writestr("classes2.dex", dex, zipfile.ZIP_DEFLATED)
        if core:
            raise ValueError("Missing core shader resources in base APK")
        rows = []
        for name, ref in sorted(files.items()):
            p = IMAGE if name == "UnityFramework" else ROOT/"build-m3/raw_stage"/name
            if name.startswith("ab/") and p.name in overrides:
                p = overrides[p.name]
                matched.add(p.name)
                ref = {"bytes":p.stat().st_size, "sha256":digest(p)}
            if p.stat().st_size != ref["bytes"]:
                raise ValueError("Wrong staged size: " + name)
            h = hashlib.sha256()
            info = zipfile.ZipInfo("assets/gos-payload/" + name)
            info.compress_type = zipfile.ZIP_DEFLATED if name == "UnityFramework" else zipfile.ZIP_STORED
            with p.open("rb") as f, out.open(info, "w") as dest:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
                    dest.write(chunk)
            if h.hexdigest() != ref["sha256"]:
                raise ValueError("Wrong staged hash: " + name)
            rows.append(f"{h.hexdigest()}\t{ref['bytes']}\t{name}")
        if set(overrides) != matched:
            raise ValueError("Unmatched bundle override")
        out.writestr("assets/gos-index.tsv", "\n".join([str(len(rows)), *rows])+"\n", zipfile.ZIP_DEFLATED)
    return unsigned

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--bundle", type=Path, action="append", default=[])
    p.add_argument("--gles", action="store_true", help="Use the converted GLES post-processing resources in the APK and scene bundles.")
    p.add_argument("--target-page-size", type=int, choices=(4096, 16384), default=4096,
                   help="Require static native compatibility with this page size (default: 4096).")
    p.add_argument("--zipalign", type=Path, help="Optional explicit trusted SDK zipalign executable.")
    args = p.parse_args()
    if args.gles:
        for stem in ("package_7e971", "package_de438"):
            bundle, = (ROOT / "build-m4/converted_ab").glob(stem + "*.ab")
            args.bundle.append(bundle)
    if args.output.exists(): raise FileExistsError(args.output)
    if digest(BASE) != os.environ["GOS_BASE_APK_SHA256"]:
        raise ValueError("V6 input APK differs from tested base")
    count = preflight_game_elf(BASE, page_size=args.target_page_size)
    zipalign = select_zipalign(args.target_page_size, args.zipalign)
    flags = zipalign_flags(args.target_page_size)
    print(f"Preflight: {count} native ELF libraries support {args.target_page_size}-byte pages; device startup not verified.", flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as folder:
        tmp = Path(folder)
        manifest = build_manifest(tmp)
        dex = compile_launcher(tmp)
        print("Compiled Android launcher; packaging game assets.", flush=True)
        unsigned = write_apk(args, tmp, manifest, dex)
        aligned = tmp / "aligned.apk"
        signed = tmp / "signed.apk"
        run(zipalign, *flags, unsigned, aligned)
        signer = [JAVA/"java.exe", "-Xmx1g", "-jar", TOOLS/"lib/apksigner.jar"]
        run(*signer, "sign", "--ks", ROOT/"build-m3/debug.keystore", "--ks-key-alias", "androiddebugkey",
            "--ks-pass", "pass:android", "--key-pass", "pass:android", "--v1-signing-enabled", "false",
            "--v4-signing-enabled", "false", "--out", signed, aligned)
        cert = subprocess.check_output([*map(str, signer), "verify", "--print-certs", str(signed)], text=True)
        if os.environ["GOS_SIGNER_SHA256"] not in cert:
            raise ValueError("APK signer differs from installed build")
        run(zipalign, "-c", *flags, signed)
        audit = inspect(signed, page_size=args.target_page_size, profile="game")
        if audit["status"] != "PASS":
            raise ValueError("Signed APK native page-size audit failed; candidate not published")
        signed.rename(args.output)
    print(f"{args.output} {args.output.stat().st_size} bytes SHA-256 {audit['apk_sha256']}", flush=True)

if __name__ == "__main__":
    main()
