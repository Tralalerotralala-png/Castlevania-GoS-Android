#!/usr/bin/env python3
"""On-device iOS 1.4.2 IPA -> unsigned self-contained Android APK builder."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import hashlib
import io
import importlib
import json
import marshal
import os
from pathlib import Path
import shutil
import stat
import struct
import sys
import tempfile
import types
import unicodedata
import uuid
import zipfile

# APK signing needs classic ZIP records. Their sizes and offsets are unsigned
# 32-bit fields; CPython's conservative default switches at 2 GiB.
zipfile.ZIP64_LIMIT = (1 << 32) - 2
import zlib

for _opt in (
    "etcpak",
    "texture2ddecoder",
    "astc_encoder",
    "fmod_toolkit",
    "brotli",
    "PIL",
    "PIL.Image",
    "UnityPy.UnityPyBoost",
):
    if _opt not in sys.modules:
        sys.modules[_opt] = types.ModuleType(_opt)

import UnityPy  # noqa: E402
import lz4.block  # noqa: E402
import convert_shaders_gles3  # noqa: E402

FRAMEWORK_SHA256 = "f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb"
FRAMEWORK_SHA256_ALIASES = {
    FRAMEWORK_SHA256,
    "7405318fbf7dd777b55243f4ca513020230edd60ccc907dee3d6d2d084f6c528",
}
METADATA_SHA256 = "d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250"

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
STARTUP_MOVIE_PREFIX = "Movie/AppleLogo/"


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


def self_check() -> str:
    return f"ok UnityPy={UnityPy.__version__} lz4={lz4.__version__}"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _pipeline_fingerprint() -> str:
    """Fingerprint every on-device translator input used by the bundle cache."""
    parts: list[bytes] = []
    file_attr = globals().get("__file__")
    base: Path | None = None
    self_disk_ok = False
    if isinstance(file_attr, str) and file_attr:
        try:
            self_path = Path(file_attr).resolve()
            if self_path.is_file():
                parts.append(self_path.read_bytes())
                self_disk_ok = True
            base = self_path.parent
        except OSError:
            base = None

    targets: list[tuple[str, str | None]] = []
    if not self_disk_ok:
        targets.append((__name__, None))
    targets.extend(
        (Path(name).stem, name)
        for name in ("convert_shaders_gles3.py", "convert_shaders.py", "msl2gles3.py", "msl2hlsl.py")
    )

    for mod_name, filename in targets:
        if filename is not None and base is not None:
            try:
                script = base / filename
                if script.is_file():
                    parts.append(script.read_bytes())
                    continue
            except OSError:
                pass
        mod = sys.modules.get(mod_name)
        if mod is None:
            try:
                mod = importlib.import_module(mod_name)
            except Exception:
                continue
        spec = getattr(mod, "__spec__", None)
        loader = getattr(spec, "loader", None) if spec is not None else None
        origin = (getattr(spec, "origin", None) if spec is not None else None) or getattr(mod, "__file__", None)
        added = False
        if isinstance(origin, str) and origin:
            try:
                origin_path = Path(origin)
                if origin_path.is_file():
                    parts.append(origin_path.read_bytes())
                    added = True
            except OSError:
                pass
        if not added and loader is not None and hasattr(loader, "get_data") and isinstance(origin, str) and origin:
            try:
                parts.append(loader.get_data(origin))
                added = True
            except Exception:
                pass
        if not added and loader is not None and hasattr(loader, "get_code"):
            try:
                code = loader.get_code(mod_name)
                if code is not None:
                    parts.append(marshal.dumps(code))
                    added = True
            except Exception:
                pass
        if not added:
            parts.append(f"{mod_name}:{origin or ''}".encode("utf-8"))
    return hashlib.sha256(b"".join(parts)).hexdigest()


def _safe_rel(name: str) -> str:
    norm = unicodedata.normalize("NFC", name).replace("\\", "/").lstrip("/")
    parts = [p for p in norm.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise ValueError(f"Unsafe archive path: {name}")
    return "/".join(parts)


def _extract_verified_ipa(ipa_path: Path, app_out: Path) -> tuple[Path, Path]:
    if not ipa_path.is_file():
        raise RuntimeError("Selected IPA file does not exist.")
    if app_out.exists():
        shutil.rmtree(app_out)
    app_out.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(ipa_path, "r") as z:
        infos = z.infolist()
        if len(infos) > 35000:
            raise RuntimeError("IPA archive exceeds maximum member limit.")
        app_prefixes = set()
        for info in infos:
            if info.is_dir():
                continue
            mode = stat.S_IFMT(info.external_attr >> 16)
            if mode not in (0, stat.S_IFREG):
                raise RuntimeError("IPA contains unsupported non-regular entries.")
            if info.flag_bits & 1:
                raise RuntimeError("Encrypted IPA entries are not supported.")
            rel = _safe_rel(info.filename)
            parts = rel.split("/")
            if len(parts) >= 3 and parts[0] == "Payload" and parts[1].endswith(".app"):
                app_prefixes.add(parts[0] + "/" + parts[1] + "/")

        if len(app_prefixes) != 1:
            raise RuntimeError("Expected exactly one Payload/*.app bundle inside IPA.")
        prefix = next(iter(app_prefixes))

        for info in infos:
            if info.is_dir():
                continue
            rel = _safe_rel(info.filename)
            if not rel.startswith(prefix):
                continue
            sub = rel[len(prefix):]
            if not sub:
                continue
            # Only extract files actually needed for APK packaging.
            if not (
                sub.startswith("Data/")
                or sub == "Frameworks/UnityFramework.framework/UnityFramework"
                or sub in ("AppIcon76x76@2x~ipad.png", "AppIcon60x60@2x.png")
            ):
                continue
            dst = app_out / sub
            dst.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info, "r") as src_f, dst.open("wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f, length=1024 * 1024)

    fw = app_out / "Frameworks" / "UnityFramework.framework" / "UnityFramework"
    if not fw.is_file() or _sha256_file(fw) not in FRAMEWORK_SHA256_ALIASES:
        raise RuntimeError("Unsupported game IPA: UnityFramework checksum does not match iOS 1.4.2.")
    meta_cands = [
        app_out / "Data" / "Managed" / "Metadata" / "global-metadata.dat",
        app_out / "Frameworks" / "UnityFramework.framework" / "Data" / "Managed" / "Metadata" / "global-metadata.dat",
    ]
    meta = next((p for p in meta_cands if p.is_file()), None)
    if meta is None or _sha256_file(meta) != METADATA_SHA256:
        raise RuntimeError("Unsupported game IPA: global-metadata.dat checksum does not match iOS 1.4.2.")
    return app_out, fw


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
    env = UnityPy.load(raw_builtin)
    sf = env.file
    if 16003 in sf.objects:
        return raw_builtin
    menv = UnityPy.load(vda_template_bytes)
    src_obj = menv.file.objects.get(16003)
    if src_obj is None:
        raise RuntimeError("Missing VideoDecodeAndroid (16003) template.")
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
        raise RuntimeError("Failed to inject VideoDecodeAndroid (16003).")
    return saved


def _convert_core_shader_asset(src: Path, dst: Path, vda_template_bytes: bytes | None) -> None:
    env = UnityPy.load(src.read_bytes())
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
            raise RuntimeError("Missing VideoDecodeAndroid template.")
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
    existing_keys = {ln.split("=", 1)[0].strip() for ln in lines if "=" in ln}
    for key, val in (
        ("gc-max-time-slice", "3"),
        ("hdr-display-enabled", "0"),
        ("androidStartInFullscreen", "1"),
        ("androidRenderOutsideSafeArea", "1"),
    ):
        if key not in existing_keys:
            lines.append(f"{key}={val}")
            existing_keys.add(key)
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
    cas_key = hashlib.sha256(f"{rel_key}|{src_sha}|{script_fp}|vflip=0".encode("utf-8")).hexdigest()
    cas_file = ab_cas / f"{cas_key}.bin"
    cas_meta = ab_cas / f"{cas_key}.sha256"
    if cas_file.is_file() and cas_meta.is_file():
        expected = cas_meta.read_text(encoding="ascii").strip()
        if _sha256_file(cas_file) == expected:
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


def _png_chunk(ctype: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)


def _cgbi_to_png_bytes(raw: bytes) -> bytes:
    """Convert Apple CgBI PNG bytes into a standard RGBA PNG (returns non-CgBI PNG unchanged)."""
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
        return raw
    bpp = 4 if color_type == 6 else (3 if color_type == 2 else None)
    if bpp is None:
        raise ValueError(f"Unsupported CgBI color_type={color_type}")
    decomp = zlib.decompressobj(-15).decompress(bytes(idat))
    stride = w * bpp
    if len(decomp) != (stride + 1) * h:
        raise ValueError("Corrupt CgBI scanline stream")
    prev = bytearray(stride)
    out_scanlines = bytearray()
    in_pos = 0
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
        out_scanlines.append(0)
        rgba_row = bytearray(w * 4)
        out_i = 0
        for i in range(0, stride, bpp):
            b, g, r = row[i], row[i + 1], row[i + 2]
            a = row[i + 3] if bpp == 4 else 255
            if 0 < a < 255:
                r = min(255, (r * 255 + (a >> 1)) // a)
                g = min(255, (g * 255 + (a >> 1)) // a)
                b = min(255, (b * 255 + (a >> 1)) // a)
            rgba_row[out_i : out_i + 4] = bytes((r, g, b, a))
            out_i += 4
        out_scanlines.extend(rgba_row)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat_out = zlib.compress(bytes(out_scanlines), level=6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat_out) + _png_chunk(b"IEND", b"")


def _donor_icon_png(app_dir: Path) -> bytes | None:
    donor_icon = next(
        (app_dir / name for name in ("AppIcon76x76@2x~ipad.png", "AppIcon60x60@2x.png") if (app_dir / name).is_file()),
        None,
    )
    if donor_icon is None:
        return None
    return _cgbi_to_png_bytes(donor_icon.read_bytes())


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
    info = zipfile.ZipInfo(arcname)
    info.compress_type = zipfile.ZIP_STORED
    pos = zout.fp.tell()
    name_len = len(arcname.encode("utf-8"))
    rem = (pos + 30 + name_len) % align
    if rem:
        need = (align - rem) % align
        # ZIP alignment padding header (ID 0xD935 + need zero bytes = 4 + need bytes, preserves mod 4 if need is exact;
        # wait: if extra length itself adds 4 bytes, 4 % align == 0 when align == 4!).
        info.extra = struct.pack("<HH", 0xD935, need) + (b"\x00" * need)
    return info


def _patch_base_resource_identity(base_res_bytes: bytes, version_code=None) -> bytes:
    """Advance the packaged game's install identity while preserving compiled resources."""
    source = zipfile.ZipFile(io.BytesIO(base_res_bytes), "r")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as patched_zip:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == "AndroidManifest.xml":
                data = _patch_manifest_identity(data, version_code=version_code)
            patched_zip.writestr(info, data)
    return output.getvalue()


