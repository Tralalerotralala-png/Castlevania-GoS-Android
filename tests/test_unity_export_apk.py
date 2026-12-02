import importlib.util
import tempfile
from pathlib import Path
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("unityapk", Path(__file__).resolve().parents[1] / "tools/build_unity_export_apk.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

BADGING = "package: name='org.gosrecomp.unityhostprobe' versionCode='1' versionName='0.1-unity-probe'\n"
SIGNING = "Verifies\nVerified\nVerified using v1 scheme (JAR signing): true\nVerified using v2 scheme (APK Signature Scheme v2): true\nVerified: true\n"

class UnityExportApkTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.aar = self.root / "source.aar"
        self.apk = self.root / "launcher.apk"
        with zipfile.ZipFile(self.aar, "w") as z:
            z.writestr("jni/arm64-v8a/libgos_unity_bridge.so", b"bridge test fixture")
        self.libs = {
            "lib/arm64-v8a/libgos_unity_bridge.so": b"bridge test fixture",
            "lib/arm64-v8a/libunity.so": b"unity test fixture",
            "lib/arm64-v8a/libil2cpp.so": b"il2cpp test fixture",
        }
        self.write_apk()

    def write_apk(self):
        with zipfile.ZipFile(self.apk, "w") as z:
            for name, data in self.libs.items():
                z.writestr(name, data)

    def test_valid_synthetic_package(self):
        result = M.audit_apk(self.apk, self.aar, BADGING, SIGNING)
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(result["device_test_observed"])
        self.assertTrue(result["bridge_byte_identical_to_source_aar"])

    def test_wrong_package_rejected(self):
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            M.audit_apk(self.apk, self.aar, BADGING.replace("unityhostprobe", "other"), SIGNING)

    def test_wrong_version_rejected(self):
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            M.audit_apk(self.apk, self.aar, BADGING.replace("0.1-unity-probe", "9.9"), SIGNING)

    def test_unsigned_rejected(self):
        with self.assertRaisesRegex(ValueError, "signature"):
            M.audit_apk(self.apk, self.aar, BADGING, "Verified: false")

    def test_missing_bridge_rejected(self):
        del self.libs["lib/arm64-v8a/libgos_unity_bridge.so"]
        self.write_apk()
        with self.assertRaisesRegex(ValueError, "missing required"):
            M.audit_apk(self.apk, self.aar, BADGING, SIGNING)

    def test_missing_engine_rejected(self):
        del self.libs["lib/arm64-v8a/libil2cpp.so"]
        self.write_apk()
        with self.assertRaisesRegex(ValueError, "missing required"):
            M.audit_apk(self.apk, self.aar, BADGING, SIGNING)

    def test_changed_bridge_rejected(self):
        self.libs["lib/arm64-v8a/libgos_unity_bridge.so"] = b"wrong"
        self.write_apk()
        with self.assertRaisesRegex(ValueError, "does not match"):
            M.audit_apk(self.apk, self.aar, BADGING, SIGNING)

    def test_other_abi_rejected(self):
        self.libs["lib/x86/libsomething.so"] = b"not arm64"
        self.write_apk()
        with self.assertRaisesRegex(ValueError, "non-ARM64"):
            M.audit_apk(self.apk, self.aar, BADGING, SIGNING)

if __name__ == "__main__":
    unittest.main()
