"""Unit tests for Windows and on-device Android builder helpers (synthetic inputs only)."""
from __future__ import annotations

import importlib.util
import io
from pathlib import Path
import struct
import subprocess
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
    def test_android_per_build_text_mode_never_leaks(self):
        from unittest.mock import patch
        sys.path.insert(0, str(ANDROID_PY))
        try:
            builder = _load_module("text_target", ANDROID_PY / "gos_android_ondevice.py")
            msl = builder.convert_shaders_gles3.msl2gles3
            previous = msl.TMP_ES31
            with patch.object(builder, "_build", side_effect=lambda *args: msl.TMP_ES31):
                for value in (True, False, None, "true", 1, True):
                    self.assertIs(builder.build_from_ipa("", "", "", "", text310=value), value is True)
                    self.assertIs(msl.TMP_ES31, previous)
            with patch.object(builder, "_build", side_effect=RuntimeError), self.assertRaises(RuntimeError):
                builder.build_from_ipa("", "", "", "", text310=not previous)
            self.assertIs(msl.TMP_ES31, previous)
        finally:
            sys.path.remove(str(ANDROID_PY))

    def test_tmp_sampler_serialization_and_cold_warm_cache_parity(self):
        outputs = []
        for target in ("windows", "android"):
            result = subprocess.run(
                [sys.executable, str(REPO / "tests/tmp_sampler_fixture.py"), target],
                cwd=REPO, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            outputs.append(result.stdout.strip().splitlines()[-2:])
        self.assertEqual(len(outputs[0]), 2)
        self.assertEqual(*outputs)

    def test_player_component_keeps_original_launch_name(self):
        from unittest.mock import patch
        from xml.etree import ElementTree as ET
        ns = "{http://schemas.android.com/apk/res/android}"
        old = "com.unity3d.player.UnityPlayerActivity"
        new = "org.gosrecomp.bootstrap.GamePlayerActivity"
        builder = _load_module("player_manifest", WIN_BUILDER)
        for adapter in (False, True):
            with self.subTest(adapter=adapter), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for tool in ("build-tools/aapt2.exe", "android-30/android.jar"):
                    path = root / "tools" / tool
                    path.parent.mkdir(parents=True)
                    path.touch()
                with zipfile.ZipFile(io.BytesIO(), "w") as runtime, patch.object(builder, "_run"):
                    runtime.writestr("classes.dex", b"Lorg/gosrecomp/bootstrap/GamePlayerActivity;" if adapter else b"legacy")
                    builder._build_base_resources(root, runtime, root, builder.PUBLIC_PACKAGE,
                                                  builder.SUPPORTED_PROFILE, root, "117", "test")
                app = ET.parse(root / "AndroidManifest.xml").find("application")
                names = [a.get(ns + "name") for a in app.findall("activity")]
                self.assertIn(new if adapter else old, names)
                aliases = app.findall("activity-alias")
                self.assertEqual(len(aliases), int(adapter))
                if adapter:
                    self.assertEqual(aliases[0].get(ns + "name"), old)
                    self.assertEqual(aliases[0].get(ns + "targetActivity"), new)
                    self.assertEqual(aliases[0].get(ns + "exported"), "false")

    def test_android_template_rejects_overridden_or_missing_icons(self):
        from unittest.mock import patch
        with patch.dict(sys.modules, {"gos_builder": _load_module("gos_for_icons", WIN_BUILDER)}):
            template = _load_module("android_template", WIN_BUILDER.with_name("android_template.py"))
        with zipfile.ZipFile(io.BytesIO(), "w") as apk:
            for density in ("mdpi", "hdpi", "xhdpi", "xxhdpi"):
                apk.writestr(f"res/mipmap-{density}-v4/app_icon.png", b"icon")
            with self.assertRaisesRegex(ValueError, "xxxhdpi"):
                template.verify_icons(apk)
            apk.writestr("res/mipmap-xxxhdpi-v4/app_icon.png", b"icon")
            template.verify_icons(apk)
            apk.writestr("res/mipmap-anydpi-v26/app_icon.xml", b"override")
            with self.assertRaisesRegex(ValueError, "overrides"):
                template.verify_icons(apk)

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

    def test_movie_toggle_and_boot_policy(self):
        import hashlib
        from unittest.mock import patch
        with patch.object(sys, "path", [str(ANDROID_PY), *sys.path]):
            windows = _load_module("windows_movies", WIN_BUILDER)
            android = _load_module("android_movies", ANDROID_PY / "gos_android_ondevice.py")
            from startup_movie import SKIP_CLIP
        for builder in (windows, android):
            with self.subTest(builder=builder.__name__), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                src, dst = root / "source", root / "boot.config"
                src.write_text("hdr-display-enabled=1\nandroidRenderOutsideSafeArea=0\ngc-max-time-slice=9\nother=1")
                builder._patch_boot_config(src, dst)
                self.assertCountEqual(dst.read_text().splitlines(), [
                    "androidRenderOutsideSafeArea=1", "hdr-display-enabled=0",
                    "gc-max-time-slice=3", "androidStartInFullscreen=1", "other=1"])
                movies = root / "Movie"
                logos = [f"AppleLogo/lang/mv_splash_{i}.mp4" for i in range(9)]
                originals = logos + ["Opening.mp4", "Lucy.mp4", "Monologue_en.mp4",
                                     "Monologue_jp.mp4", "AppleLogo/other.mp4"]
                for name in originals:
                    p = movies / name
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(name.encode())
                indexes = []
                for args in ((), (True,), (False, True), (True, True), (False,)):
                    buf, rows = io.BytesIO(), []
                    with zipfile.ZipFile(buf, "w") as out:
                        builder.write_movies(out, movies, rows, *args)
                    indexes.append(rows)
                    self.assertEqual(len(rows), len(originals))
                    with zipfile.ZipFile(buf) as apk:
                        for name in originals:
                            replace = ((args and args[0] and name in logos) or
                                       (len(args) == 2 and args[1] and name == "Opening.mp4"))
                            expected = SKIP_CLIP if replace else name.encode()
                            self.assertIn(f"{hashlib.sha256(expected).hexdigest()}\t{len(expected)}\tMovie/{name}", rows)
                            direct = name.startswith("AppleLogo/") or name == "Opening.mp4"
                            self.assertEqual(apk.namelist().count("assets/Movie/" + name), int(direct))
                            for prefix in ["assets/gos-payload/"] + (["assets/"] if direct else []):
                                info = apk.getinfo(prefix + "Movie/" + name)
                                self.assertEqual(apk.read(info), expected)
                                self.assertEqual(info.compress_type, zipfile.ZIP_STORED)
                                off = info.header_offset
                                nl, xl = struct.unpack_from("<HH", buf.getvalue(), off + 26)
                                self.assertEqual((off + 30 + nl + xl) % 4, 0)
                self.assertEqual(indexes[0], indexes[-1])
                self.assertEqual(len(set(indexes[0]) - set(indexes[1])), 9)
                self.assertEqual(len(set(indexes[0]) - set(indexes[2])), 1)
                self.assertEqual(len(set(indexes[0]) - set(indexes[3])), 10)
                with self.assertRaises(ValueError):
                    builder.write_movies(None, movies, [], False, "false")
                (movies / "Opening.mp4").unlink()
                with self.assertRaisesRegex(ValueError, "Opening"):
                    builder.write_movies(None, movies, [], False, True)
                (movies / logos[0]).unlink()
                with self.assertRaises(ValueError):
                    builder.write_movies(None, movies, [], True)

    def test_opening_flag_reaches_both_builders_without_changing_text_or_logo_choice(self):
        import json
        from unittest.mock import patch
        with patch.object(sys, "path", [str(ANDROID_PY), *sys.path]):
            windows = _load_module("opening_windows", WIN_BUILDER)
            android = _load_module("opening_android", ANDROID_PY / "gos_android_ondevice.py")
        with patch.object(android, "_build") as build:
            android.build_from_ipa("app", "rt", "work", "apk", None, False, False, True)
            build.assert_called_once_with("app", "rt", "work", "apk", None, False, True, None)
            android.build_from_ipa("app", "rt", "work", "apk", None, False, True, version_code=121)
            self.assertEqual(build.call_args.args[-2:], (False, 121))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            request, result = root / "request.json", root / "result.json"
            request.write_text(json.dumps({k: "test" for k in (
                "request_id", "output_kind", "package_id", "donor_archive_sha256",
                "framework_sha256", "metadata_sha256")}))
            apk = root / "test.apk"
            apk.write_bytes(b"test")
            argv = ["builder", "--request", str(request), "--result", str(result), "--skip-opening-video"]
            with patch.object(sys, "argv", argv), patch.object(windows, "build_apk", return_value=apk) as build:
                self.assertEqual(windows.main(), 0)
            self.assertIs(build.call_args.args[0]["skip_opening_video"], True)
            receipt = json.loads(result.read_text())
            self.assertIs(receipt["skip_opening_video"], True)
            self.assertNotIn("skip_startup_splash", receipt)

    def test_synthetic_clip_structure(self):
        clip = _load_module("clip_helper", ANDROID_PY / "startup_movie.py").SKIP_CLIP

        def members(data):
            while data:
                size, kind = struct.unpack_from(">I4s", data)
                self.assertTrue(8 <= size <= len(data))
                yield kind, data[8:size]
                data = data[size:]

        def boxes(data):
            return dict(members(data))

        self.assertTrue(1024 <= len(clip) <= 4096)
        top = boxes(clip)
        self.assertTrue(top[b"mdat"])
        self.assertEqual(top[b"ftyp"][:4], b"isom")
        self.assertLess(list(top).index(b"moov"), list(top).index(b"mdat"))
        tracks = [boxes(boxes(track)[b"mdia"]) for kind, track in members(top[b"moov"])
                  if kind == b"trak"]
        self.assertCountEqual([t[b"hdlr"][8:12] for t in tracks], [b"vide", b"soun"])
        media, audio = sorted(tracks, key=lambda t: t[b"hdlr"][8:12] != b"vide")
        scale, ticks = struct.unpack_from(">II", media[b"mdhd"], 12)
        self.assertAlmostEqual(ticks / scale, 0.5)
        table = boxes(boxes(media[b"minf"])[b"stbl"])
        self.assertEqual(struct.unpack_from(">I", table[b"stsz"], 8)[0], 15)
        video = boxes(table[b"stsd"][8:])[b"avc1"]
        self.assertEqual(struct.unpack_from(">HH", video, 24), (512, 288))
        self.assertEqual(boxes(video[78:])[b"avcC"][1], 66)
        sound = boxes(boxes(audio[b"minf"])[b"stbl"])
        aac = boxes(sound[b"stsd"][8:])[b"mp4a"]
        self.assertEqual(struct.unpack_from(">H", aac, 16)[0], 2)
        self.assertEqual(struct.unpack_from(">I", aac, 24)[0], 48000 << 16)
        self.assertGreater(struct.unpack_from(">I", sound[b"stsz"], 8)[0], 1)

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

        def resources(version, es=0x30000):
            data = ("org.gosrecomp.android\0org.gosrecomp.bootstrap.SaveActivity\0" +
                    version + "\0").encode("utf-16le") + b"\x08\x00\x00\x10\x78\x00\x00\x00"
            data += b"\x08\x00\x00\x11" + struct.pack("<I", es)
            nested = io.BytesIO()
            with zipfile.ZipFile(nested, "w") as base:
                base.writestr("AndroidManifest.xml", struct.pack("<II", 0x80003, len(data)+8) + data)
                base.writestr("resources.arsc", b"table")
            return nested.getvalue()

        for version in ("1.4.2-recompv1", "1.4.2-recompv15", "1.4.2-recompv16", "1.4.2-recompv17", "1.4.2-recompv18", "1.4.2-recompv19", "1.4.2-recompv200"):
            with self.assertRaises(RuntimeError):
                ondev._checked_base_resources(resources(version))
        current = resources("1.4.2-recompv20")
        upgraded = resources("1.4.2-recompv20", 0x30001)
        self.assertEqual(ondev._checked_base_resources(upgraded, True), upgraded)
        with self.assertRaises(RuntimeError):
            ondev._checked_base_resources(upgraded)
        with self.assertRaises(RuntimeError):
            ondev._checked_base_resources(current, True)
        self.assertEqual(ondev._checked_base_resources(current), current)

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
        """Parity with the on-device builder: Windows APKs must keep a
        4-byte-aligned resource table even when installed without zipalign."""
        win = _load_module("gos_builder_win_align", WIN_BUILDER)
        with tempfile.TemporaryDirectory() as td:
            out_zip = Path(td) / "aligned.apk"
            with zipfile.ZipFile(out_zip, "w", allowZip64=False) as zout:
                for idx in range(6):
                    name = f"assets/test_{'x' * idx}.bin"
                    zout.writestr(win._aligned_zipinfo(zout, name), b"A" * (idx + 1))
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

    def test_shader_sources_match_android_builder_copies(self):
        names = (
            "convert_shaders.py",
            "convert_shaders_gles3.py",
            "gles3_rewrite.py",
            "msl2gles3.py",
            "msl2hlsl.py",
            "shader_blob.py",
        )
        desktop = REPO / "tools" / "shaders"
        android = ANDROID_PY
        for name in names:
            self.assertEqual(
                (desktop / name).read_bytes(),
                (android / name).read_bytes(),
                f"{name} drifted between tools/shaders and the Android builder",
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

    def test_msl2gles3_enables_runtime_patchable_uniform_locations(self):
        for rel in (REPO / "tools" / "shaders" / "msl2gles3.py", ANDROID_PY / "msl2gles3.py"):
            src = rel.read_text(encoding="utf-8")
            self.assertIn("#define UNITY_SUPPORTS_UNIFORM_LOCATION 1", src)
            self.assertIn("#if UNITY_SUPPORTS_UNIFORM_LOCATION && __VERSION__ >= 310", src)
            self.assertIn("#define UNITY_LOCATION(x) layout(location = x)", src)
            self.assertIn("#define HLSLCC_ENABLE_UNIFORM_BUFFERS 1", src)


if __name__ == "__main__":
    unittest.main()
