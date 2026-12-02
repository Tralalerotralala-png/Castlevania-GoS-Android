import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("bridge", Path(__file__).resolve().parents[1] / "tools/verify_unity_bridge_export.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

class BridgeExportTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.export = self.root / "export"
        (self.export / "launcher").mkdir(parents=True)
        self.libs = self.export / "unityLibrary/libs"
        self.libs.mkdir(parents=True)
        self.source = self.root / "source.aar"
        with zipfile.ZipFile(self.source, "w") as z:
            z.writestr("jni/arm64-v8a/libgos_unity_bridge.so", b"synthetic native test fixture")
        self.target = self.libs / "GoSUnityBridge.aar"
        self.target.write_bytes(self.source.read_bytes())

    def test_exact_aar_retained(self):
        result = M.audit(self.export, self.source)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["source_aar_sha256"], result["exported_aar_sha256"])
        self.assertFalse(result["native_packaging_verified"])

    def test_missing_exported_aar(self):
        self.target.unlink()
        with self.assertRaisesRegex(ValueError, "exactly one"):
            M.audit(self.export, self.source)

    def test_modified_aar_rejected(self):
        self.target.write_bytes(self.target.read_bytes()+b"modified")
        with self.assertRaisesRegex(ValueError, "exactly one"):
            M.audit(self.export, self.source)

    def test_duplicate_identical_aar_rejected(self):
        (self.libs / "copy.aar").write_bytes(self.source.read_bytes())
        with self.assertRaisesRegex(ValueError, "exactly one"):
            M.audit(self.export, self.source)

    def test_missing_native_entry_rejected(self):
        with zipfile.ZipFile(self.source, "w") as z:
            z.writestr("classes.jar", b"fixture")
        with self.assertRaisesRegex(ValueError, "missing ARM64"):
            M.audit(self.export, self.source)

    def test_missing_launcher_rejected(self):
        (self.export / "launcher").rmdir()
        with self.assertRaisesRegex(ValueError, "Not a Unity Android Gradle export"):
            M.audit(self.export, self.source)

if __name__ == "__main__":
    unittest.main()
