#!/usr/bin/env python3
"""Standalone BYO-IPA Android ARM64 builder for GoSRecomp (Protocol v1)."""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
import zipfile

# APK signing needs classic ZIP records. Their sizes and offsets are unsigned
# 32-bit fields; CPython's conservative default switches at 2 GiB.
zipfile.ZIP64_LIMIT = (1 << 32) - 2
import zlib

from PIL import Image
import UnityPy

if not getattr(sys, "frozen", False):
    _SHADER_DIR = Path(__file__).resolve().parents[1] / "shaders"
    if str(_SHADER_DIR) not in sys.path:
        sys.path.insert(0, str(_SHADER_DIR))

import convert_shaders  # noqa: E402
import convert_shaders_gles3  # noqa: E402
import msl2gles3  # noqa: E402
import msl2hlsl  # noqa: E402

SUPPORTED_PROFILE = "ios-1.4.2"
PUBLIC_PACKAGE = "org.gosrecomp.android"
TARGET_ABI = "arm64-v8a"
OUTPUT_KIND = "game-self-contained-unsigned"
GFX_OPENGLES3 = 11
TARGET_IOS = 9
TARGET_ANDROID = 13
STORED_EXTS = (".ress", ".resource", ".png", ".mp4")
STORED_NAMES = {"resources.arsc", "RuntimeInitializeOnLoads.json"}
CORE_SHADER_RELS = {
    "globalgamemanagers.assets",
    "resources.assets",
    "sharedassets0.assets",
    "sharedassets1.assets",
    "Resources/unity_builtin_extra",
}
if not getattr(sys, "frozen", False):
    sys.path.append(str(Path(__file__).resolve().parents[2] / "android-builder/app/src/main/python"))
from startup_movie import write_movies


def _patch_input_manager_for_android(tree: dict) -> bool:
    """Map Android gamepad face/d-pad buttons into Unity's legacy UI axes."""
    changed = False
    for axis in tree.get("m_Axes", []):
        name = axis.get("m_Name", "")
        if not isinstance(name, str):
            continue
        if name.lower().startswith("submit"):
            positive = axis.get("positiveButton", "")
            alternate = axis.get("altPositiveButton", "")
            if positive != "joystick button 0" and alternate != "joystick button 0":
                # Keep the existing keyboard positive binding (return/enter/
                # button14) and use the alternate slot for Android BUTTON_A.
                axis["altPositiveButton"] = "joystick button 0"
                changed = True
        elif name == "Horizontal":
            if axis.get("altNegativeButton", "") != "joystick button 7":
                axis["altNegativeButton"] = "joystick button 7"
                changed = True
            if axis.get("altPositiveButton", "") != "joystick button 5":
                axis["altPositiveButton"] = "joystick button 5"
                changed = True
        elif name == "Vertical":
            if axis.get("altNegativeButton", "") != "joystick button 6":
                axis["altNegativeButton"] = "joystick button 6"
                changed = True
            if axis.get("altPositiveButton", "") != "joystick button 4":
                axis["altPositiveButton"] = "joystick button 4"
                changed = True
    return changed


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def _write_progress(progress_path: Path | None, fraction: float, message: str) -> None:
    if progress_path is None:
        return
    try:
        _atomic_json(progress_path, {"fraction": max(0.0, min(1.0, float(fraction))), "message": message})
    except Exception:
        pass


def _run(args: list[str | Path]) -> None:
    res = subprocess.run(
        [str(x) for x in args],
        capture_output=True,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"Command failed ({res.returncode}): {Path(str(args[0])).name}\n"
            f"{res.stdout[-1500:]}\n{res.stderr[-1500:]}"
        )


def _pipeline_fingerprint() -> str:
    if getattr(sys, "frozen", False):
        return _sha256_file(Path(sys.executable))
    shader_dir = Path(__file__).resolve().parents[1] / "shaders"
    parts = [Path(__file__).read_bytes()]
    for name in (
        "convert_shaders_gles3.py",
        "convert_shaders.py",
        "gles3_rewrite.py",
        "msl2gles3.py",
        "msl2hlsl.py",
        "shader_blob.py",
    ):
        p = shader_dir / name
        if p.is_file():
            parts.append(p.read_bytes())
    return hashlib.sha256(b"".join(parts)).hexdigest()


def _cache_root(profile_id: str) -> Path:
    override = os.environ.get("GOS_BUILDER_CACHE_DIR")
    if override:
        return Path(override).resolve()
    base = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()))
    return base / "GoSRecomp" / "Setup" / "cache" / profile_id


