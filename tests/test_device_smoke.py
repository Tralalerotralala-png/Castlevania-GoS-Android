import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess

spec = importlib.util.spec_from_file_location("smoke", Path(__file__).resolve().parents[1] / "tools/device_smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)

class DeviceSmokeTests(unittest.TestCase):
    def test_only_authorized_online_device(self):
        devices = "List of devices attached\nA1 device product:foo\nB2 unauthorized\nC3 offline\n"
        self.assertEqual(smoke.parse_devices(devices), ["A1"])
    def test_no_device(self):
        self.assertEqual(smoke.parse_devices("List of devices attached\n\n"), [])
    def test_exact_package(self):
        self.assertTrue(smoke.package_installed("package:org.gosrecomp.touchprobe\n", smoke.PACKAGE))
        self.assertFalse(smoke.package_installed("package:org.gosrecomp.touchprobe.fake\n", smoke.PACKAGE))
    def test_launcher_requires_injected_event(self):
        self.assertTrue(smoke.launch_success("Events injected: 1\n"))
        self.assertFalse(smoke.launch_success("No activities found to run, monkey aborted\n"))
        self.assertFalse(smoke.launch_success("Events injected: 0\n"))
    def test_install_requires_success_not_just_zero_exit(self):
        self.assertTrue(smoke.install_success("Performing Streamed Install\nSuccess\n"))
        self.assertFalse(smoke.install_success("Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]"))
        self.assertFalse(smoke.install_success(""))

    def test_pid_must_be_numeric(self):
        self.assertTrue(smoke.valid_pid("1234"))
        self.assertTrue(smoke.valid_pid("1234 5678"))
        self.assertFalse(smoke.valid_pid(""))
        self.assertFalse(smoke.valid_pid("error: device offline"))

    def test_logcat_capture_preserves_early_crash_before_long_tail(self):
        crash = ("E AndroidRuntime: FATAL EXCEPTION: main\n"
                 "E AndroidRuntime: Process: org.gosrecomp.touchprobe, PID: 123\n")
        text = crash + "I Unity: synthetic output\n" * 1000
        with patch.object(smoke.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, text, "")):
            captured = smoke.run(["adb", "-s", "fixture", "logcat", "-d", "-v", "threadtime"])
            self.assertEqual(captured["stdout"], text)
            self.assertEqual(len(smoke.target_crashes(captured["stdout"], smoke.PACKAGE, "123")[0]), 1)
            ordinary = smoke.run(["adb", "shell", "echo", "fixture"])
            self.assertEqual(len(ordinary["stdout"]), 12000)

    def test_unrelated_crash_does_not_fail_target(self):
        log = "E AndroidRuntime: FATAL EXCEPTION: main\nE AndroidRuntime: Process: com.other.app, PID: 999\n"
        self.assertEqual(smoke.target_crashes(log, smoke.PACKAGE, "123"), ([], []))

    def test_target_java_crash_is_attributed(self):
        log = "E AndroidRuntime: FATAL EXCEPTION: main\nE AndroidRuntime: Process: org.gosrecomp.touchprobe, PID: 123\n"
        self.assertEqual(len(smoke.target_crashes(log, smoke.PACKAGE, "123")[0]), 1)

    def test_native_crash_pid_attribution(self):
        log = "F libc: Fatal signal 11 (SIGSEGV), code 1, fault addr 0x0 in tid 123, pid 123 (touchprobe)"
        self.assertEqual(len(smoke.target_crashes(log, smoke.PACKAGE, "123")[1]), 1)
        self.assertEqual(smoke.target_crashes(log, smoke.PACKAGE, "999"), ([], []))

    def test_unity_host_identity_and_version(self):
        self.assertEqual(smoke.VERSIONS[smoke.UNITY_PACKAGE], ("0.1-unity-probe", 1))
        identity = "  versionCode=1 minSdk=26 targetSdk=30\n  versionName=0.1-unity-probe\n"
        self.assertTrue(smoke.installed_version_matches(identity, *smoke.VERSIONS[smoke.UNITY_PACKAGE]))
        self.assertFalse(smoke.installed_version_matches(identity, *smoke.VERSIONS[smoke.PACKAGE]))
    def test_device_unrelated_crash_not_attributed_to_unity(self):
        log = "F libc: Fatal signal 11, pid 999 in com.unrelated.app\\n"
        self.assertEqual(smoke.target_crashes(log, smoke.UNITY_PACKAGE, "123"), ([], []))
    def test_unity_java_crash_attributed(self):
        log = "E AndroidRuntime: FATAL EXCEPTION: main\\nE AndroidRuntime: Process: org.gosrecomp.unityhostprobe, PID: 123\\n"
        self.assertEqual(len(smoke.target_crashes(log, smoke.UNITY_PACKAGE, "123")[0]), 1)
    def test_expected_version_constants(self):
        self.assertEqual(smoke.PACKAGE, "org.gosrecomp.touchprobe")
    def test_missing_apk_is_blocked_without_adb(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = type("Args", (), {"apk": str(Path(tmp)/"absent.apk"), "out":tmp, "package":smoke.PACKAGE, "adb":"adb", "serial":"missing"})()
            with self.assertRaisesRegex(RuntimeError, "APK not found"):
                smoke.collect(args)
    def test_offline_serial_does_not_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = Path(tmp)/"test.apk"
            apk.write_bytes(b"not an actual APK fixture")
            original = smoke.run
            commands = []
            def fake_run(argv, timeout=45):
                commands.append(argv)
                return {"command":argv, "code":0, "stdout":"List of devices attached\nX unauthorized\n", "stderr":""}
            smoke.run = fake_run
            self.addCleanup(lambda: setattr(smoke,"run",original))
            args = type("Args", (), {"apk":str(apk), "out":tmp, "package":smoke.PACKAGE, "adb":"adb", "serial":"X"})()
            result = smoke.collect(args)
            self.assertEqual(result["status"], "BLOCKED")
            self.assertFalse(result["device_test_observed"])
            self.assertEqual(len(commands), 1)

class DiagnosticBoundaryTests(unittest.TestCase):
    """Synthetic command transcripts; never connect to a device."""
    def exercise(self, *, retained=False, version="0.1-unity-probe", install_code=0,
                 install_output="Success", launch_output="Events injected: 1"):
        with tempfile.TemporaryDirectory() as tmp:
            apk = Path(tmp) / "fixture.apk"
            apk.write_bytes(b"synthetic APK")
            package = smoke.UNITY_PACKAGE
            args = type("Args", (), {"apk": str(apk), "out": tmp, "package": package,
                "adb": "adb", "serial": "fixture", "aapt": "aapt"})()
            adb = ["adb", "-s", "fixture"]
            expected = [
                (["adb", "devices", "-l"], 0, "List of devices attached\nfixture device\n"),
                (adb + ["shell", "getprop", "ro.product.cpu.abi"], 0, "arm64-v8a"),
                (adb + ["shell", "getconf", "PAGESIZE"], 0, "16384"),
                (adb + ["shell", "getprop", "ro.build.version.release"], 0, "15"),
                (adb + ["shell", "getprop", "ro.build.version.sdk"], 0, "35"),
                (adb + ["shell", "pm", "list", "packages", "-u", package], 0,
                 "package:" + package if retained else ""),
            ]
            if not retained:
                expected.append((["aapt", "dump", "badging", str(apk.resolve())], 0,
                    f"package: name='{package}' versionCode='1' versionName='{version}'"))
                if version == "0.1-unity-probe":
                    expected.extend([
                        (adb + ["logcat", "-c"], 0, ""),
                        (adb + ["install", str(apk.resolve())], install_code, install_output),
                    ])
                    if install_code == 0 and install_output == "Success":
                        expected.extend([
                            (adb + ["shell", "pm", "list", "packages", package], 0, "package:" + package),
                            (adb + ["shell", "dumpsys", "package", package], 0,
                             "versionCode=1\nversionName=0.1-unity-probe"),
                            (adb + ["shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"], 0, launch_output),
                        ])
                        if launch_output == "Events injected: 1":
                            expected.extend([(adb + ["shell", "pidof", package], 0, "123")] * 2)
                    expected.append((adb + ["logcat", "-d", "-v", "threadtime"], 0, ""))
            def fake_run(argv, timeout=45):
                self.assertTrue(expected, "Unexpected command after the final permitted stage")
                command, code, output = expected.pop(0)
                self.assertEqual(argv, command)
                return {"command": argv, "code": code, "stdout": output, "stderr": ""}
            with patch.object(smoke, "run", side_effect=fake_run), patch.object(smoke.time, "sleep"):
                report = smoke.collect(args)
            self.assertFalse(expected, "Expected stage was skipped")
            self.assertFalse(report["game_ready"])
            return report, (Path(tmp) / "logcat.txt").exists()

    def test_retained_shared_package_is_not_replaced(self):
        report, captured = self.exercise(retained=True)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertIn("Shared Unity package", report["error"])
        self.assertFalse(report["device_test_observed"])
        self.assertFalse(captured)

    def test_playable_package_version_is_not_a_probe(self):
        report, captured = self.exercise(version="1.4.1-local")
        self.assertEqual(report["status"], "BLOCKED")
        self.assertIn("not the selected diagnostic", report["error"])
        self.assertFalse(report["device_test_observed"])
        self.assertFalse(captured)

    def test_package_manager_rejection_never_runs_launcher(self):
        for code in (0, 1):
            with self.subTest(code=code):
                report, captured = self.exercise(install_code=code,
                    install_output="Failure [INSTALL_FAILED_INVALID_APK]")
                self.assertEqual(report["status"], "BLOCKED")
                self.assertFalse(report["device_test_observed"])
                self.assertTrue(captured)
                self.assertEqual(report["steps"][-1]["stage"], "install")

    def test_launch_rejection_is_distinct_from_install_rejection(self):
        report, captured = self.exercise(launch_output="No activities found")
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(report["device_test_observed"])
        self.assertTrue(captured)
        self.assertEqual(report["steps"][-1]["stage"], "launcher_smoke")

    def test_successful_diagnostic_is_not_gameplay(self):
        report, captured = self.exercise()
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["device_test_observed"])
        self.assertTrue(captured)
        self.assertEqual(report["steps"][-1]["stage"], "pidof_stability")


if __name__ == "__main__":
    unittest.main()
