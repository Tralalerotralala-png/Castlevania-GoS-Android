"""Unit tests for Windows and on-device Android builder helpers (synthetic inputs only)."""
from __future__ import annotations

import importlib.util
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib

REPO = Path(__file__).resolve().parents[1]
WIN_BUILDER = REPO / "tools" / "builder" / "gos_builder.py"
ANDROID_PY = REPO / "android-builder" / "app" / "src" / "main" / "python"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class BuilderPipelineTests(unittest.TestCase):
    def test_runtime_serialized_files_use_seekable_zip_entries(self):
        for path in (WIN_BUILDER, ANDROID_PY / "gos_android_ondevice.py"):
            module = _load_module(path.stem + "_storage", path)
            for name in ("resources.assets", "globalgamemanagers", "level0", "level12",
                         "Managed/Metadata/global-metadata.dat",
                         "Resources/unity_builtin_extra", "sharedassets3.assets"):
                self.assertTrue(module._should_store("assets/bin/Data/" + name), name)
            self.assertFalse(module._should_store("assets/gos-payload/other.assets"))
            self.assertFalse(module._should_store("assets/bin/Data/level.config"))

    def test_ios142_accepts_original_and_offline_framework_hashes(self):
        """Keep the on-device donor gate aligned with the desktop policy."""
        if str(ANDROID_PY) not in sys.path:
            sys.path.insert(0, str(ANDROID_PY))
        try:
            ondev = _load_module("gos_android_ondevice", ANDROID_PY / "gos_android_ondevice.py")
        except ModuleNotFoundError as exc:
            self.skipTest(f"Optional runtime dependency unavailable: {exc}")

        self.assertEqual(
            ondev.FRAMEWORK_SHA256,
            "f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb",
        )
        self.assertIn(
            "7405318fbf7dd777b55243f4ca513020230edd60ccc907dee3d6d2d084f6c528",
            ondev.FRAMEWORK_SHA256_ALIASES,
        )

    def test_all_startup_movies_are_available_in_direct_asset_namespace(self):
        for path in (WIN_BUILDER, ANDROID_PY / "gos_android_ondevice.py"):
            source = path.read_text(encoding="utf-8")
            self.assertIn('"assets/" + rel_movie', source)
            self.assertIn('rel_movie.startswith(STARTUP_MOVIE_PREFIX)', source)
            self.assertIn("external payload cache is mounted", source)

    def test_android_builder_aliases_button_a_to_unity_submit(self):
        for path in (WIN_BUILDER, ANDROID_PY / "gos_android_ondevice.py"):
            source = path.read_text(encoding="utf-8")
            self.assertIn("def _patch_input_manager_for_android", source)
            self.assertIn('axis["altPositiveButton"] = "joystick button 0"', source)
            self.assertIn('axis["altNegativeButton"] = "joystick button 7"', source)
            self.assertIn('axis["altPositiveButton"] = "joystick button 5"', source)
            self.assertIn('axis["altNegativeButton"] = "joystick button 6"', source)
            self.assertIn('axis["altPositiveButton"] = "joystick button 4"', source)
            self.assertIn('obj.type.name == "InputManager"', source)

    def test_submit_alias_preserves_keyboard_binding(self):
        if str(ANDROID_PY) not in sys.path:
            sys.path.insert(0, str(ANDROID_PY))
        try:
            ondev = _load_module("gos_android_ondevice_submit", ANDROID_PY / "gos_android_ondevice.py")
        except ModuleNotFoundError as exc:
            self.skipTest(f"Optional runtime dependency unavailable: {exc}")
        tree = {"m_Axes": [
            {"m_Name": "Submit", "positiveButton": "return", "altPositiveButton": "enter"},
            {"m_Name": "Cancel", "positiveButton": "escape", "altPositiveButton": "joystick button 1"},
            {"m_Name": "Horizontal", "positiveButton": "right", "altPositiveButton": "d"},
            {"m_Name": "Vertical", "negativeButton": "down", "positiveButton": "up"},
        ]}
        self.assertTrue(ondev._patch_input_manager_for_android(tree))
        self.assertEqual(tree["m_Axes"][0]["positiveButton"], "return")
        self.assertEqual(tree["m_Axes"][0]["altPositiveButton"], "joystick button 0")
        self.assertEqual(tree["m_Axes"][1]["altPositiveButton"], "joystick button 1")
        self.assertEqual(tree["m_Axes"][2]["altNegativeButton"], "joystick button 7")
        self.assertEqual(tree["m_Axes"][2]["altPositiveButton"], "joystick button 5")
        self.assertEqual(tree["m_Axes"][3]["altNegativeButton"], "joystick button 6")
        self.assertEqual(tree["m_Axes"][3]["altPositiveButton"], "joystick button 4")
        self.assertFalse(ondev._patch_input_manager_for_android(tree))

    def test_android_ondevice_self_check_and_zip_alignment(self):
        if str(ANDROID_PY) not in sys.path:
            sys.path.insert(0, str(ANDROID_PY))
        try:
            ondev = _load_module("gos_android_ondevice", ANDROID_PY / "gos_android_ondevice.py")
        except ModuleNotFoundError as exc:
            self.skipTest(f"Optional runtime dependency unavailable: {exc}")

        status = ondev.self_check()
        self.assertTrue(status.startswith("ok UnityPy="), status)

        manifest = (
            "1.4.2-recompv1".encode("utf-16le")
            + b"\x08\x00\x00\x10\x65\x00\x00\x00"
        )
        nested = io.BytesIO()
        with zipfile.ZipFile(nested, "w") as base:
            base.writestr("AndroidManifest.xml", manifest)
        patched = ondev._patch_base_resource_identity(nested.getvalue())
        with zipfile.ZipFile(io.BytesIO(patched)) as base:
            result = base.read("AndroidManifest.xml")
        self.assertIn("1.4.2-recompv16".encode("utf-16le"), result)
        self.assertIn(b"\x08\x00\x00\x10\x74\x00\x00\x00", result)
        prior = "1.4.2-recompv15".encode("utf-16le") + b"\x08\x00\x00\x10\x73\x00\x00\x00"
        with zipfile.ZipFile(io.BytesIO(ondev._patch_base_resource_identity(nested.getvalue()))) as base:
            self.assertIn("1.4.2-recompv16".encode("utf-16le"), base.read("AndroidManifest.xml"))

        with tempfile.TemporaryDirectory() as td:
            out_zip = Path(td) / "aligned.apk"
            with zipfile.ZipFile(out_zip, "w", allowZip64=False) as zout:
                for idx in range(6):
                    name = f"assets/test_{'x' * idx}.bin"
                    info = ondev._aligned_zipinfo(zout, name, align=4)
                    zout.writestr(info, b"A" * (idx + 1))
                # Also verify streaming zout.open(info, "w") keeps 4-byte alignment
                s_info = ondev._aligned_zipinfo(zout, "assets/streamed.ab", align=4)
                with zout.open(s_info, "w") as dst:
                    dst.write(b"STREAMED_PAYLOAD_12345")

            raw = out_zip.read_bytes()
            with zipfile.ZipFile(out_zip, "r") as zin:
                for info in zin.infolist():
                    off = info.header_offset
                    self.assertEqual(raw[off : off + 4], b"PK\x03\x04")
                    nlen, xlen = struct.unpack_from("<HH", raw, off + 26)
                    data_offset = off + 30 + nlen + xlen
                    self.assertEqual(
                        data_offset % 4,
                        0,
                        f"{info.filename} data_offset={data_offset} is not 4-byte aligned",
                    )

    def test_windows_builder_stored_entries_are_four_byte_aligned(self):
        """Parity with the on-device builder: released Windows APKs must keep a
        4-byte-aligned resource table even when installed without zipalign."""
        win = _load_module("gos_builder_win_align", WIN_BUILDER)
        with tempfile.TemporaryDirectory() as td:
            out_zip = Path(td) / "aligned.apk"
            with zipfile.ZipFile(out_zip, "w", allowZip64=False) as zout:
                for idx in range(6):
                    name = f"assets/test_{'x' * idx}.bin"
                    zout.writestr(win._aligned_zipinfo(zout, name), b"A" * (idx + 1))
                # Streaming writes through zout.open(info, "w") stay aligned too.
                s_info = win._aligned_zipinfo(zout, "assets/streamed.ab")
                with zout.open(s_info, "w") as dst:
                    dst.write(b"STREAMED_PAYLOAD_12345")

            raw = out_zip.read_bytes()
            with zipfile.ZipFile(out_zip, "r") as zin:
                for info in zin.infolist():
                    off = info.header_offset
                    self.assertEqual(raw[off : off + 4], b"PK\x03\x04")
                    nlen, xlen = struct.unpack_from("<HH", raw, off + 26)
                    data_offset = off + 30 + nlen + xlen
                    self.assertEqual(
                        data_offset % 4,
                        0,
                        f"{info.filename} data_offset={data_offset} is not 4-byte aligned",
                    )

    def test_android_pipeline_fingerprint_changes_with_each_shader_script(self):
        if str(ANDROID_PY) not in sys.path:
            sys.path.insert(0, str(ANDROID_PY))
        try:
            ondev = _load_module("gos_android_ondevice_fingerprint", ANDROID_PY / "gos_android_ondevice.py")
        except ModuleNotFoundError as exc:
            self.skipTest(f"Optional runtime dependency unavailable: {exc}")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in ("gos_android_ondevice.py", "convert_shaders_gles3.py", "convert_shaders.py", "msl2gles3.py", "msl2hlsl.py"):
                (root / name).write_bytes((ANDROID_PY / name).read_bytes())
            original = ondev.__file__
            ondev.__file__ = str(root / "gos_android_ondevice.py")
            try:
                baseline = ondev._pipeline_fingerprint()
                for name in ("convert_shaders_gles3.py", "convert_shaders.py", "msl2gles3.py", "msl2hlsl.py"):
                    target = root / name
                    target.write_bytes(target.read_bytes() + b"\n# synthetic cache invalidation\n")
                    self.assertNotEqual(baseline, ondev._pipeline_fingerprint(), name)
                    target.write_bytes((ANDROID_PY / name).read_bytes())
            finally:
                ondev.__file__ = original

    def test_target_platform_patch_only_rewrites_version22_ios(self):
        if str(ANDROID_PY) not in sys.path:
            sys.path.insert(0, str(ANDROID_PY))
        try:
            ondev = _load_module("gos_android_ondevice", ANDROID_PY / "gos_android_ondevice.py")
        except ModuleNotFoundError as exc:
            self.skipTest(f"Optional runtime dependency unavailable: {exc}")

        buf = bytearray(96)
        struct.pack_into(">I", buf, 8, 22)
        buf[0x30:0x3C] = b"2020.3.30f1\x00"
        struct.pack_into("<I", buf, 0x3C, 9)  # iOS
        patched = ondev._patch_serialized_target_platform_bytes(bytes(buf))
        self.assertEqual(struct.unpack_from("<I", patched, 0x3C)[0], 13)  # Android

        # Non-iOS target should remain untouched
        struct.pack_into("<I", buf, 0x3C, 5)
        self.assertEqual(ondev._patch_serialized_target_platform_bytes(bytes(buf)), bytes(buf))

    def test_windows_builder_rejects_invalid_request_schema(self):
        if not WIN_BUILDER.is_file():
            self.skipTest("Windows builder source absent")
        try:
            wb = _load_module("gos_builder", WIN_BUILDER)
        except ModuleNotFoundError as exc:
            self.skipTest(f"Windows builder dependency unavailable: {exc}")

        with self.assertRaises(ValueError):
            wb._validate_request({"schema": 2})
        with self.assertRaises(ValueError):
            wb._validate_request({"schema": 1, "profile_id": "invalid"})

    def test_cgbi_to_png_decodes_premultiplied_bgra(self):
        if str(ANDROID_PY) not in sys.path:
            sys.path.insert(0, str(ANDROID_PY))
        try:
            ondev = _load_module("gos_android_ondevice", ANDROID_PY / "gos_android_ondevice.py")
        except ModuleNotFoundError as exc:
            self.skipTest(f"Optional runtime dependency unavailable: {exc}")

        # Build a 2x1 CgBI PNG: premultiplied BGRA pixel (B=0, G=128, R=255, A=255) and (B=0, G=0, R=128, A=128)
        raw_scanline = b"\x00" + bytes((0, 128, 255, 255, 0, 0, 128, 128))
        comp = zlib.compressobj(level=6, wbits=-15)
        idat = comp.compress(raw_scanline) + comp.flush()
        cgbi_png = (
            b"\x89PNG\r\n\x1a\n"
            + ondev._png_chunk(b"CgBI", b"\x30\x00\x20\x02")
            + ondev._png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 6, 0, 0, 0))
            + ondev._png_chunk(b"IDAT", idat)
            + ondev._png_chunk(b"IEND", b"")
        )
        out_png = ondev._cgbi_to_png_bytes(cgbi_png)
        self.assertTrue(out_png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertNotIn(b"CgBI", out_png)
        # Decompress IDAT from converted PNG and confirm straight RGBA
        idat_len, ctype = struct.unpack(">I4s", out_png[33:41])
        self.assertEqual(ctype, b"IDAT")
        decompressed = zlib.decompress(out_png[41 : 41 + idat_len])
        self.assertEqual(decompressed[0], 0)
        self.assertEqual(tuple(decompressed[1:5]), (255, 128, 0, 255))
        self.assertEqual(tuple(decompressed[5:9]), (255, 0, 0, 128))

    def test_msl2gles3_trims_unused_helpers_and_avoids_illegal_ivec_mix(self):
        shader_dir = str(REPO / "tools" / "shaders")
        if shader_dir not in sys.path:
            sys.path.insert(0, shader_dir)
        import msl2gles3

        self.assertNotIn("mix(a, b, c);\nivec2 _sel", msl2gles3.HELPER_DEFS)
        self.assertNotIn("ivec2 _sel(ivec2 a, ivec2 b, bvec2 c) { return mix", msl2gles3.HELPER_DEFS)
        self.assertNotIn("uvec2 _sel(uvec2 a, uvec2 b, bvec2 c) { return mix", msl2gles3.HELPER_DEFS)

        trimmed = msl2gles3._select_helpers("x = _sanitize_out(vec4(1.0)); y = _safe_sqrt(2.0);")
        self.assertIn("_sanitize_out", trimmed)
        self.assertIn("_safe_sqrt", trimmed)
        self.assertNotIn("_bfeU", trimmed)
        self.assertNotIn("_safe_rsqrt", trimmed)

    def test_msl2gles3_rejects_malformed_texture_calls_as_unsupported(self):
        shader_dir = str(REPO / "tools" / "shaders")
        if shader_dir not in sys.path:
            sys.path.insert(0, shader_dir)
        import msl2gles3

        with self.assertRaises(msl2gles3.Unsupported):
            msl2gles3._rewrite_exprs("tex.sample(sampler)")


if __name__ == "__main__":
    unittest.main()
