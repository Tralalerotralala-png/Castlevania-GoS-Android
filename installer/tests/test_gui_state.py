import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from gos_setup.gui import SetupWindow
from gos_setup.gui_state import INSTALLER_VERSION, ViewState


class BuilderBadgeTests(unittest.TestCase):
    def test_reports_provider_availability_not_archive_provenance(self):
        for capabilities, status in (
            ({"build_available": False, "reason": "No default provider"}, "unavailable"),
            ({"build_available": False, "reason": "Invalid default provider"}, "unavailable"),
            ({"build_available": True}, "detected"),
        ):
            with self.subTest(capabilities=capabilities):
                window = SetupWindow.__new__(SetupWindow)
                window.state = ViewState()
                window.controller = Mock()
                window.controller.capabilities.return_value = capabilities
                window.builder_version_label = Mock()
                window.provider_text = Mock()
                window._sync = Mock()

                window.refresh_capabilities()
                window.builder_version_label.configure.assert_called_once_with(
                    text=f"Windows Builder v{INSTALLER_VERSION} · Bundled provider {status}"
                )
                window.state.select_provider(Path("custom.json"))
                window.refresh_capabilities()
                window.builder_version_label.configure.assert_called_once()


class ViewStateTests(unittest.TestCase):
    def ready(self):
        value = ViewState(output=Path("output"), build_available=True, install_available=True)
        value.select_image(Path("original.ipa"))
        return value

    def test_build_requires_successful_verification(self):
        state = self.ready()
        self.assertFalse(state.can_build)
        token = state.begin("inspect")
        state.complete(token, {"status": "verified"})
        self.assertTrue(state.can_build)

    def test_false_or_incomplete_verification_never_enables_build(self):
        for result in (None, {}, {"status": "failed"}, {"status": True}):
            state = self.ready()
            state.complete(state.begin("inspect"), result)
            self.assertFalse(state.can_build)

    def test_missing_provider_blocks_build_even_after_valid_image(self):
        state = self.ready()
        state.build_available = False
        state.complete(state.begin("inspect"), {"status": "verified"})
        self.assertFalse(state.can_build)
        with self.assertRaises(RuntimeError):
            state.begin("build")

    def test_only_complete_build_enables_install(self):
        state = self.ready()
        state.complete(state.begin("inspect"), {"status": "verified"})
        state.complete(state.begin("build"), {"status": "built", "apk_path": "game.apk", "sha256": "a" * 64})
        self.assertFalse(state.can_install)
        state.complete(state.begin("build"), {"status": "built", "apk_path": "game.apk", "sha256": "a" * 64, "receipt_path": "receipt.json"})
        self.assertTrue(state.can_install)

    def test_changing_image_invalidates_previous_result(self):
        state = self.ready()
        state.complete(state.begin("inspect"), {"status": "verified"})
        state.complete(state.begin("build"), {"status": "built", "apk_path": "game.apk", "sha256": "a" * 64, "receipt_path": "receipt.json"})
        state.select_image(Path("different.ipa"))
        self.assertFalse(state.can_install)
        self.assertFalse(state.verified)

    def test_stale_worker_cannot_approve_different_input(self):
        state = self.ready()
        token = state.begin("inspect")
        state.complete(token, error=RuntimeError("cancelled"))
        state.select_image(Path("different.ipa"))
        self.assertFalse(state.complete(token, {"status": "verified"}))
        self.assertFalse(state.verified)

    def test_busy_operations_are_serial(self):
        state = self.ready()
        state.begin("inspect")
        with self.assertRaises(RuntimeError):
            state.begin("devices")
        with self.assertRaises(RuntimeError):
            state.select_image(Path("different.ipa"))
        with self.assertRaises(RuntimeError):
            state.select_provider(Path("provider.json"))

    def test_failure_does_not_enable_install(self):
        state = self.ready()
        state.complete(state.begin("inspect"), {"status": "verified"})
        state.complete(state.begin("build"), error=RuntimeError("failed"))
        self.assertFalse(state.can_install)

    def test_install_success_requires_explicit_result(self):
        state = self.ready()
        state.receipt = Path("receipt.json")
        state.complete(state.begin("install"), {"status": "failed"})
        self.assertEqual("InvalidInstallResult", state.error_type)

    def test_bad_checksum_result_never_enables_install(self):
        state = self.ready()
        state.complete(state.begin("inspect"), {"status": "verified"})
        state.complete(state.begin("build"), {"status": "built", "apk_path": "game.apk", "sha256": "not-a-hash", "receipt_path": "receipt.json"})
        self.assertFalse(state.can_install)

    def test_report_excludes_paths_serials_and_raw_errors(self):
        state = self.ready()
        state.image = Path("/private/owner/game.ipa")
        state.devices = [{"device_id": "PRIVATE_SERIAL", "status": "device"}]
        state.complete(state.begin("inspect"), error=ValueError("secret credential /private/owner"))
        report = json.dumps(state.diagnostic())
        for forbidden in ("PRIVATE_SERIAL", "/private", "secret", "credential", "original.ipa"):
            self.assertNotIn(forbidden, report)


if __name__ == "__main__":
    unittest.main()