def _patch_serialized_target_platform_bytes(raw: bytes) -> bytes:
    if len(raw) < 64:
        return raw
    ver, = struct.unpack_from(">I", raw, 8)
    if ver != 22:
        return raw
    nul = raw.find(b"\x00", 0x30, 0x60)
    if nul == -1 or nul + 5 > len(raw):
        return raw
    plat, = struct.unpack_from("<I", raw, nul + 1)
    if plat != TARGET_IOS:
        return raw
    buf = bytearray(raw)
    struct.pack_into("<I", buf, nul + 1, TARGET_ANDROID)
    return bytes(buf)


def _ensure_videodecode_android(raw_builtin: bytes, vda_template_bytes: bytes) -> bytes:
    """Inject Android Hidden/VideoDecodeAndroid (PathID 16003) if missing from donor unity_builtin_extra."""
    env = UnityPy.load(raw_builtin)
    sf = env.file
    if 16003 in sf.objects:
        return raw_builtin
    menv = UnityPy.load(vda_template_bytes)
    src_obj = menv.file.objects.get(16003)
    if src_obj is None:
        raise RuntimeError("Missing Hidden/VideoDecodeAndroid (16003) template in runtime bundle.")
    raw_obj = src_obj.get_raw_data()
    cloned = copy.copy(src_obj)
    cloned.assets_file = sf
    cloned.byte_start = 0
    cloned.byte_size = len(raw_obj)
    cloned.set_raw_data(raw_obj)
    sf.objects[16003] = cloned
    saved = sf.save()
    check = UnityPy.load(saved)
    if 16003 not in check.file.objects:
        raise RuntimeError("Failed to persist Hidden/VideoDecodeAndroid (16003) into unity_builtin_extra.")
    return saved


def _convert_core_shader_asset(src: Path, dst: Path, vda_template_bytes: bytes | None) -> None:
    raw = src.read_bytes()
    env = UnityPy.load(raw)
    convert_shaders_gles3.patch_graphics_settings_if_present(env)
    log = convert_shaders_gles3.collections.Counter()
    for o in env.objects:
        if o.type.name != "Shader":
            continue
        d = o.read()
        if list(d.platforms) == [convert_shaders_gles3.PLATFORM_METAL]:
            convert_shaders_gles3.convert_shader(d, log)
    is_bundle = type(env.file).__name__ == "BundleFile"
    if is_bundle:
        for cab in getattr(env.file, "files", {}).values():
            if hasattr(cab, "_m_target_platform"):
                cab._m_target_platform = TARGET_ANDROID
                cab.target_platform = UnityPy.enums.BuildTarget(TARGET_ANDROID)
                cab.mark_changed()
    saved = env.file.save(packer="lz4") if is_bundle else _patch_serialized_target_platform_bytes(env.file.save())
    if src.name == "unity_builtin_extra":
        if vda_template_bytes is None:
            raise RuntimeError("Missing VideoDecodeAndroid template bytes.")
        saved = _ensure_videodecode_android(saved, vda_template_bytes)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(saved)


def _patch_ggm(src: Path, dst: Path) -> None:
    env = UnityPy.load(src.read_bytes())
    patched = False
    for obj in env.objects:
        if obj.type.name == "BuildSettings":
            tree = obj.read_typetree()
            tree["m_GraphicsAPIs"] = [GFX_OPENGLES3]
            obj.save_typetree(tree)
            patched = True
        elif obj.type.name == "GraphicsSettings":
            gt = obj.read_typetree()
            inc = gt.get("m_AlwaysIncludedShaders", [])
            vda = {"m_FileID": 2, "m_PathID": 16003}
            if vda not in inc:
                inc.append(vda)
                gt["m_AlwaysIncludedShaders"] = inc
                obj.save_typetree(gt)
        elif obj.type.name == "ScriptMapper":
            sm = obj.read_typetree()
            o2n = sm.get("m_Shaders", {}).get("m_ObjectToName", [])
            changed = False
            for idx, pair in enumerate(o2n):
                pptr, sname = pair[0], pair[1]
                if sname == "Hidden/VideoDecodeAndroid" and pptr.get("m_PathID", 0) == 0:
                    o2n[idx] = ({"m_FileID": 2, "m_PathID": 16003}, sname)
                    changed = True
            if changed:
                obj.save_typetree(sm)
        elif obj.type.name == "InputManager":
            tree = obj.read_typetree()
            if _patch_input_manager_for_android(tree):
                obj.save_typetree(tree)
    if not patched:
        raise RuntimeError("BuildSettings missing in globalgamemanagers.")
    saved = _patch_serialized_target_platform_bytes(env.file.save())
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(saved)