_KNOWN_IDENTITY_NAMES = (
    "1.4.2-recompv1".encode("utf-16le"),
    "1.4.2-recompv15".encode("utf-16le"),
)
_KNOWN_IDENTITY_CODES = (0x65, 0x73)  # versionCode 101 and 115
_DEFAULT_IDENTITY_CODE = 0x74         # 116 -> "1.4.2-recompv16"


def _patch_manifest_identity(manifest_bytes: bytes, version_code=None) -> bytes:
    """Rewrite the packaged game's version identity inside a binary AndroidManifest.

    ``versionCode`` is what governs replace-installs: when every generated build
    stamps the same code (116), OEM installers refuse to overwrite an existing app
    and users must uninstall first (#17). When *version_code* is given, that value
    becomes the target so consecutive generations advance instead of colliding.
    The versionName string only advances in place when its UTF-16LE byte length
    matches: AXML stores strings as a contiguous pool with absolute offsets, and a
    different-length rewrite would shift every following entry. The code always
    advances; the name is cosmetic.
    """
    target_code = int(version_code) if version_code else _DEFAULT_IDENTITY_CODE
    old_name = next((name for name in sorted(_KNOWN_IDENTITY_NAMES, key=len, reverse=True)
                     if manifest_bytes.count(name) == 1), None)
    if old_name is None:
        raise RuntimeError("Bundled base resource APK has an unexpected version name.")
    new_name = f"1.4.2-recompv{target_code - 100}".encode("utf-16le")
    if version_code:
        # Explicit advance: only rewrite the pooled string when its UTF-16LE length
        # is unchanged; a longer name would shift every following AXML entry.
        patched = manifest_bytes.replace(old_name, new_name) if len(new_name) == len(old_name) else manifest_bytes
    else:
        # Legacy default (v1/v15 -> v16): unconditional replace, matching the shipped
        # base-resource behavior byte for byte.
        patched = manifest_bytes.replace(old_name, "1.4.2-recompv16".encode("utf-16le"))
    old_code = next((b"\x08\x00\x00\x10" + struct.pack("<I", code)
                     for code in _KNOWN_IDENTITY_CODES
                     if patched.count(b"\x08\x00\x00\x10" + struct.pack("<I", code)) == 1), None)
    if old_code is None:
        raise RuntimeError("Bundled base resource APK has an unexpected version code.")
    return patched.replace(old_code, b"\x08\x00\x00\x10" + struct.pack("<I", target_code))


