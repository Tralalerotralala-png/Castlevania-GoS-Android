import importlib.util
import json
from unittest.mock import patch
import struct
import tempfile
from pathlib import Path
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("audit", Path(__file__).resolve().parents[1] / "tools/verify_packaged_unity_native.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

def elf(align=16384, machine=183):
    data = bytearray(128)
    data[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<HH", data, 16, 3, machine)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, 1)
    struct.pack_into("<I", data, 64, 1)
    struct.pack_into("<Q", data, 112, align)
    return bytes(data)

class PackagedNativeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.apk = Path(tmp.name) / "launcher.apk"
        self.libs = {name: elf() for name in M.REQUIRED}
        self.write()

    def write(self, compression=zipfile.ZIP_DEFLATED):
        with zipfile.ZipFile(self.apk, "w", compression=compression) as z:
            for name, data in self.libs.items():
                z.writestr(name, data)

    def test_arm64_and_16kb_elf_pass(self):
        result = M.inspect(self.apk)
        self.assertEqual(result["all_native_elf_16kb_alignment"], "PASS")
        self.assertFalse(result["device_test_observed"])

    def test_4kb_engine_reports_fail_without_claiming_runtime(self):
        self.libs[M.REQUIRED[0]] = elf(4096)
        self.write()
        result = M.inspect(self.apk)
        self.assertEqual(result["all_native_elf_16kb_alignment"], "FAIL")
        self.assertEqual(result["status"], "FAIL")

    def test_4kb_target_distinguishes_page_size_from_runtime_success(self):
        self.libs[M.REQUIRED[0]] = elf(4096)
        self.write()
        result = M.inspect(self.apk, page_size=4096)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["all_native_elf_4kb_alignment"], "PASS")
        self.assertEqual(result["all_native_elf_16kb_alignment"], "FAIL")
        self.assertFalse(result["game_ready"])

    def test_real_game_profile_requires_native_entry_library_not_probe_bridge(self):
        self.libs = {name: elf() for name in M.GAME_REQUIRED}
        self.write()
        result = M.inspect(self.apk, profile="game")
        self.assertEqual(result["status"], "PASS")
        with self.assertRaisesRegex(ValueError, "Missing Unity"):
            M.inspect(self.apk)
        del self.libs[M.GAME_REQUIRED[-1]]
        self.write()
        with self.assertRaisesRegex(ValueError, "Missing Unity"):
            M.inspect(self.apk, profile="game")

    def test_preflight_checks_elf_before_zip_alignment(self):
        self.libs = {name: elf() for name in M.GAME_REQUIRED}
        self.write(zipfile.ZIP_STORED)
        self.assertEqual(M.preflight_game_elf(self.apk, page_size=16384), 3)
        self.assertEqual(M.inspect(self.apk, profile="game")["status"], "FAIL")
        self.libs[M.GAME_REQUIRED[1]] = elf(4096)
        self.write()
        self.assertEqual(M.preflight_game_elf(self.apk, page_size=4096), 3)
        with self.assertRaisesRegex(ValueError, "libil2cpp.so"):
            M.preflight_game_elf(self.apk, page_size=16384)

    def test_preflight_requires_real_game_native_libraries(self):
        with self.assertRaisesRegex(ValueError, "Missing required game"):
            M.preflight_game_elf(self.apk, page_size=4096)

    def test_zipalign_flags_match_target_page_size(self):
        self.assertEqual(M.zipalign_flags(4096), ["-p", "4"])
        self.assertEqual(M.zipalign_flags(16384), ["-P", "16", "4"])
        with self.assertRaises(ValueError):
            M.zipalign_flags(65536)

    def test_invalid_load_segment_is_not_alignment_pass(self):
        for offset, virtual, filesz, memsz, align in (
            (0, 1, 1, 1, 16384),
            (0, 0, 129, 129, 16384),
            (0, 0, 20, 10, 16384),
            (0, 0, 1, 1, 24576),
        ):
            with self.subTest(offset=offset, virtual=virtual, filesz=filesz, memsz=memsz, align=align):
                data = bytearray(elf())
                struct.pack_into("<QQQQQQ", data, 72, offset, virtual, 0, filesz, memsz, align)
                self.libs[M.REQUIRED[0]] = data
                self.write()
                with self.assertRaisesRegex(ValueError, "PT_LOAD"):
                    M.inspect(self.apk)

    def test_streaming_hash_and_no_whole_apk_read(self):
        import hashlib
        expected = hashlib.sha256(self.apk.read_bytes()).hexdigest()
        with patch.object(Path, "read_bytes", side_effect=AssertionError("whole-file allocation")):
            result = M.inspect(self.apk)
        self.assertEqual(result["apk_sha256"], expected)
        for name, data in self.libs.items():
            self.assertEqual(result["native_libraries"][name]["sha256"], hashlib.sha256(data).hexdigest())

    def test_direct_map_policy_rejects_compressed_native_libraries(self):
        result = M.inspect(self.apk, require_stored_native=True)
        self.assertEqual(result["all_native_elf_16kb_alignment"], "PASS")
        self.assertFalse(result["all_native_libraries_stored"])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(M.inspect(self.apk)["status"], "PASS")

    def test_direct_map_policy_accepts_aligned_stored_libraries(self):
        with zipfile.ZipFile(self.apk, "w", compression=zipfile.ZIP_STORED) as z:
            for name, data in self.libs.items():
                info = zipfile.ZipInfo(name)
                info.compress_type = zipfile.ZIP_STORED
                base = z.fp.tell() + 30 + len(name.encode("ascii"))
                padding = (-base) % 16384
                if padding < 4:
                    padding += 16384
                info.extra = struct.pack("<HH", 0xCAFE, padding - 4) + bytes(padding - 4)
                z.writestr(info, data)
        result = M.inspect(self.apk, require_stored_native=True)
        self.assertTrue(result["all_native_libraries_stored"])
        self.assertEqual(result["all_stored_native_zip_16kb_alignment"], "PASS")
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(result["game_ready"])

    def test_unaligned_stored_zip_reports_fail(self):
        self.write(zipfile.ZIP_STORED)
        result = M.inspect(self.apk)
        self.assertEqual(result["all_stored_native_zip_16kb_alignment"], "FAIL")
        self.assertEqual(result["status"], "FAIL")

    def test_cli_exit_codes_and_report_match_alignment(self):
        report = self.apk.parent / "audit.json"
        cases = [
            (zipfile.ZIP_DEFLATED, 16384, 0, "PASS"),
            (zipfile.ZIP_DEFLATED, 4096, 1, "FAIL"),
            (zipfile.ZIP_STORED, 16384, 1, "FAIL"),
        ]
        for compression, alignment, expected_code, expected_status in cases:
            with self.subTest(compression=compression, alignment=alignment):
                self.libs[M.REQUIRED[0]] = elf(alignment)
                self.write(compression)
                with patch("sys.argv", ["audit", "--apk", str(self.apk), "--report", str(report)]):
                    self.assertEqual(M.main(), expected_code)
                self.assertEqual(json.loads(report.read_text())["status"], expected_status)

    def test_missing_engine_rejected(self):
        del self.libs[M.REQUIRED[1]]
        self.write()
        with self.assertRaisesRegex(ValueError, "Missing Unity"):
            M.inspect(self.apk)

    def test_wrong_abi_rejected(self):
        self.libs[M.REQUIRED[0]] = elf(machine=62)
        self.write()
        with self.assertRaisesRegex(ValueError, "AArch64"):
            M.inspect(self.apk)

    def test_other_abi_rejected(self):
        self.libs["lib/x86/libother.so"] = elf()
        self.write()
        with self.assertRaisesRegex(ValueError, "Non-ARM64"):
            M.inspect(self.apk)

    def test_corrupt_elf_rejected(self):
        self.libs[M.REQUIRED[0]] = b"not elf"
        self.write()
        with self.assertRaisesRegex(ValueError, "ELF64"):
            M.inspect(self.apk)

    def test_duplicate_zip_member_rejected(self):
        import warnings
        with zipfile.ZipFile(self.apk, "a") as z:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                z.writestr(M.REQUIRED[0], elf())
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            M.inspect(self.apk)

if __name__ == "__main__":
    unittest.main()
