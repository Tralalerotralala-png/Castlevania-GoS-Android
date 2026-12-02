"""Synthetic host regressions plus a separate mandatory-in-CI compiled AAR check."""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prepare_unity_host", ROOT / "tools/prepare_unity_host.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def write_fixture(path, *, machine=183, alignment=16384, missing_lib=False):
    # Header-only synthetic ELF: parser fixture, not an executable library.
    elf = bytearray(120)
    elf[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<HH", elf, 16, 3, machine)
    struct.pack_into("<Q", elf, 32, 64)
    struct.pack_into("<HH", elf, 54, 56, 1)
    struct.pack_into("<I", elf, 64, 1)
    struct.pack_into("<Q", elf, 112, alignment)
    jar = io.BytesIO()
    with zipfile.ZipFile(jar, "w") as archive:
        archive.writestr("fixture.txt", b"synthetic, not Java bytecode")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AndroidManifest.xml", b"<manifest/>")
        archive.writestr("classes.jar", jar.getvalue())
        if not missing_lib:
            archive.writestr(module.AAR_LIB_PATH, elf)


class UnityHostStagingFixtureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.project = self.home / "sample"
        for name, content in (
            ("ProjectSettings/ProjectVersion.txt", "m_EditorVersion: 2020.3.30f1\n"),
            ("Assets/Editor/GoSAndroidHostExport.cs", "// fixture"),
            ("Assets/GoSAndroid/GoSBridgeProbe.cs", "// fixture"),
            ("Packages/manifest.json", "{}"),
        ):
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        self.report = self.home / "build-evidence/staging.json"
        self.aar = self.home / "synthetic.aar"
        write_fixture(self.aar)

    def test_synthetic_staging_preserves_bytes_and_is_not_gameplay(self):
        result = module.prepare(self.aar, self.project, self.report)
        self.assertEqual((self.project / module.DEST_AAR).read_bytes(), self.aar.read_bytes())
        self.assertEqual(result["native_load_alignments"], [16384])
        self.assertFalse(result["game_ready"])
        self.assertEqual(result["game_content"], "none")
        self.assertEqual(json.loads(self.report.read_text()), result)

    def test_wrong_editor_version_is_rejected(self):
        (self.project / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2021.3.0f1\n")
        with self.assertRaisesRegex(ValueError, "pinned"):
            module.prepare(self.aar, self.project, self.report)

    def test_missing_compiled_aar_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing compiled AAR"):
            module.prepare(self.home / "missing.aar", self.project, self.report)

    def test_wrong_architecture_is_rejected(self):
        write_fixture(self.aar, machine=62)
        with self.assertRaisesRegex(ValueError, "AArch64"):
            module.prepare(self.aar, self.project, self.report)

    def test_missing_bridge_native_library_is_rejected(self):
        write_fixture(self.aar, missing_lib=True)
        with self.assertRaisesRegex(ValueError, "Missing required AAR entry"):
            module.prepare(self.aar, self.project, self.report)

    def test_4k_only_alignment_rejected_without_overwriting_existing_stage(self):
        module.prepare(self.aar, self.project, self.report)
        staged = self.project / module.DEST_AAR
        original = staged.read_bytes()
        report = self.report.read_bytes()
        write_fixture(self.aar, alignment=4096)
        with self.assertRaisesRegex(ValueError, "16-KB"):
            module.prepare(self.aar, self.project, self.report)
        self.assertEqual(staged.read_bytes(), original)
        self.assertEqual(self.report.read_bytes(), report)


class UnityHostStagingTests(unittest.TestCase):
    def test_valid_compiled_aar_stages_without_modification(self):
        configured = os.environ.get("GOS_TEST_AAR")
        aar = Path(configured or ROOT / "android/bridge/build/outputs/aar/unity-host-plugin-debug.aar")
        if not aar.is_file() and not configured and os.environ.get("CI", "").lower() != "true":
            self.skipTest("Actual compiled AAR unavailable; synthetic tests are separate")
        self.assertTrue(aar.is_file(), "Compiled AAR required in CI or when GOS_TEST_AAR is set")
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "sample"
            shutil.copytree(ROOT / "android/sample", project)
            report = Path(tmp) / "staging.json"
            result = module.prepare(aar, project, report)
            staged = project / module.DEST_AAR
            self.assertEqual(module.sha256(aar), module.sha256(staged))
            self.assertEqual(result["unity_editor_version_required"], "2020.3.30f1")
            self.assertTrue(result["native_load_alignments"])
            self.assertTrue(all(a >= 16384 and a % 16384 == 0 for a in result["native_load_alignments"]))
            self.assertFalse(result["game_ready"])
            self.assertEqual(json.loads(report.read_text())["status"], "PASS")

    def test_bridge_probe_filters_orphan_touches_and_exposes_native_counters(self):
        # Source-level guard only: no C# build/device evidence.
        source = (ROOT / "android/sample/Assets/GoSAndroid/GoSBridgeProbe.cs").read_text()
        for symbol in (
            "TouchPhase.Began", "TouchPhase.Ended", "TouchPhase.Moved",
            "TouchPhase.Canceled", "trackedFingerId",
            "touch.fingerId != trackedFingerId",
            "touch.phase != TouchPhase.Began",
            "nativeTouchSnapshot", "CancelTrackedTouch",
            "private void OnGUI()", "gameReady",
        ):
            self.assertIn(symbol, source)
        self.assertNotIn("Input.GetTouch(0)", source)

    def test_bridge_csharp_is_editor_export_not_game_loader(self):
        csharp = (ROOT / "android/sample/Assets/Editor/GoSAndroidHostExport.cs").read_text()
        for expected in ('ScriptingImplementation.IL2CPP','AndroidArchitecture.ARM64','"2020.3.30f1"','BuildPipeline.BuildPlayer','BuildOptions.None','SetCompatibleWithPlatform(BuildTarget.Android, true)','activeBuildTarget != BuildTarget.Android'):
            self.assertIn(expected, csharp)
        self.assertIn("-buildTarget Android", (ROOT / "tools/build_unity_host_export.sh").read_text())
        self.assertNotIn("macOS 1.4.2", csharp)

if __name__ == "__main__":
    unittest.main()
