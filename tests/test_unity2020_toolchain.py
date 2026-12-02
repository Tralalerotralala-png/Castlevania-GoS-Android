import importlib.util
import tempfile
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location("gate", Path(__file__).resolve().parents[1] / "tools/verify_unity2020_toolchain.py")
G = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(G)

class Unity2020ToolchainTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name)
        self.project = self.home / "sample"
        (self.project / "ProjectSettings").mkdir(parents=True)
        (self.project / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2020.3.30f1\n")
        self.root = self.home / "AndroidPlayer"
        (self.root / "OpenJDK/bin").mkdir(parents=True)
        (self.root / "OpenJDK/bin/java").write_text("test fixture only")
        (self.root / "OpenJDK/release").write_text('JAVA_VERSION="1.8.0_312"\n')
        (self.root / "NDK").mkdir()
        (self.root / "NDK/source.properties").write_text("Pkg.Revision = 19.0.5232133\n")
        (self.root / "SDK/platforms/android-30").mkdir(parents=True)
        (self.root / "SDK/platforms/android-30/android.jar").write_text("synthetic fixture")
        (self.root / "SDK/build-tools/30.0.2").mkdir(parents=True)

    def test_valid_pinned_toolchain(self):
        report = G.inspect(self.project, self.root)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["ndk_version"], "19.0.5232133")
        self.assertEqual(report["required_ndk_major"], "19")
        self.assertTrue(report["agp8_ndk27_diagnostic_toolchain_not_reused"])
        self.assertFalse(report["unity_editor_version_verified"])

    def test_wrong_unity_project_rejected(self):
        (self.project / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2021.3.1f1\n")
        with self.assertRaisesRegex(ValueError, "exact Unity"):
            G.inspect(self.project, self.root)

    def test_jdk17_rejected(self):
        (self.root / "OpenJDK/release").write_text('JAVA_VERSION="17.0.10"\n')
        with self.assertRaisesRegex(ValueError, "JDK 8"):
            G.inspect(self.project, self.root)

    def test_ndk27_rejected(self):
        (self.root / "NDK/source.properties").write_text("Pkg.Revision = 27.2.12479018\n")
        with self.assertRaisesRegex(ValueError, "NDK r19"):
            G.inspect(self.project, self.root)

    def test_ndk21_rejected(self):
        (self.root / "NDK/source.properties").write_text("Pkg.Revision = 21.3.6528147\n")
        with self.assertRaisesRegex(ValueError, "NDK r19"):
            G.inspect(self.project, self.root)

    def test_supported_r19_revision_accepted(self):
        (self.root / "NDK/source.properties").write_text("Pkg.Revision = 19.2.5345600\n")
        report = G.inspect(self.project, self.root)
        self.assertEqual(report["ndk_version"], "19.2.5345600")

    def test_build_tools_35_only_rejected(self):
        (self.root / "SDK/build-tools/30.0.2").rmdir()
        (self.root / "SDK/build-tools/35.0.0").mkdir()
        with self.assertRaisesRegex(ValueError, "build-tools 30.0.2"):
            G.inspect(self.project, self.root)

    def test_other_legacy_build_tools_only_rejected(self):
        (self.root / "SDK/build-tools/30.0.2").rmdir()
        (self.root / "SDK/build-tools/29.0.3").mkdir()
        with self.assertRaisesRegex(ValueError, "build-tools 30.0.2"):
            G.inspect(self.project, self.root)

    def test_extra_modern_tools_do_not_override_pin(self):
        (self.root / "SDK/build-tools/35.0.0").mkdir()
        report = G.inspect(self.project, self.root)
        self.assertEqual(report["status"], "PASS")
        self.assertIn("30.0.2", report["compatible_android_build_tools"])

    def test_sdk_platform_missing_rejected(self):
        (self.root / "SDK/platforms/android-30/android.jar").unlink()
        with self.assertRaisesRegex(ValueError, "installed platform"):
            G.inspect(self.project, self.root)

    def test_editor_android_support_missing_rejected(self):
        with self.assertRaisesRegex(ValueError, "AndroidPlayer"):
            G.inspect(self.project, self.home / "absent")

    def test_missing_jdk_metadata_rejected(self):
        (self.root / "OpenJDK/release").unlink()
        with self.assertRaisesRegex(ValueError, "metadata"):
            G.inspect(self.project, self.root)

if __name__ == "__main__":
    unittest.main()
