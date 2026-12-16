"""Independent release-controller regressions; Android interactions are simulated."""
from __future__ import annotations

from pathlib import Path
import hashlib
import json
import threading
import unittest
from unittest.mock import patch
import zipfile

from gos_setup.apk import audit_apk
from gos_setup.controller import allows_legacy_zipalign
from gos_setup.common import SetupError, sha256_file, strict_json
from gos_setup.process import ProcessRunner
from gos_setup.provider import load_provider
import test_setup as fixtures


class StrictAbsentPackageRunner(fixtures.FixtureRunner):
    """AOSP pm path exits 1 when the package is not installed."""
    def run(self, argv, **kwargs):
        if "path" in argv and not self.existing:
            raise SetupError("Fixture: pm path returned exit 1 for absent package")
        return super().run(argv, **kwargs)


class ControllerReviewTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SetupTests("test_synthetic_build_binds_payload_output_and_authenticated_receipt")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.controller = self.fixture.controller
        self.runner = self.fixture.runner

    def test_text_probe_never_guesses_or_leaves_a_target_file_after_failure(self):
        from unittest.mock import Mock
        provider = Mock()
        provider.tool.side_effect = lambda name: name
        with patch.object(self.controller, "_devices", return_value=[
                {"device_id": "chosen", "status": "device"}]), patch.object(self.runner, "run") as run:
            for device in (None, "", "missing", "not a device"):
                self.assertFalse(self.controller._text_es31(provider, device))
            run.assert_not_called()
            for answer, ok in (("driver warning\nGOS_TEXT_310\n", True), ("GOS_TEXT_300", False),
                               ("", False), ("bad GOS_TEXT_310", False), (SetupError("timeout"), False)):
                run.reset_mock()
                run.side_effect = ["", "", answer, ""]
                self.assertEqual(self.controller._text_es31(provider, "chosen"), ok)
                calls = [c.args[0] for c in run.call_args_list]
                self.assertTrue(all(c[:3] == ["adb", "-s", "chosen"] for c in calls))
                self.assertEqual(calls[-1][3:], ["shell", "rm", "-f", calls[0][-1]])

    def test_clean_install_queries_presence_before_pm_path(self):
        runner = StrictAbsentPackageRunner()
        self.fixture.runner = self.controller._runner = runner
        result = self.fixture.build()
        installed = self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertEqual(installed["status"], "installed")
        index = next(i for i, args in enumerate(runner.calls) if "install" in args)
        self.assertFalse(any("path" in args for args in runner.calls[:index]))
        self.assertTrue(any("packages" in args for args in runner.calls[:index]))

    def test_same_signer_update_accepts_android_randomized_tilde_paths(self):
        result = self.fixture.build()
        self.runner.existing = True
        installed = self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertEqual(installed["status"], "installed")
        pulls = [args for args in self.runner.calls if "pull" in args]
        self.assertEqual(len(pulls), 1)
        self.assertIn("/data/app/~~opaque==/synthetic-random==/base.apk", pulls[0])
        self.assertFalse(any("uninstall" in args or "clear" in args for args in self.runner.calls))

    def test_post_install_checksum_mismatch_never_claims_verified_install(self):
        result = self.fixture.build()
        original = self.runner.run
        def wrong_readback(argv, **kwargs):
            if "sha256sum" in argv:
                return "f" * 64 + "  /data/app/~~opaque==/synthetic-random==/base.apk\n"
            return original(argv, **kwargs)
        self.runner.run = wrong_readback
        with self.assertRaisesRegex(SetupError, "installed the app.*checksum"):
            self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertEqual(sum("install" in args for args in self.runner.calls), 1)
        self.assertFalse(any("uninstall" in args or "clear" in args for args in self.runner.calls))

    def test_existing_split_package_is_left_untouched(self):
        result = self.fixture.build()
        self.runner.existing = True
        original = self.runner.run
        def split_path(argv, **kwargs):
            if "path" in argv:
                return ("package:/data/app/~~opaque==/synthetic-random==/base.apk\n"
                        "package:/data/app/~~opaque==/synthetic-random==/split_config.apk\n")
            return original(argv, **kwargs)
        self.runner.run = split_path
        with self.assertRaisesRegex(SetupError, "split|unsupported"):
            self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertFalse(any("install" in args or "uninstall" in args for args in self.runner.calls))

    def test_newer_installed_version_never_gets_downgraded(self):
        result = self.fixture.build()
        self.runner.existing = True
        original = self.runner.run
        def newer_manifest(argv, **kwargs):
            if "badging" in argv and str(argv[-1]).endswith("installed.apk"):
                return fixtures.BADGING.replace("versionCode='1'", "versionCode='2'")
            return original(argv, **kwargs)
        self.runner.run = newer_manifest
        with self.assertRaisesRegex(SetupError, "newer app"):
            self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertFalse(any("install" in args or "-d" in args for args in self.runner.calls))

    def test_android_without_getconf_uses_measured_kernel_page_size(self):
        result = self.fixture.build()
        original = self.runner.run
        def no_getconf(argv, **kwargs):
            if "getconf" in argv:
                raise SetupError("getconf: not found")
            if "/proc/self/smaps" in argv:
                return "KernelPageSize:        4 kB\n"
            return original(argv, **kwargs)
        self.runner.run = no_getconf
        self.assertEqual(self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")["status"], "installed")

    def test_unrecognized_memory_page_size_is_not_assumed_compatible(self):
        result = self.fixture.build()
        original = self.runner.run
        def page_size(argv, **kwargs):
            return "65536" if "PAGESIZE" in argv else original(argv, **kwargs)
        self.runner.run = page_size
        with self.assertRaisesRegex(SetupError, "memory-page size"):
            self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertFalse(any("install" in args for args in self.runner.calls))

    def test_changed_provider_cannot_consume_completed_receipt(self):
        result = self.fixture.build()
        (self.fixture.provider_file.parent / "tool.exe").write_bytes(b"unexpected replacement")
        with self.assertRaisesRegex(SetupError, "checksum"):
            self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertFalse(any("install" in args for args in self.runner.calls))

    def test_builder_cannot_change_signing_tools_before_receiving_password(self):
        original = self.runner.run
        def alter_tool(argv, **kwargs):
            result = original(argv, **kwargs)
            if Path(argv[0]).name == "builder.exe":
                (self.fixture.provider_file.parent / "tool.exe").write_bytes(b"changed during build")
            return result
        self.runner.run = alter_tool
        with self.assertRaisesRegex(SetupError, "checksum"):
            self.fixture.build()
        self.assertFalse(any("-genkeypair" in args or "sign" in args for args in self.runner.calls))

    def test_cancel_after_signed_hash_does_not_publish_completed_receipt(self):
        def cancel_after_digest(path, *args, **kwargs):
            result = sha256_file(path, *args, **kwargs)
            if Path(path).name == "signed.apk":
                self.controller.cancel()
            return result
        with patch("gos_setup.controller.sha256_file", cancel_after_digest):
            with self.assertRaisesRegex(SetupError, "cancelled"):
                self.fixture.build()
        outputs = self.fixture.root / "outputs"
        self.assertFalse(list(outputs.glob("*/build-receipt.json")))

    def test_malformed_tool_values_raise_actionable_error(self):
        for malformed in ([], {}):
            with self.subTest(malformed=malformed):
                data = strict_json(self.fixture.provider_file)
                data["tools"]["java"] = malformed
                self.fixture.provider_file.write_text(json.dumps(data))
                with self.assertRaises(SetupError):
                    load_provider(self.fixture.provider_file)

    def test_apk_embedded_nul_name_is_not_silently_truncated(self):
        apk = self.fixture.root / "nul.apk"
        fixtures.synthetic_apk(apk)
        with zipfile.ZipFile(apk, "a") as archive:
            archive.writestr("unrelatedXevil", b"synthetic")
        apk.write_bytes(apk.read_bytes().replace(b"unrelatedXevil", b"unrelated\x00evil"))
        with self.assertRaises(SetupError):
            audit_apk(apk, framework_sha256=hashlib.sha256(fixtures.fake_framework()).hexdigest(),
                      metadata_sha256=hashlib.sha256(fixtures.fake_metadata()).hexdigest())

    def test_process_runner_refuses_windows_shell_script_entrypoints(self):
        runner = ProcessRunner(threading.Event())
        for suffix in (".cmd", ".bat", ".ps1"):
            with self.subTest(suffix=suffix), patch("gos_setup.process.subprocess.Popen") as launch:
                with self.assertRaises(SetupError):
                    runner.run([str(self.fixture.root / ("tool" + suffix))], cwd=self.fixture.root, label="Fixture")
                launch.assert_not_called()

    def test_fast_multibyte_stdout_is_bounded_in_bytes_before_decoding(self):
        class ImmediateChild:
            returncode = 0
            pid = 1
            def __init__(inner, *args, **kwargs):
                kwargs["stdout"].write(b"\xc3\xa9" * (8 * 1024 * 1024 + 1))
                kwargs["stdout"].flush()
            def poll(inner):
                return 0
        with patch("gos_setup.process.subprocess.Popen", ImmediateChild):
            with self.assertRaisesRegex(SetupError, "oversized|too much"):
                ProcessRunner(threading.Event()).run(["synthetic.exe"], cwd=self.fixture.root, label="Fixture")

    def test_zipalign_p4_fallback_only_for_compressed_16k_elf_apks(self):
        result_calls = []
        original_run = self.runner.run
        original_apk = fixtures.synthetic_apk

        def legacy_zipalign(argv, **kwargs):
            result_calls.append((kwargs.get("label"), list(argv)))
            if kwargs.get("label", "").startswith("APK alignment") and "-P" in argv:
                raise SetupError("zipalign exited 2: unknown option -P")
            if kwargs.get("label") == "APK alignment" and "-p" in argv:
                import shutil
                shutil.copyfile(argv[-2], argv[-1])
                return ""
            if kwargs.get("label") == "APK alignment verification" and "-p" in argv:
                return ""
            return original_run(argv, **kwargs)

        def packaged_apk(path, *, mode):
            original_apk(path, native_align=16384 if mode != "4k" else 4096)
            with zipfile.ZipFile(path) as source:
                members = [(entry.filename, source.read(entry)) for entry in source.infolist()]
            with zipfile.ZipFile(path, "w") as target:
                for name, data in members:
                    compressed = name.startswith("lib/") and (
                        mode in ("compressed", "4k") or
                        (mode == "mixed" and name.endswith("libmain.so")))
                    target.writestr(name, data, compress_type=(
                        zipfile.ZIP_DEFLATED if compressed else zipfile.ZIP_STORED))

        self.runner.run = legacy_zipalign
        with patch.object(fixtures, "synthetic_apk", side_effect=lambda p: packaged_apk(p, mode="compressed")):
            built = self.fixture.build()
        self.assertEqual(built["status"], "built")
        receipt = strict_json(Path(built["receipt_path"]))
        self.assertTrue(receipt["audit"]["all_native_libraries_compressed"])
        self.assertTrue(any(lbl == "APK alignment" and "-p" in a for lbl, a in result_calls))
        self.assertTrue(any(lbl == "APK alignment verification" and "-p" in a for lbl, a in result_calls))
        result_calls.clear()
        self.assertEqual(self.controller.install(Path(built["receipt_path"]), "SYNTHETIC")["status"], "installed")
        self.assertTrue(any(lbl == "APK alignment verification" and "-p" in a for lbl, a in result_calls))

        for mode in ("stored", "mixed", "4k"):
            with self.subTest(mode=mode):
                result_calls.clear()
                with patch.object(fixtures, "synthetic_apk", side_effect=lambda p: packaged_apk(p, mode=mode)):
                    with self.assertRaisesRegex(SetupError, "unknown option -P"):
                        self.fixture.build()
                self.assertFalse(any("-p" in a for _, a in result_calls))

    def test_old_or_inconsistent_receipt_cannot_authorize_legacy_zipalign(self):
        for audit in (
            {"all_native_libraries_stored": False, "elf_16k_compatible": True},
            {"all_native_libraries_stored": True, "all_native_libraries_compressed": True,
             "elf_16k_compatible": True},
            {"all_native_libraries_stored": False, "all_native_libraries_compressed": True,
             "elf_16k_compatible": False},
        ):
            with self.subTest(audit=audit):
                self.assertFalse(allows_legacy_zipalign(audit))

    def test_signed_packaging_change_rejected_before_receipt(self):
        original = self.runner.run
        def changed_signing(argv, **kwargs):
            result = original(argv, **kwargs)
            if "sign" in argv:
                signed = Path(argv[argv.index("--out") + 1])
                with zipfile.ZipFile(signed) as source:
                    members = [(entry.filename, source.read(entry)) for entry in source.infolist()]
                with zipfile.ZipFile(signed, "w", compression=zipfile.ZIP_DEFLATED) as target:
                    for name, data in members:
                        target.writestr(name, data)
            return result
        self.runner.run = changed_signing
        with self.assertRaisesRegex(SetupError, "packaging properties changed"):
            self.fixture.build()
        self.assertFalse(list((self.fixture.root / "outputs").glob("*/build-receipt.json")))

    def test_same_size_payload_change_stops_before_install_and_original_retries(self):
        result = self.fixture.build()
        changed_path = self.fixture.root / "changed-baseline.apk"
        changed_path.write_bytes(Path(result["apk_path"]).read_bytes())
        fixtures.rewrite_indexed_asset(changed_path, "ab/synthetic.ab", lambda data: bytes([data[0] ^ 1]) + data[1:])
        changed = changed_path.read_bytes()
        self.runner.existing = True
        original = self.runner.run

        def pull_changed(argv, **kwargs):
            if "pull" in argv:
                self.runner.calls.append(list(map(str, argv)))
                Path(argv[-1]).write_bytes(changed)
                return ""
            return original(argv, **kwargs)

        self.runner.run = pull_changed
        with self.assertRaisesRegex(SetupError, "stopped before any phone writes"):
            self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertFalse(any(arg == "install" for args in self.runner.calls for arg in args))
        self.assertFalse(any("uninstall" in args or "clear" in args for args in self.runner.calls))
        self.runner.run = original
        self.runner.calls.clear()
        installed = self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertEqual(installed["payload_transition"], "identical")
        self.assertFalse(installed["gameplay_verified"])

    def test_removed_index_row_does_not_block_update_or_delete_data(self):
        result = self.fixture.build()
        installed_bytes = fixtures.with_extra_payload(Path(result["apk_path"]).read_bytes(), "ab/retired.ab", b"retained")
        self.runner.existing = True
        original = self.runner.run

        def pull_baseline(argv, **kwargs):
            if "pull" in argv:
                self.runner.calls.append(list(map(str, argv)))
                Path(argv[-1]).write_bytes(installed_bytes)
                return ""
            return original(argv, **kwargs)

        self.runner.run = pull_baseline
        installed = self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertEqual(installed["payload_transition"], "removed-only")
        self.assertTrue(any(arg == "install" for args in self.runner.calls for arg in args))
        self.assertFalse(any("uninstall" in args or "clear" in args for args in self.runner.calls))

    def test_fresh_install_has_no_payload_comparison(self):
        result = self.fixture.build()
        installed = self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertEqual(installed["payload_transition"], "fresh")
        self.assertFalse(any("pull" in args for args in self.runner.calls))

    def test_unreadable_installed_index_stops_before_install(self):
        result = self.fixture.build()
        self.runner.existing = True
        original = self.runner.run

        def pull_damaged(argv, **kwargs):
            if "pull" in argv:
                self.runner.calls.append(list(map(str, argv)))
                Path(argv[-1]).write_bytes(b"not a package")
                return ""
            return original(argv, **kwargs)

        self.runner.run = pull_damaged
        with self.assertRaisesRegex(SetupError, "could not be compared"):
            self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertFalse(any(arg == "install" for args in self.runner.calls for arg in args))
        self.assertFalse(any("uninstall" in args or "clear" in args for args in self.runner.calls))


if __name__ == "__main__":
    unittest.main()
