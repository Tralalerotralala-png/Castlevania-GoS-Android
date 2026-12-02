"""Package-manager status handling through real child processes, no device writes."""
from pathlib import Path
import sys
import tempfile
import threading
import unittest

from gos_setup.common import SetupError
from gos_setup.process import ProcessRunner


class InstallDiagnosticTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.runner = ProcessRunner(threading.Event())

    def invoke(self, output, exit_code=1, label="Android installation"):
        return self.runner.run(
            [sys.executable, "-c", "import sys; sys.stderr.buffer.write(sys.argv[1].encode('utf-8')); sys.exit(int(sys.argv[2]))",
             output, str(exit_code)], cwd=self.cwd, label=label, timeout=10,
        )

    def test_known_status_without_private_path_or_detail(self):
        for status, hint in (
            ("INSTALL_FAILED_UPDATE_INCOMPATIBLE", "signing certificates"),
            ("INSTALL_FAILED_INSUFFICIENT_STORAGE", "free space"),
            ("INSTALL_FAILED_NO_MATCHING_ABIS", "device ABI"),
            ("INSTALL_FAILED_INVALID_APK", "checksum"),
            ("INSTALL_PARSE_FAILED_NO_CERTIFICATES", "signature"),
        ):
            with self.subTest(status=status), self.assertRaises(SetupError) as caught:
                self.invoke("adb: failed to install C:\\PRIVATE-PATH\\game.apk: Failure [" + status + ": PRIVATE-DETAIL]\r\n")
            message = str(caught.exception)
            self.assertIn(status, message)
            self.assertIn(hint, message)
            self.assertNotIn("PRIVATE", message)

    def test_zero_exit_with_failure_is_not_success(self):
        with self.assertRaisesRegex(SetupError, "INSTALL_FAILED_VERSION_DOWNGRADE"):
            self.invoke("Failure [INSTALL_FAILED_VERSION_DOWNGRADE]\nSuccess\n", exit_code=0)

    def test_unknown_and_conflicting_statuses_are_not_disclosed(self):
        for output in (
            "Failure [PRIVATE_DEVICE_TOKEN: PRIVATE-DETAIL]\n",
            "Failure [INSTALL_FAILED_INVALID_APK]\nFailure [INSTALL_FAILED_INSUFFICIENT_STORAGE]\n",
        ):
            with self.subTest(output=output), self.assertRaisesRegex(SetupError, "without an unambiguous") as caught:
                self.invoke(output)
            self.assertNotIn("PRIVATE", str(caught.exception))
            self.assertNotIn("INSTALL_FAILED_", str(caught.exception))

    def test_transport_failure_is_not_mislabeled_as_package_rejection(self):
        with self.assertRaisesRegex(SetupError, "no successful installation was confirmed") as caught:
            self.invoke("adb: device PRIVATE-SERIAL disconnected\n")
        self.assertNotIn("PRIVATE-SERIAL", str(caught.exception))

    def test_success_is_preserved(self):
        for output in ("Success\n", "Success\r\n"):
            with self.subTest(output=output):
                self.assertEqual(self.invoke(output, exit_code=0), output)

    def test_other_tools_keep_generic_private_error(self):
        with self.assertRaisesRegex(SetupError, "Fixture failed") as caught:
            self.invoke("Failure [INSTALL_FAILED_INVALID_APK: PRIVATE-DETAIL]\n", label="Fixture")
        self.assertNotIn("INSTALL_FAILED_INVALID_APK", str(caught.exception))
        self.assertNotIn("PRIVATE-DETAIL", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