def build_from_ipa(
    ipa_path: str,
    runtime_zip_path: str,
    work_dir: str,
    out_unsigned_apk: str,
    progress_cb=None,
    version_code=None,
) -> str:
    def report(frac: float, msg: str) -> None:
        if progress_cb is not None:
            try:
                progress_cb.onProgress(float(frac), str(msg))
            except AttributeError:
                progress_cb(float(frac), str(msg))

    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    ab_cas = work / "ab_cas"
    ab_cas.mkdir(parents=True, exist_ok=True)
    script_fp = _pipeline_fingerprint()

    report(0.03, "Verifying & extracting iOS 1.4.2 IPA…")
    app_dir, fw = _extract_verified_ipa(Path(ipa_path), work / "donor_app")

    out_apk = Path(out_unsigned_apk)
    out_apk.parent.mkdir(parents=True, exist_ok=True)
    tmp_apk = out_apk.with_name(out_apk.name + ".tmp")
    tmp_apk.unlink(missing_ok=True)

    with zipfile.ZipFile(runtime_zip_path, "r") as zrt:
        vda_template = zrt.read("vda_16003.assets")
        base_res_bytes = _patch_base_resource_identity(
            zrt.read("base_res.apk"), version_code=version_code)

        data_src = app_dir / "Data"
        raw_ab_src = data_src / "Raw" / "ab"
        data_out = work / "data_gles3"
        ab_out = work / "ab_gles3"
        for d in (data_out, ab_out):
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True, exist_ok=True)

        report(0.12, "Converting core Unity assets & shaders to GLES 3.0…")
        data_files = [
            src for src in sorted(data_src.rglob("*"))
            if src.is_file()
            and not src.relative_to(data_src).as_posix().startswith("Raw/")
            and src.relative_to(data_src).as_posix() != "unity default resources"
        ]
        for src in data_files:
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

        ab_files = [src for src in sorted(raw_ab_src.rglob("*")) if src.is_file()]
        total_ab = max(1, len(ab_files))
        report(0.18, f"Converting {total_ab} AssetBundles on device…")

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

        done = 0
        # AssetBundle conversion is memory-heavy. Reserve one core and cap
        # parallelism so two-/four-core phones stay responsive instead of
        # thrashing or thermal-throttling during the build.
        cpu_count = max(1, os.cpu_count() or 1)
        workers = max(1, min(6, cpu_count - 1 if cpu_count > 1 else 1))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_do_ab, p) for p in ab_files]
            for fut in as_completed(futs):
                fut.result()
                done += 1
                if done == total_ab or done % 150 == 0:
                    report(0.18 + 0.62 * (done / total_ab), f"Converted {done}/{total_ab} AssetBundles…")

        report(0.84, "Packaging Android APK…")
        donor_icon_png = _donor_icon_png(app_dir)
        rows: list[str] = []
        import io as _io

        with zipfile.ZipFile(_io.BytesIO(base_res_bytes), "r") as zbase, zipfile.ZipFile(tmp_apk, "w", allowZip64=False) as zout:
            for info in zbase.infolist():
                if info.is_dir():
                    continue
                if donor_icon_png is not None and info.filename.startswith("res/mipmap-") and info.filename.endswith("/app_icon.png"):
                    data = donor_icon_png
                else:
                    data = zbase.read(info.filename)
                if _should_store(info.filename):
                    zinfo = _aligned_zipinfo(zout, info.filename, align=4)
                    zout.writestr(zinfo, data)
                else:
                    zout.writestr(info.filename, data, compress_type=zipfile.ZIP_DEFLATED)

            zout.writestr("classes.dex", zrt.read("classes.dex"), compress_type=zipfile.ZIP_DEFLATED)
            zout.writestr(
                _aligned_zipinfo(zout, "assets/bin/Data/unity default resources", align=4),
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
                    with p.open("rb") as source, zout.open(_aligned_zipinfo(zout, arc, align=4), "w") as target:
                        shutil.copyfileobj(source, target, 1024 * 1024)
                else:
                    zout.write(p, arc, compress_type=zipfile.ZIP_DEFLATED)

            manifests = sorted(ab_out.glob("mainfilelist.*.txt"))
            sa_files = sorted(ab_out.glob("package.*.sa"))
            pkg_txt = ab_out / "package.txt"
            if len(manifests) != 1 or len(sa_files) != 1 or not pkg_txt.is_file():
                raise RuntimeError("Missing donor ab manifest or package metadata.")
            for p in (*manifests, pkg_txt, *sa_files):
                arc = f"assets/ab/{p.name}"
                zout.writestr(_aligned_zipinfo(zout, arc, align=4), p.read_bytes())

            movie_dir = app_dir / "Data" / "Raw" / "Movie"
            if movie_dir.is_dir():
                for mp in sorted(movie_dir.rglob("*")):
                    if not mp.is_file():
                        continue
                    rel_movie = "Movie/" + mp.relative_to(movie_dir).as_posix()
                    # Only the AppleLogo clips play before the external payload cache is mounted.
                    # Keep that small startup family direct;
                    # campaign movies stay in the verified payload once mounted,
                    # avoiding hundreds of megabytes of duplicate MP4 data.
                    if rel_movie.startswith(STARTUP_MOVIE_PREFIX):
                        zout.writestr(_aligned_zipinfo(zout, "assets/" + rel_movie, align=4), mp.read_bytes())
                    info = _aligned_zipinfo(zout, "assets/gos-payload/" + rel_movie, align=4)
                    h = hashlib.sha256()
                    sz = 0
                    with mp.open("rb") as src_f, zout.open(info, "w") as dst_f:
                        for chunk in iter(lambda: src_f.read(1024 * 1024), b""):
                            h.update(chunk)
                            sz += len(chunk)
                            dst_f.write(chunk)
                    rows.append(f"{h.hexdigest()}\t{sz}\t{rel_movie}")

            payload_sources: list[tuple[str, Path, int]] = [("UnityFramework", fw, zipfile.ZIP_DEFLATED)]
            for ab_p in sorted(ab_out.rglob("*")):
                if ab_p.is_file():
                    payload_sources.append(("ab/" + ab_p.relative_to(ab_out).as_posix(), ab_p, zipfile.ZIP_STORED))

            for rel_name, src_path, comp in payload_sources:
                arc_payload = "assets/gos-payload/" + rel_name
                if comp == zipfile.ZIP_STORED:
                    info = _aligned_zipinfo(zout, arc_payload, align=4)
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
            zout.writestr("assets/gos-index.tsv", "\n".join([str(len(rows)), *rows]) + "\n", compress_type=zipfile.ZIP_DEFLATED)

    shutil.rmtree(work / "donor_app", ignore_errors=True)
    shutil.rmtree(work / "data_gles3", ignore_errors=True)
    shutil.rmtree(work / "ab_gles3", ignore_errors=True)
    os.replace(tmp_apk, out_apk)
    report(0.95, "Signing GoSRecomp.apk…")
    return json.dumps({"apk": str(out_apk), "payload_files": len(rows), "sha256": _sha256_file(out_apk)})
