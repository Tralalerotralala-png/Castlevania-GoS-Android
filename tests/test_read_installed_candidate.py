import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from read_installed_candidate import collect


class ReadInstalledTests(unittest.TestCase):
    path = "/data/app/~~abc==/org.gosrecomp.android-foo==/base.apk"

    def run_probe(self, paths, digest=None):
        responses = ["36", "4096", "x86_64,arm64-v8a", paths]
        if digest:
            responses.append(digest + "  " + self.path)
        shell = Mock(side_effect=responses)
        result = collect(shell, "org.gosrecomp.android", "a" * 64)
        self.assertNotIn(self.path, str(result))
        return result

    def test_match_and_mismatch(self):
        for digest, status in [("a", "match"), ("b", "different_apk")]:
            result = self.run_probe("package:" + self.path, digest * 64)
            self.assertEqual(result["result"], status)
            self.assertTrue(result["arm64_supported"])

    def test_missing_or_split(self):
        self.assertEqual(self.run_probe("")["result"], "no_package_path")
        self.assertEqual(self.run_probe("package:a\npackage:b")["result"], "split_installation")

    def test_invalid_path_and_digest(self):
        for path, digest in [("/data/app/foo;bar/base.apk", None),
                             ("/data/app/../base.apk", None), (self.path, "invalid")]:
            with self.assertRaises(ValueError):
                self.run_probe("package:" + path, digest)

class AdbFailureTests(unittest.TestCase):
    def test_missing_package_and_transport_failure(self):
        import subprocess
        from unittest.mock import patch
        from read_installed_candidate import read_shell
        for stderr in ("", "device disconnected"):
            with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", stderr)):
                if stderr:
                    with self.assertRaises(subprocess.CalledProcessError):
                        read_shell(["adb"], "pm", "path", "org.gosrecomp.android")
                else:
                    self.assertEqual(read_shell(["adb"], "pm", "path", "org.gosrecomp.android"), "")

class PiePageSizeTests(unittest.TestCase):
    def test_missing_getconf_uses_procfs(self):
        import subprocess
        responses = ["28", subprocess.CalledProcessError(127, "getconf"),
                     "KernelPageSize:        4 kB", "x86_64,arm64-v8a", ""]
        result = collect(Mock(side_effect=responses), "org.gosrecomp.android", "a" * 64)
        self.assertEqual(result["page_size"], 4096)

    def test_transport_failure_does_not_trigger_fallback(self):
        import subprocess
        shell = Mock(side_effect=["28", subprocess.CalledProcessError(1, "adb")])
        with self.assertRaises(subprocess.CalledProcessError):
            collect(shell, "org.gosrecomp.android", "a" * 64)
        self.assertEqual(shell.call_count, 2)

class PresentationTests(unittest.TestCase):
    def test_only_actual_unity_surface_timestamps_count(self):
        from read_installed_candidate import unity_presentation
        package = "org.gosrecomp.android"
        layer = "SurfaceView - " + package + "/com.unity3d.player.UnityPlayerActivity#0"
        for timestamps, expected in [("0 0 0", "no_presentation_timestamp_observed"),
                                     ("1 9223372036854775807 2", "no_presentation_timestamp_observed"),
                                     ("1 2 3", "presentation_timestamp_observed")]:
            shell = Mock(side_effect=[layer, "Total number of currently running services:0\n16666666\n" + timestamps])
            self.assertEqual(unity_presentation(shell, package), expected)
        self.assertEqual(unity_presentation(Mock(return_value="Background for -" + layer), package),
                         "unity_layer_unresolved")