def _patch_boot_config(src: Path, dst: Path) -> None:
    lines = [ln.strip() for ln in src.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    required = {"gc-max-time-slice": "3", "hdr-display-enabled": "0",
                "androidRenderOutsideSafeArea": "1"}
    lines = [line for line in lines if line.partition("=")[0].strip() not in required]
    if not any(line.partition("=")[0].strip() == "androidStartInFullscreen" for line in lines):
        lines.append("androidStartInFullscreen=1")
    lines.extend(f"{key}={value}" for key, value in required.items())
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _patch_bundle_or_asset_target_platform(src: Path, dst: Path) -> None:
    raw = src.read_bytes()
    if raw[:7] == b"UnityFS":
        env = UnityPy.load(raw)
        changed = False
        for cab in getattr(env.file, "files", {}).values():
            if hasattr(cab, "_m_target_platform") and getattr(cab, "_m_target_platform", None) == TARGET_IOS:
                cab._m_target_platform = TARGET_ANDROID
                cab.target_platform = UnityPy.enums.BuildTarget(TARGET_ANDROID)
                cab.mark_changed()
                changed = True
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(env.file.save(packer="lz4") if changed else raw)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(_patch_serialized_target_platform_bytes(raw))


def _patch_mainfilelist_txt(src: Path, dst: Path) -> None:
    raw = src.read_bytes()
    j = json.loads(raw.decode("utf-8"))
    changed = False
    for k in ("manifest", "manifestUncompressed", "uncompressed"):
        v = j.get(k)
        if isinstance(v, str) and v.startswith("VW5pdHlGUw"):
            env = UnityPy.load(base64.b64decode(v))
            cab_changed = False
            for cab in getattr(env.file, "files", {}).values():
                if getattr(cab, "_m_target_platform", None) == TARGET_IOS or getattr(cab, "target_platform", None) == TARGET_IOS:
                    cab._m_target_platform = TARGET_ANDROID
                    cab.target_platform = UnityPy.enums.BuildTarget(TARGET_ANDROID)
                    cab.mark_changed()
                    cab_changed = True
            if cab_changed:
                j[k] = base64.b64encode(env.file.save(packer="lz4")).decode("ascii")
                changed = True
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(j), encoding="utf-8") if changed else dst.write_bytes(raw)


def _convert_ab_single_pass(raw: bytes) -> bytes:
    """Single-pass UnityFS loader: convert Metal shaders if present and patch target_platform 9 -> 13."""
    if raw[:7] != b"UnityFS":
        return _patch_serialized_target_platform_bytes(raw)
    env = UnityPy.load(raw)
    shader_changed = False
    convert_shaders_gles3.patch_graphics_settings_if_present(env)
    log = convert_shaders_gles3.collections.Counter()
    for o in env.objects:
        if o.type.name != "Shader":
            continue
        try:
            d = o.read()
        except Exception:
            continue
        if list(d.platforms) == [convert_shaders_gles3.PLATFORM_METAL]:
            convert_shaders_gles3.convert_shader(d, log)
            shader_changed = True
    cab_changed = False
    for cab in getattr(env.file, "files", {}).values():
        if hasattr(cab, "_m_target_platform") and (
            shader_changed or getattr(cab, "_m_target_platform", None) == TARGET_IOS
        ):
            if getattr(cab, "_m_target_platform", None) != TARGET_ANDROID:
                cab._m_target_platform = TARGET_ANDROID
                cab.target_platform = UnityPy.enums.BuildTarget(TARGET_ANDROID)
                cab.mark_changed()
                cab_changed = True
    if not shader_changed and not cab_changed:
        return raw
    return env.file.save(packer="lz4")


