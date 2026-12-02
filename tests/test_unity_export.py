import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("audit", Path(__file__).resolve().parents[1] / "tools/verify_unity_export.py")
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)

def elf(align=16384, machine=183):
    data = bytearray(256)
    data[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<HH", data, 16, 3, machine)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, 1)
    struct.pack_into("<I", data, 64, 1)
    struct.pack_into("<Q", data, 64 + 48, align)
    return data

class UnityExportAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "launcher").mkdir()
        self.native = self.root / "unityLibrary/src/main/jniLibs/arm64-v8a"
        self.native.mkdir(parents=True)
        (self.root / "settings.gradle").write_text("include ':launcher', ':unityLibrary'\n")
        for name in M.ENGINE_LIBS:
            (self.native / name).write_bytes(elf())

    def test_valid_static_export(self):
        result = M.audit(self.root)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["unity_engine_16kb_elf_alignment"], "PASS")
        self.assertFalse(result["device_test_observed"])
        self.assertFalse(result["game_ready"])

    def test_unaligned_engine_reported_not_hidden(self):
        (self.native / "libunity.so").write_bytes(elf(4096))
        result = M.audit(self.root)
        self.assertEqual(result["unity_engine_16kb_elf_alignment"], "FAIL")
        self.assertEqual(result["status"], "PASS")

    def test_missing_engine_fails_closed(self):
        (self.native / "libil2cpp.so").unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            M.audit(self.root)

    def test_no_gradle_settings_fails(self):
        (self.root / "settings.gradle").unlink()
        with self.assertRaisesRegex(ValueError, "Gradle settings"):
            M.audit(self.root)

    def test_no_launcher_fails(self):
        (self.root / "launcher").rmdir()
        with self.assertRaisesRegex(ValueError, "launcher"):
            M.audit(self.root)

    def test_wrong_arch_fails(self):
        (self.native / "libunity.so").write_bytes(elf(machine=62))
        with self.assertRaisesRegex(ValueError, "AArch64"):
            M.audit(self.root)

    def test_non_arm64_library_fails(self):
        other = self.root / "unityLibrary/src/main/jniLibs/armeabi-v7a"
        other.mkdir()
        (other / "libfoo.so").write_bytes(elf())
        with self.assertRaisesRegex(ValueError, "Non-ARM64"):
            M.audit(self.root)

    def test_duplicate_library_fails(self):
        other = self.root / "unityLibrary/libs/arm64-v8a"
        other.mkdir(parents=True)
        (other / "libunity.so").write_bytes(elf())
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            M.audit(self.root)

if __name__ == "__main__":
    unittest.main()
