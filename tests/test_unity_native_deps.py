import importlib.util
from pathlib import Path
import unittest
import hashlib
import tempfile
from unittest.mock import patch
import zipfile
import subprocess
import shutil

spec = importlib.util.spec_from_file_location("deps", Path(__file__).resolve().parents[1] / "tools/verify_unity_native_deps.py")
deps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deps)

def entry(dynamic=""):
    return {"sha256": "fixture-only", "dynamic": dynamic}

def needed(*names):
    return "\n".join("0x0000000000000001 (NEEDED) Shared library: [" + n + "]" for n in names)

class NativeClosureTests(unittest.TestCase):
    def setUp(self):
        self.libs = {name: entry() for name in deps.REQUIRED}

    def test_empty_closure(self):
        self.assertEqual(len(deps.evaluate(self.libs)), 3)

    def test_android_platform_dependency(self):
        self.libs["libunity.so"] = entry(needed("liblog.so", "libandroid.so"))
        self.assertEqual(deps.evaluate(self.libs)["libunity.so"]["platform_dependencies"], ["libandroid.so", "liblog.so"])

    def test_packaged_dependency(self):
        self.libs["libunity.so"] = entry(needed("libil2cpp.so"))
        self.assertEqual(deps.evaluate(self.libs)["libunity.so"]["packaged_dependencies"], ["libil2cpp.so"])

    def test_missing_third_party_dependency_rejected(self):
        self.libs["libunity.so"] = entry(needed("libthirdparty.so"))
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            deps.evaluate(self.libs)

    def test_missing_cxx_shared_rejected(self):
        self.libs["libunity.so"] = entry(needed("libc++_shared.so"))
        with self.assertRaisesRegex(ValueError, "libc\\+\\+_shared"):
            deps.evaluate(self.libs)

    def test_bundled_cxx_shared_accepted(self):
        self.libs["libc++_shared.so"] = entry()
        self.libs["libunity.so"] = entry(needed("libc++_shared.so"))
        self.assertEqual(len(deps.evaluate(self.libs)), 4)

    def test_soname_mismatch_rejected(self):
        self.libs["libunity.so"] = entry("0x000000000000000e (SONAME) Library soname: [libwrong.so]")
        with self.assertRaisesRegex(ValueError, "SONAME mismatch"):
            deps.evaluate(self.libs)

    def test_duplicate_needed_rejected(self):
        self.libs["libunity.so"] = entry(needed("liblog.so", "liblog.so"))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            deps.evaluate(self.libs)

    def test_missing_engine_rejected(self):
        self.libs.pop("libil2cpp.so")
        with self.assertRaisesRegex(ValueError, "Missing required"):
            deps.evaluate(self.libs)

    def test_suspicious_needed_path_rejected(self):
        self.libs["libunity.so"] = entry(needed("../libbad.so"))
        with self.assertRaisesRegex(ValueError, "Invalid"):
            deps.evaluate(self.libs)

    def test_game_profile_requires_libmain_not_probe_bridge(self):
        libs = {name: entry() for name in ("libunity.so", "libil2cpp.so", "libmain.so")}
        self.assertEqual(len(deps.evaluate(libs, profile="game")), 3)
        with self.assertRaisesRegex(ValueError, "libgos_unity_bridge"):
            deps.evaluate(libs)
        with self.assertRaisesRegex(ValueError, "libmain"):
            deps.evaluate(self.libs, profile="game")

    def test_game_profile_checks_transitive_dependencies(self):
        libs = {name: entry() for name in ("libunity.so", "libil2cpp.so", "libmain.so")}
        libs["libmain.so"] = entry(needed("libunity.so"))
        libs["libunity.so"] = entry(needed("libvendor_missing.so"))
        with self.assertRaisesRegex(ValueError, "libvendor_missing"):
            deps.evaluate(libs, profile="game")

    def test_streaming_game_apk_hashes_and_readelf_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            apk = Path(temp) / "synthetic.apk"
            reader = Path(temp) / "readelf"
            reader.touch()
            fixtures = {}
            with zipfile.ZipFile(apk, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for i, name in enumerate(("libunity.so", "libil2cpp.so", "libmain.so")):
                    header = b"\x7fELF\x02\x01" + bytes(10) + b"\x03\x00\xb7\x00"
                    data = header + bytes([i]) * (2 * 1024 * 1024 + 37)
                    fixtures[name] = data
                    archive.writestr("lib/arm64-v8a/" + name, data)
            expected = hashlib.sha256(apk.read_bytes()).hexdigest()
            seen = []

            def fake_readelf(args, **kwargs):
                with open(args[-1], "rb") as stream:
                    data = stream.read()
                name = next(name for name, content in fixtures.items() if data == content)
                seen.append(name)
                return subprocess.CompletedProcess(args, 0, "", "")

            with patch.object(Path, "read_bytes", side_effect=AssertionError("whole APK read")), \
                    patch.object(zipfile.ZipFile, "read", side_effect=AssertionError("whole native member read")), \
                    patch.object(deps.subprocess, "run", side_effect=fake_readelf):
                result = deps.inspect(apk, reader, profile="game")
            self.assertEqual(set(seen), set(fixtures))
            self.assertEqual(result["apk_sha256"], expected)
            self.assertEqual(result["profile"], "game")
            self.assertFalse(result["game_ready"])
            self.assertFalse(result["device_test_observed"])
            for name, data in fixtures.items():
                self.assertEqual(result["native_libraries"][name]["sha256"], hashlib.sha256(data).hexdigest())

class ApiStubTests(unittest.TestCase):
    def test_version_owner_is_index_specific_and_weak_import_is_optional(self):
        symbols = """Symbol table '.dynsym' contains 4 entries:
  1: 0000000000000000 0 FUNC GLOBAL DEFAULT UND same@V1 (2)
  2: 0000000000000000 0 FUNC GLOBAL DEFAULT UND same@V1 (3)
  3: 0000000000000000 0 FUNC WEAK DEFAULT UND optional@V1 (2)
"""
        versions = """Version needs section '.gnu.version_r' contains 2 entries:
  000000: Version: 1 File: liblog.so Cnt: 1
  0x0010: Name: V1 Flags: none Version: 2
  0x0020: Version: 1 File: libc.so Cnt: 1
  0x0030: Name: V1 Flags: none Version: 3
"""
        self.assertEqual(deps.versioned_imports(symbols, versions),
                         {("liblog.so", "same", "V1"), ("libc.so", "same", "V1")})
        with self.assertRaisesRegex(ValueError, "ownership"):
            deps.versioned_imports(symbols.replace(" (2)", ""), versions)
        with self.assertRaisesRegex(ValueError, "symbol table"):
            deps.versioned_imports("unexpected tool output", versions)

    @unittest.skipUnless(all(shutil.which(x) for x in ("clang", "ld.lld", "readelf")),
                         "requires Clang/LLD and GNU readelf for real ARM64 ELF fixtures")
    def test_real_arm64_api_stub_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sysroot = root / "sysroot"
            def api_dir(api):
                directory = sysroot / "usr/lib/aarch64-linux-android" / str(api)
                directory.mkdir(parents=True)
                return directory

            def link(output, source, *flags):
                src = root / "fixture.c"
                src.write_text(source)
                subprocess.run(["clang", "--target=aarch64-linux-android30", "-fuse-ld=lld",
                                "-nostdlib", "-shared", "-Wl,-soname," + output.name,
                                "-o", str(output), str(src), *flags], check=True, capture_output=True)

            version = root / "version.map"
            version.write_text("V1 { global: newer; local: *; };\n")
            newest = api_dir(30)
            link(newest / "liblog.so", "int newer(void){return 1;}", "-Wl,--version-script=" + str(version))
            older = api_dir(21)
            version.write_text("V1 { global: older; local: *; };\n")
            link(older / "liblog.so", "int older(void){return 1;}", "-Wl,--version-script=" + str(version))
            wrong_version = api_dir(28)
            version.write_text("V2 { global: newer; local: *; };\n")
            link(wrong_version / "liblog.so", "int newer(void){return 1;}", "-Wl,--version-script=" + str(version))
            api_dir(26)
            link(root / "libmain.so", "extern int newer(void); int entry(void){return newer();}",
                 "-L" + str(newest), "-llog")
            for name in ("libunity.so", "libil2cpp.so"):
                link(root / name, "int entry(void){return 0;}")
            apk = root / "synthetic.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                for name in deps.GAME_REQUIRED:
                    archive.write(root / name, "lib/arm64-v8a/" + name)
            reader = shutil.which("readelf")
            legacy = deps.inspect(apk, reader, profile="game")
            self.assertEqual(legacy["api_stub_audit"], "NOT REQUESTED")
            result = deps.inspect(apk, reader, profile="game", ndk_sysroot=sysroot, android_api=30)
            self.assertEqual(result["api_stub_audit"]["platform_libraries_checked"], ["liblog.so"])
            self.assertEqual(result["api_stub_audit"]["strong_versioned_platform_imports_checked"]["libmain.so"], 1)
            self.assertEqual(result["apk_sha256"], legacy["apk_sha256"])
            self.assertFalse(result["game_ready"])
            for api in (21, 28):
                with self.subTest(api=api), self.assertRaisesRegex(ValueError, "lacks newer@V1"):
                    deps.inspect(apk, reader, profile="game", ndk_sysroot=sysroot, android_api=api)
            with self.assertRaisesRegex(ValueError, "not in NDK ARM64 API 26"):
                deps.inspect(apk, reader, profile="game", ndk_sysroot=sysroot, android_api=26)
            with self.assertRaisesRegex(ValueError, "Supply both"):
                deps.inspect(apk, reader, profile="game", android_api=30)
            with self.assertRaisesRegex(ValueError, "stub directory missing"):
                deps.inspect(apk, reader, profile="game", ndk_sysroot=sysroot, android_api=29)


if __name__ == "__main__":
    unittest.main()