def _process_ab_cached(src: Path, dst: Path, rel_key: str, ab_cas: Path, script_fp: str) -> None:
    src_sha = _sha256_file(src)
    tmp_version = 310 if convert_shaders_gles3.msl2gles3.TMP_ES31 else 300
    cas_key = hashlib.sha256(f"{rel_key}|{src_sha}|{script_fp}|vflip=0|tmp={tmp_version}".encode("utf-8")).hexdigest()
    cas_file = ab_cas / f"{cas_key}.bin"
    cas_meta = ab_cas / f"{cas_key}.sha256"
    if cas_file.is_file() and cas_meta.is_file():
        expected_out = cas_meta.read_text(encoding="ascii").strip()
        if _sha256_file(cas_file) == expected_out:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cas_file, dst)
            return
    out_bytes = _convert_ab_single_pass(src.read_bytes())
    out_sha = hashlib.sha256(out_bytes).hexdigest()
    tmp_cas = ab_cas / f".{cas_key}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        tmp_cas.write_bytes(out_bytes)
        os.replace(tmp_cas, cas_file)
        cas_meta.write_text(out_sha, encoding="ascii")
    finally:
        tmp_cas.unlink(missing_ok=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(out_bytes)


def _decode_cgbi_png(raw: bytes) -> Image.Image:
    """Decode standard or Apple CgBI PNG bytes into a standard RGBA Pillow image."""
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG header")
    pos, is_cgbi, w, h, bit_depth, color_type = 8, False, 0, 0, 0, 0
    idat = bytearray()
    while pos + 8 <= len(raw):
        length, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
        cdata = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"CgBI":
            is_cgbi = True
        elif ctype == b"IHDR":
            w, h, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", cdata)
            if bit_depth != 8 or interlace != 0:
                raise ValueError(f"Unsupported PNG format depth={bit_depth} interlace={interlace}")
        elif ctype == b"IDAT":
            idat.extend(cdata)
        elif ctype == b"IEND":
            break
    if not is_cgbi:
        return Image.open(io.BytesIO(raw)).convert("RGBA")
    bpp = 4 if color_type == 6 else (3 if color_type == 2 else None)
    if bpp is None:
        raise ValueError(f"Unsupported CgBI color_type={color_type}")
    decomp = zlib.decompressobj(-15).decompress(bytes(idat))
    stride = w * bpp
    if len(decomp) != (stride + 1) * h:
        raise ValueError("Corrupt CgBI scanline stream")
    prev, rgba = bytearray(stride), bytearray(w * h * 4)
    in_pos, out_pos = 0, 0
    for _ in range(h):
        ftype = decomp[in_pos]
        in_pos += 1
        row = bytearray(decomp[in_pos : in_pos + stride])
        in_pos += stride
        if ftype == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif ftype != 0:
            raise ValueError(f"Unsupported PNG filter={ftype}")
        prev = row
        for i in range(0, stride, bpp):
            b, g, r = row[i], row[i + 1], row[i + 2]
            a = row[i + 3] if bpp == 4 else 255
            if 0 < a < 255:
                r = min(255, (r * 255 + (a >> 1)) // a)
                g = min(255, (g * 255 + (a >> 1)) // a)
                b = min(255, (b * 255 + (a >> 1)) // a)
            rgba[out_pos : out_pos + 4] = bytes((r, g, b, a))
            out_pos += 4
    return Image.frombytes("RGBA", (w, h), bytes(rgba))


def _prepare_android_res(zrt: zipfile.ZipFile, res_stage: Path, app_dir: Path) -> Path:
    res_stage.mkdir(parents=True, exist_ok=True)
    for info in zrt.infolist():
        if info.is_dir() or not info.filename.startswith("res/"):
            continue
        rel = info.filename[len("res/"):]
        out_p = res_stage / rel
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(zrt.read(info.filename))
    donor_icon = next(
        (app_dir / name for name in ("AppIcon76x76@2x~ipad.png", "AppIcon60x60@2x.png") if (app_dir / name).is_file()),
        None,
    )
    if donor_icon is not None:
        icon_img = _decode_cgbi_png(donor_icon.read_bytes())
        anydpi_dir = res_stage / "mipmap-anydpi-v26"
        if anydpi_dir.exists():
            shutil.rmtree(anydpi_dir)
        for bucket, size in (
            ("mipmap-mdpi", 48),
            ("mipmap-hdpi", 72),
            ("mipmap-xhdpi", 96),
            ("mipmap-xxhdpi", 144),
            ("mipmap-xxxhdpi", 192),
        ):
            bdir = res_stage / bucket
            bdir.mkdir(parents=True, exist_ok=True)
            icon_img.resize((size, size), Image.Resampling.LANCZOS).save(bdir / "app_icon.png", format="PNG")
    return res_stage


def _build_base_resources(
    provider_dir: Path,
    zrt: zipfile.ZipFile,
    tmp: Path,
    package_id: str,
    profile_id: str,
    app_dir: Path,
    version_code: str,
    version_name: str,
    text310: bool = False,
) -> Path:
    aapt2 = provider_dir / "tools" / "build-tools" / "aapt2.exe"
    android_jar = provider_dir / "tools" / "android-30" / "android.jar"
    if not aapt2.is_file() or not android_jar.is_file():
        raise RuntimeError("Missing bundled aapt2 or android.jar packaging tools.")

    manifest = tmp / "AndroidManifest.xml"
    ns = "http://schemas.android.com/apk/res/android"
    ET.register_namespace("android", ns)
    root = ET.Element(
        "manifest",
        {
            "package": package_id,
            f"{{{ns}}}versionCode": str(version_code),
            f"{{{ns}}}versionName": str(version_name),
            f"{{{ns}}}installLocation": "preferExternal",
        },
    )
    ET.SubElement(root, "uses-sdk", {f"{{{ns}}}minSdkVersion": "26", f"{{{ns}}}targetSdkVersion": "30"})
    ET.SubElement(root, "uses-feature", {f"{{{ns}}}glEsVersion": "0x00030001" if text310 else "0x00030000"})
    ET.SubElement(root, "uses-feature", {f"{{{ns}}}name": "android.hardware.touchscreen", f"{{{ns}}}required": "false"})
    ET.SubElement(root, "uses-feature", {f"{{{ns}}}name": "android.hardware.touchscreen.multitouch", f"{{{ns}}}required": "false"})
    ET.SubElement(root, "uses-feature", {f"{{{ns}}}name": "android.hardware.gamepad", f"{{{ns}}}required": "false"})
    ET.SubElement(root, "uses-permission", {f"{{{ns}}}name": "android.permission.INTERNET"})
    ET.SubElement(
        root,
        "supports-screens",
        {
            f"{{{ns}}}anyDensity": "true",
            f"{{{ns}}}smallScreens": "true",
            f"{{{ns}}}normalScreens": "true",
            f"{{{ns}}}largeScreens": "true",
            f"{{{ns}}}xlargeScreens": "true",
        },
    )
    app = ET.SubElement(
        root,
        "application",
        {
            f"{{{ns}}}label": "Castlevania: Grimoire of Souls",
            f"{{{ns}}}icon": "@mipmap/app_icon",
            f"{{{ns}}}theme": "@style/UnityThemeSelector",
            f"{{{ns}}}allowBackup": "false",
            f"{{{ns}}}largeHeap": "true",
            f"{{{ns}}}debuggable": "false",
            f"{{{ns}}}extractNativeLibs": "true",
            f"{{{ns}}}appCategory": "game",
            f"{{{ns}}}isGame": "true",
        },
    )
    boot = ET.SubElement(
        app,
        "activity",
        {
            f"{{{ns}}}name": "org.gosrecomp.bootstrap.BootstrapActivity",
            f"{{{ns}}}exported": "true",
            f"{{{ns}}}screenOrientation": "sensorLandscape",
            f"{{{ns}}}theme": "@android:style/Theme.Material.NoActionBar.Fullscreen",
            f"{{{ns}}}configChanges": "mcc|mnc|locale|touchscreen|keyboard|keyboardHidden|navigation|orientation|screenLayout|uiMode|screenSize|smallestScreenSize|layoutDirection|density|fontScale",
            f"{{{ns}}}launchMode": "singleTop",
        },
    )
    filt = ET.SubElement(boot, "intent-filter")
    ET.SubElement(filt, "action", {f"{{{ns}}}name": "android.intent.action.MAIN"})
    ET.SubElement(filt, "category", {f"{{{ns}}}name": "android.intent.category.LAUNCHER"})

    ET.SubElement(app, "activity", {
        f"{{{ns}}}name": "org.gosrecomp.bootstrap.SaveActivity",
        f"{{{ns}}}exported": "true",
        f"{{{ns}}}launchMode": "singleTop",
        f"{{{ns}}}theme": "@android:style/Theme.Material.NoActionBar",
        f"{{{ns}}}configChanges": "mcc|mnc|locale|touchscreen|keyboard|keyboardHidden|navigation|orientation|screenLayout|uiMode|screenSize|smallestScreenSize|layoutDirection|density|fontScale",
    })
    # Keep the launcher's explicit component stable for old and new player runtimes.
    unity_name = "com.unity3d.player.UnityPlayerActivity"
    adapter = "org.gosrecomp.bootstrap.GamePlayerActivity"
    has_adapter = ("classes.dex" in zrt.namelist() and
                   b"Lorg/gosrecomp/bootstrap/GamePlayerActivity;" in zrt.read("classes.dex"))
    unity_act = ET.SubElement(
        app,
        "activity",
        {
            f"{{{ns}}}name": adapter if has_adapter else unity_name,
            f"{{{ns}}}exported": "false",
            f"{{{ns}}}launchMode": "singleTask",
            f"{{{ns}}}screenOrientation": "sensorLandscape",
            f"{{{ns}}}configChanges": (
                "mcc|mnc|locale|touchscreen|keyboard|keyboardHidden|navigation|"
                "orientation|screenLayout|uiMode|screenSize|smallestScreenSize|"
                "fontScale|layoutDirection|density"
            ),
            f"{{{ns}}}hardwareAccelerated": "false",
            f"{{{ns}}}resizeableActivity": "false",
        },
    )
    ET.SubElement(unity_act, "meta-data", {f"{{{ns}}}name": "unityplayer.UnityActivity", f"{{{ns}}}value": "true"})
    ET.SubElement(unity_act, "meta-data", {f"{{{ns}}}name": "android.notch_support", f"{{{ns}}}value": "true"})
    for k, v in (
        ("unity.splash-mode", "0"),
        ("unity.splash-enable", "false"),
        ("unity.launch-fullscreen", "true"),
        ("unity.render-outside-safearea", "true"),
        ("unity.allow-resizable-window", "false"),
        ("notch.config", "portrait|landscape"),
        ("unity.build-id", str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{package_id}-{profile_id}"))),
    ):
        ET.SubElement(app, "meta-data", {f"{{{ns}}}name": k, f"{{{ns}}}value": v})
    ET.SubElement(app, "meta-data", {f"{{{ns}}}name": "android.game_mode_config",
                                     f"{{{ns}}}resource": "@xml/game_mode_config"})
    if has_adapter:
        ET.SubElement(app, "activity-alias", {
            f"{{{ns}}}name": unity_name, f"{{{ns}}}targetActivity": adapter,
            f"{{{ns}}}exported": "false",
        })
    ET.ElementTree(root).write(manifest, encoding="utf-8", xml_declaration=True)

    res_stage = _prepare_android_res(zrt, tmp / "res", app_dir)
    (res_stage / "xml").mkdir(exist_ok=True)
    (res_stage / "xml/game_mode_config.xml").write_text('<game-mode-config/>', encoding="utf-8")
    res_zip = tmp / "res.zip"
    base_apk = tmp / "base_res.apk"
    _run([aapt2, "compile", "--dir", res_stage, "-o", res_zip])
    _run([aapt2, "link", "-o", base_apk, "-I", android_jar, "--manifest", manifest, res_zip])
    return base_apk


def _should_store(arcname: str) -> bool:
    low = arcname.lower()
    if low == "assets/bin/data/managed/metadata/global-metadata.dat":
        return True
    if low.startswith("assets/bin/data/"):
        # Unity seeks within serialized files when loading individual objects.
        name = low.rsplit("/", 1)[-1]
        if (name.endswith(".assets") or name in {"globalgamemanagers", "unity_builtin_extra"}
                or (name.startswith("level") and name[5:].isdigit())):
            return True
    return low.endswith(STORED_EXTS) or os.path.basename(arcname) in STORED_NAMES


def _aligned_zipinfo(zout: zipfile.ZipFile, arcname: str, align: int = 4) -> zipfile.ZipInfo:
    """ZipInfo for a stored entry whose data begins on an `align` boundary.

    Python's zipfile never pads local headers, so a resources table written by
    plain writestr() can land off-alignment; package installers that enforce the
    targetSdk >= 30 rule then reject it (Recompa error -124). A zero-filled ZIP
    extra field shifts the data start without reordering entries. The controller's
    later zipalign pass stays idempotent over these entries, and released APKs
    keep their alignment even when installed directly.
    """
    info = zipfile.ZipInfo(arcname)
    info.compress_type = zipfile.ZIP_STORED
    pos = zout.fp.tell()
    name_len = len(arcname.encode("utf-8"))
    rem = (pos + 30 + name_len) % align
    if rem:
        need = (align - rem) % align
        # The extra field itself is 4 + need bytes and 4 % 4 == 0, so the padding
        # length alone decides the final alignment.
        info.extra = struct.pack("<HH", 0xD935, need) + (b"\x00" * need)
    return info


def _validate_request(req: dict) -> tuple[Path, Path]:
    if req.get("schema") != 1:
        raise ValueError("Unsupported request schema.")
    if req.get("profile_id") != SUPPORTED_PROFILE:
        raise ValueError(f"Unsupported donor profile: {req.get('profile_id')}")
    if req.get("package_id") != PUBLIC_PACKAGE:
        raise ValueError(f"Unsupported package_id: {req.get('package_id')}")
    if req.get("target_abi") != TARGET_ABI:
        raise ValueError(f"Unsupported target_abi: {req.get('target_abi')}")
    if req.get("output_kind") != OUTPUT_KIND:
        raise ValueError(f"Unsupported output_kind: {req.get('output_kind')}")
    app_dir = Path(req["app_directory"]).resolve()
    out_dir = Path(req["output_directory"]).resolve()
    fw = app_dir / "Frameworks" / "UnityFramework.framework" / "UnityFramework"
    if not fw.is_file() or _sha256_file(fw) != req["framework_sha256"]:
        raise RuntimeError("Donor UnityFramework missing or SHA-256 mismatch.")
    meta_cands = [
        app_dir / "Data" / "Managed" / "Metadata" / "global-metadata.dat",
        app_dir / "Frameworks" / "UnityFramework.framework" / "Data" / "Managed" / "Metadata" / "global-metadata.dat",
    ]
    meta = next((p for p in meta_cands if p.is_file()), None)
    if meta is None or _sha256_file(meta) != req["metadata_sha256"]:
        raise RuntimeError("Donor global-metadata.dat missing or SHA-256 mismatch.")
    return fw, out_dir


def build_apk(req: dict, provider_dir: Path, progress_path: Path | None) -> Path:
    fw, out_dir = _validate_request(req)
    # One provider process per build. Ignore inherited developer overrides.
    msl2gles3.TMP_ES31 = req.get("text_es31") is True
    app_dir = Path(req["app_directory"]).resolve()
    runtime_zip = provider_dir / "runtime" / "android-runtime.zip"
    if not runtime_zip.is_file():
        raise RuntimeError("Bundled Android runtime archive is missing.")

    skip_startup_splash = req.get("skip_startup_splash", False)
    skip_opening_video = req.get("skip_opening_video", False)
    script_fp = _pipeline_fingerprint()
    cache_dir = _cache_root(SUPPORTED_PROFILE)
    ab_cas = cache_dir / "ab_cas"
    ab_cas.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(runtime_zip, "r") as zrt, tempfile.TemporaryDirectory(prefix="gos-stage-") as td:
        tmp = Path(td)
        vda_template = zrt.read("vda_16003.assets")
        data_src = app_dir / "Data"
        raw_ab_src = data_src / "Raw" / "ab"
        data_out = tmp / "data_gles3"
        ab_out = tmp / "ab_gles3"
        data_out.mkdir(parents=True, exist_ok=True)
        ab_out.mkdir(parents=True, exist_ok=True)

        _write_progress(progress_path, 0.05, "Converting core Unity assets & shaders to GLES 3.0…")
        data_files = [
            src for src in sorted(data_src.rglob("*"))
            if src.is_file()
            and not src.relative_to(data_src).as_posix().startswith("Raw/")
            and src.relative_to(data_src).as_posix() != "unity default resources"
        ]

        def _do_core(src: Path) -> None:
            rel = src.relative_to(data_src).as_posix()
            dst = data_out / rel
            if rel in CORE_SHADER_RELS:
                _convert_core_shader_asset(src, dst, vda_template if rel == "Resources/unity_builtin_extra" else None)
            elif rel == "globalgamemanagers":
                _patch_ggm(src, dst)
            elif rel == "boot.config":
                _patch_boot_config(src, dst)
            else:
                _patch_bundle_or_asset_target_platform(src, dst)

        with ThreadPoolExecutor(max_workers=min(8, (os.cpu_count() or 4) + 2)) as pool:
            futs = [pool.submit(_do_core, p) for p in data_files]
            for fut in as_completed(futs):
                fut.result()

        ab_files = [src for src in sorted(raw_ab_src.rglob("*")) if src.is_file()]
        total_ab = max(1, len(ab_files))
        _write_progress(progress_path, 0.15, f"Converting {total_ab} AssetBundles to Android GLES 3.0…")

        def _do_ab(src: Path) -> None:
            rel = src.relative_to(raw_ab_src).as_posix()
            dst = ab_out / rel
            if src.suffix.lower() in (".ab", ".sa"):
                _process_ab_cached(src, dst, rel, ab_cas, script_fp)
            elif src.name.startswith("mainfilelist.") and src.suffix.lower() == ".txt":
                _patch_mainfilelist_txt(src, dst)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)

        done_ab = 0
        with ThreadPoolExecutor(max_workers=min(12, (os.cpu_count() or 4) + 4)) as pool:
            futs = [pool.submit(_do_ab, p) for p in ab_files]
            for fut in as_completed(futs):
                fut.result()
                done_ab += 1
                if done_ab == total_ab or done_ab % 250 == 0:
                    frac = 0.15 + 0.65 * (done_ab / total_ab)
                    _write_progress(progress_path, frac, f"Converted {done_ab}/{total_ab} AssetBundles…")

        _write_progress(progress_path, 0.84, "Compiling Android manifest and launcher resources…")
        base_apk = _build_base_resources(
            provider_dir,
            zrt,
            tmp,
            package_id=PUBLIC_PACKAGE,
            profile_id=SUPPORTED_PROFILE,
            app_dir=app_dir,
            version_code="120",
            text310=msl2gles3.TMP_ES31,
            # Keep the donor identity stable and advance only the recomp release
            # digit for installable updates, for example v1 -> v2.
            version_name="1.4.2-recompv20",
        )

        _write_progress(progress_path, 0.90, "Packaging self-contained Android APK…")
        unsigned_apk = out_dir / "game-unsigned.apk"
        unsigned_apk.unlink(missing_ok=True)
        rows: list[str] = []

        with zipfile.ZipFile(base_apk, "r") as zbase, zipfile.ZipFile(unsigned_apk, "w", allowZip64=False) as zout:
            for info in zbase.infolist():
                if info.is_dir():
                    continue
                data = zbase.read(info.filename)
                if _should_store(info.filename):
                    # Keep the resource table and seek-heavy Unity files 4-byte
                    # aligned even when this APK is installed without a later
                    # zipalign pass (Recompa error -124 on targetSdk >= 30).
                    zout.writestr(_aligned_zipinfo(zout, info.filename), data)
                else:
                    zout.writestr(info.filename, data, compress_type=zipfile.ZIP_DEFLATED)

            zout.writestr("classes.dex", zrt.read("classes.dex"), compress_type=zipfile.ZIP_DEFLATED)
            zout.writestr(
                _aligned_zipinfo(zout, "assets/bin/Data/unity default resources"),
                zrt.read("unity_default_resources"),
            )

            for info in zrt.infolist():
                if info.is_dir():
                    continue
                if info.filename.startswith("mono_etc/"):
                    mrel = info.filename[len("mono_etc/"):]
                    zout.writestr(f"assets/bin/Data/Managed/etc/mono/{mrel}", zrt.read(info.filename), compress_type=zipfile.ZIP_DEFLATED)
                elif info.filename.startswith("lib/arm64-v8a/") and info.filename.endswith(".so"):
                    zout.writestr(info.filename, zrt.read(info.filename), compress_type=zipfile.ZIP_DEFLATED)

            for p in sorted(data_out.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(data_out).as_posix()
                arc = "assets/bin/Data/" + rel
                if _should_store(arc):
                    with p.open("rb") as source, zout.open(_aligned_zipinfo(zout, arc), "w") as target:
                        shutil.copyfileobj(source, target, 1024 * 1024)
                else:
                    zout.write(p, arc, compress_type=zipfile.ZIP_DEFLATED)

            manifests = sorted(ab_out.glob("mainfilelist.*.txt"))
            sa_files = sorted(ab_out.glob("package.*.sa"))
            pkg_txt = ab_out / "package.txt"
            if len(manifests) != 1 or len(sa_files) != 1 or not pkg_txt.is_file():
                raise RuntimeError("Missing required donor ab manifest or package metadata.")
            for p in (*manifests, pkg_txt, *sa_files):
                zout.writestr(_aligned_zipinfo(zout, f"assets/ab/{p.name}"), p.read_bytes())

            movie_dir = app_dir / "Data" / "Raw" / "Movie"
            write_movies(zout, movie_dir, rows, skip_startup_splash, skip_opening_video)

            payload_sources: list[tuple[str, Path, int]] = [("UnityFramework", fw, zipfile.ZIP_DEFLATED)]
            for ab_p in sorted(ab_out.rglob("*")):
                if ab_p.is_file():
                    payload_sources.append(("ab/" + ab_p.relative_to(ab_out).as_posix(), ab_p, zipfile.ZIP_STORED))

            for rel_name, src_path, comp in payload_sources:
                arc_payload = "assets/gos-payload/" + rel_name
                if comp == zipfile.ZIP_STORED:
                    info = _aligned_zipinfo(zout, arc_payload)
                else:
                    info = zipfile.ZipInfo(arc_payload)
                    info.compress_type = comp
                h = hashlib.sha256()
                sz = 0
                with src_path.open("rb") as src_f, zout.open(info, "w") as dst_f:
                    for chunk in iter(lambda: src_f.read(1024 * 1024), b""):
                        h.update(chunk)
                        sz += len(chunk)
                        dst_f.write(chunk)
                rows.append(f"{h.hexdigest()}\t{sz}\t{rel_name}")

            rows.sort(key=lambda ln: ln.split("\t", 2)[2])
            zout.writestr(
                "assets/gos-index.tsv",
                "\n".join([str(len(rows)), *rows]) + "\n",
                compress_type=zipfile.ZIP_DEFLATED,
            )

        _write_progress(progress_path, 1.0, "Unsigned APK packaged.")
        return unsigned_apk


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--skip-startup-splash", action="store_true")
    parser.add_argument("--skip-opening-video", action="store_true")
    args = parser.parse_args()
    req = json.loads(args.request.read_text(encoding="utf-8"))
    if args.skip_startup_splash:
        req["skip_startup_splash"] = True
    if args.skip_opening_video:
        req["skip_opening_video"] = True
    provider_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    progress_path = args.result.resolve().parent / "progress.json"
    apk_path = build_apk(req, provider_dir, progress_path)
    result = {
        "schema": 1,
        "request_id": req["request_id"],
        "kind": req["output_kind"],
        "package_id": req["package_id"],
        "donor_archive_sha256": req["donor_archive_sha256"],
        "framework_sha256": req["framework_sha256"],
        "metadata_sha256": req["metadata_sha256"],
        "apk": apk_path.name,
        "text_es31": msl2gles3.TMP_ES31,
        "sha256": _sha256_file(apk_path),
    }
    if req.get("skip_startup_splash"):
        result["skip_startup_splash"] = True
    if req.get("skip_opening_video"):
        result["skip_opening_video"] = True
    _atomic_json(args.result, result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
