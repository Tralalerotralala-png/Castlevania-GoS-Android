"""Protocol/failure tests with synthetic bytes; no game or Android signing claim."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from gos_setup.apk import INDEX, METADATA, PAYLOAD, audit_apk, parse_badging, parse_index, payload_transition
from gos_setup.common import SetupError, safe_relative, sha256_file, strict_json
from gos_setup.controller import SetupController
from gos_setup.donor import DonorPolicy
from gos_setup.process import ProcessRunner
from gos_setup.provider import PUBLIC_PACKAGE, load_provider
from gos_setup.signing import exclusive_setup_lock, signing_identity
from test_donor import fake_framework, fake_metadata


CERT = hashlib.sha256(b"synthetic certificate").hexdigest()
BADGING = ("package: name='" + PUBLIC_PACKAGE + "' versionCode='1' versionName='test'\n"
           "sdkVersion:'26'\nlaunchable-activity: name='org.gosrecomp.bootstrap.BootstrapActivity'\n")


def synthetic_elf(align=4096):
    data = bytearray(256)
    data[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHIQQQIHHHHHH", data, 16, 3, 183, 1, 0, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", data, 64, 1, 5, 0, 0, 0, 256, 256, align)
    return bytes(data)


def synthetic_apk(path, *, framework=None, metadata=None, corrupt=False, native_align=4096, omit=()):
    framework = framework or fake_framework()
    metadata = metadata or fake_metadata()
    payload = {"UnityFramework": framework, "ab/synthetic.ab": b"independent fixture"}
    rows = [f"{hashlib.sha256(data).hexdigest()}\t{len(data)}\t{name}" for name, data in payload.items()]
    files = {"AndroidManifest.xml": b"synthetic manifest", "classes.dex": b"synthetic dex",
             INDEX: (str(len(rows)) + "\n" + "\n".join(rows) + "\n").encode(), METADATA: metadata,
             "assets/bin/Data/globalgamemanagers": b"synthetic configuration"}
    files.update({PAYLOAD + k: v for k, v in payload.items()})
    files.update({"lib/arm64-v8a/" + name: synthetic_elf(native_align) for name in ("libmain.so", "libunity.so", "libil2cpp.so")})
    if corrupt:
        files[PAYLOAD + "ab/synthetic.ab"] = b"corrupt fixture"
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            if name not in omit:
                archive.writestr(name, data)


def rewrite_indexed_asset(path, name, mutate):
    """Replace one indexed payload and its checksum while keeping the file size."""
    with zipfile.ZipFile(path) as archive:
        files = {info.filename: archive.read(info) for info in archive.infolist()}
    original = files[PAYLOAD + name]
    replacement = mutate(original)
    if len(replacement) != len(original):
        raise AssertionError("same-size fixture was not same-size")
    files[PAYLOAD + name] = replacement
    old = hashlib.sha256(original).hexdigest().encode("ascii")
    new = hashlib.sha256(replacement).hexdigest().encode("ascii")
    files[INDEX] = files[INDEX].replace(old, new, 1)
    with zipfile.ZipFile(path, "w") as archive:
        for item, data in files.items():
            archive.writestr(item, data)
    return hashlib.sha256(files[INDEX]).hexdigest()


def with_extra_payload(source: bytes, name: str, data: bytes) -> bytes:
    """Return APK bytes whose index has one extra row. Used only as an installed baseline."""
    with zipfile.ZipFile(io.BytesIO(source)) as archive:
        files = {info.filename: archive.read(info) for info in archive.infolist()}
    rows = parse_index(files[INDEX])
    rows.append((hashlib.sha256(data).hexdigest(), len(data), name))
    files[PAYLOAD + name] = data
    body = "".join(f"{digest}\t{size}\t{item}\n" for digest, size, item in rows)
    files[INDEX] = (str(len(rows)) + "\n" + body).encode()
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for item, contents in files.items():
            archive.writestr(item, contents)
    return output.getvalue()


def create_provider(root):
    root.mkdir()
    (root / "builder.exe").write_bytes(b"synthetic executable; never executed")
    (root / "tool.exe").write_bytes(b"synthetic Android tool; never executed")
    names = ["builder.exe", "tool.exe"]
    data = {"schema": 1, "enabled": True, "id": "synthetic-test", "version": "1",
            "kind": "original-image", "profile_id": "ios-1.4.2", "package_id": PUBLIC_PACKAGE,
            "output_kind": "self-contained-apk", "command": ["builder.exe", "{request}", "{result}"],
            "files": {name: sha256_file(root / name) for name in names},
            "tools": {name: "tool.exe" for name in ("java", "keytool", "zipalign", "aapt2", "apksigner_jar", "adb")}}
    (root / "default.json").write_text(json.dumps(data))
    return root / "default.json"


class FixtureRunner:
    """Tool protocol simulator. No output from this class is a real APK."""
    def __init__(self):
        self.calls = []
        self.fixture = None
        self.signed_digest = None
        self.existing = False
        self.conflicting_signer = False
        self.result_mutator = lambda value: value

    def run(self, argv, *, cwd, label, env=None, timeout=None):
        args = list(map(str, argv))
        self.calls.append(args)
        if Path(args[0]).name == "builder.exe":
            request = strict_json(Path(args[1]))
            self.last_request = request
            result_splash = {key: True for key in ("skip_startup_splash", "skip_opening_video")
                             if request.get(key) is True}
            output = Path(request["output_directory"]) / "game.apk"
            synthetic_apk(output)
            result = {"schema": 1, "request_id": request["request_id"], "kind": "game-self-contained-unsigned",
                      "package_id": request["package_id"], "donor_archive_sha256": request["donor_archive_sha256"],
                      "framework_sha256": request["framework_sha256"], "metadata_sha256": request["metadata_sha256"],
                      "apk": output.name, "sha256": sha256_file(output)}
            result.update(result_splash)
            Path(args[2]).write_text(json.dumps(self.result_mutator(result)))
        elif "-genkeypair" in args:
            Path(args[args.index("-keystore") + 1]).write_bytes(b"synthetic key")
            assert "GOS_SETUP_KEY_PASSWORD" in env and env["GOS_SETUP_KEY_PASSWORD"] not in " ".join(args)
        elif "-exportcert" in args:
            Path(args[args.index("-file") + 1]).write_bytes(b"synthetic certificate")
        elif "sign" in args:
            output = Path(args[args.index("--out") + 1])
            shutil.copyfile(args[-1], output)
            self.signed_digest = sha256_file(output)
            self.fixture = output.read_bytes()
        elif "verify" in args:
            digest = "f" * 64 if self.conflicting_signer and args[-1].endswith("installed.apk") else CERT
            return "Signer #1 certificate SHA-256 digest: " + digest + "\n"
        elif "badging" in args:
            return BADGING
        elif "-P" in args and "-c" not in args:
            shutil.copyfile(args[-2], args[-1])
        elif args[-1] == "devices":
            return "List of devices attached\nSYNTHETIC\tdevice\nOTHER\tunauthorized\n"
        elif "ro.product.cpu.abilist" in args:
            return "arm64-v8a,armeabi-v7a"
        elif "ro.build.version.sdk" in args:
            return "35"
        elif "PAGESIZE" in args:
            return "4096"
        elif "packages" in args:
            return "package:" + PUBLIC_PACKAGE if self.existing else ""
        elif "path" in args:
            return "package:/data/app/~~opaque==/synthetic-random==/base.apk\n" if self.existing else ""
        elif "pull" in args:
            Path(args[-1]).write_bytes(self.fixture)
        elif "install" in args:
            self.existing = True
            return "Success\n"
        elif "sha256sum" in args:
            return self.signed_digest + "  /data/app/synthetic/base.apk"
        return ""


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.provider_file = create_provider(self.root / "provider")
        self.image = self.root / "original.ipa"
        self.framework, self.metadata = fake_framework(), fake_metadata()
        with zipfile.ZipFile(self.image, "w") as archive:
            base = "Payload/Synthetic.app/"
            archive.writestr(base + "Info.plist", plistlib.dumps({"CFBundleShortVersionString": "1.4.2", "CFBundleVersion": "101", "CFBundleIdentifier": "org.example.synthetic"}))
            archive.writestr(base + "Frameworks/UnityFramework.framework/UnityFramework", self.framework)
            archive.writestr(base + "Data/Managed/Metadata/global-metadata.dat", self.metadata)
        self.policy = replace(DonorPolicy(), framework_sha256=hashlib.sha256(self.framework).hexdigest(),
                              metadata_sha256=hashlib.sha256(self.metadata).hexdigest())
        self.controller = SetupController(self.root / "app", self.root / "private", donor_policy=self.policy)
        self.runner = FixtureRunner()
        self.controller._runner = self.runner

    def build(self, **options):
        with patch("gos_setup.controller.shutil.disk_usage", return_value=shutil._ntuple_diskusage(10**12, 0, 10**12)):
            return self.controller.build(self.image, self.root / "outputs", self.provider_file, **options)

    def test_large_apk_aligner_stages_only_verified_tools_in_a_new_provider(self):
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "tools"), *sys.path]):
            import stage_zipalign
        sdk = self.root / "sdk"
        sdk.mkdir()
        output = self.root / "next"
        original = self.provider_file.read_bytes()
        for name in stage_zipalign.FILES:
            (sdk / name).write_bytes(name.encode())
        with self.assertRaises(ValueError):
            stage_zipalign.stage(self.provider_file.parent, sdk, output)
        self.assertFalse(output.exists())
        pins = {name: sha256_file(sdk / name) for name in stage_zipalign.FILES}
        with patch.object(stage_zipalign, "FILES", pins):
            stage_zipalign.stage(self.provider_file.parent, sdk, output)
            with self.assertRaises(FileExistsError):
                stage_zipalign.stage(self.provider_file.parent, sdk, output)
        provider = load_provider(output / "default.json")
        self.assertEqual(provider.tool("zipalign").read_bytes(), b"zipalign.exe")
        self.assertEqual(provider.tool("aapt2").name, "tool.exe")
        self.assertEqual(self.provider_file.read_bytes(), original)
        provider.tool("zipalign").with_name("libwinpthread-1.dll").write_bytes(b"changed")
        with self.assertRaises(SetupError):
            provider.verify()

    def test_splash_opt_in_is_explicit_and_never_sticky(self):
        self.build(skip_startup_splash=True)
        self.assertIs(self.runner.last_request["skip_startup_splash"], True)
        self.build()
        self.assertNotIn("skip_startup_splash", self.runner.last_request)

    def test_old_provider_cannot_silently_ignore_splash_request(self):
        self.runner.result_mutator = lambda result: {k: v for k, v in result.items() if k != "skip_startup_splash"}
        with self.assertRaisesRegex(SetupError, "did not confirm"):
            self.build(skip_startup_splash=True)
        self.assertFalse(any("sign" in call for call in self.runner.calls))

    def test_opening_can_be_selected_independently_and_resets(self):
        self.build(skip_opening_video=True)
        self.assertIs(self.runner.last_request["skip_opening_video"], True)
        self.assertNotIn("skip_startup_splash", self.runner.last_request)
        self.build()
        self.assertNotIn("skip_opening_video", self.runner.last_request)

    def test_missing_opening_receipt_stops_before_signing(self):
        self.runner.result_mutator = lambda r: {k: v for k, v in r.items() if k != "skip_opening_video"}
        with self.assertRaisesRegex(SetupError, "did not confirm"):
            self.build(skip_startup_splash=True, skip_opening_video=True)
        self.assertFalse(any("sign" in call for call in self.runner.calls))

    def test_missing_provider_blocks_before_reading_game_or_creating_keys(self):
        self.assertFalse(self.controller.capabilities()["build_available"])
        with self.assertRaisesRegex(SetupError, "no complete original-image"):
            self.controller.build(self.root / "missing.ipa", self.root / "output")
        self.assertFalse(self.controller.data_root.exists())
        self.assertEqual(self.runner.calls, [])

    def test_provider_identity_and_every_tool_are_verified(self):
        provider = load_provider(self.provider_file)
        (provider.root / "tool.exe").write_bytes(b"changed")
        with self.assertRaisesRegex(SetupError, "checksum"):
            provider.verify()

    def test_private_repackager_and_disabled_provider_rejected(self):
        for update in ({"kind": "private-workspace"}, {"enabled": False}, {"package_id": "org.gosrecomp.unityhostprobe"}):
            data = strict_json(self.provider_file)
            original = dict(data)
            data.update(update)
            self.provider_file.write_text(json.dumps(data))
            with self.assertRaises(SetupError):
                load_provider(self.provider_file)
            self.provider_file.write_text(json.dumps(original))

    def test_provider_missing_unhashed_tool_and_shell_entry_rejected(self):
        for mutate in (lambda d: d["tools"].update(adb="outside.exe"), lambda d: d.update(command=["builder.cmd", "{request}", "{result}"])):
            original = self.provider_file.read_text()
            data = json.loads(original)
            mutate(data)
            self.provider_file.write_text(json.dumps(data))
            with self.assertRaises(SetupError):
                load_provider(self.provider_file)
            self.provider_file.write_text(original)

    def test_synthetic_build_binds_payload_output_and_authenticated_receipt(self):
        result = self.build()
        apk = Path(result["apk_path"])
        receipt = strict_json(Path(result["receipt_path"]))
        self.assertEqual(result["sha256"], sha256_file(apk))
        self.assertEqual(receipt["donor_archive_sha256"], sha256_file(self.image))
        self.assertFalse(receipt["device_tested"])
        self.assertFalse(receipt["gameplay_verified"])
        self.assertFalse(receipt["audit"]["elf_16k_compatible"])
        with zipfile.ZipFile(apk) as archive:
            self.assertEqual(receipt["audit"]["payload_index_sha256"], hashlib.sha256(archive.read(INDEX)).hexdigest())
        self.assertFalse(list((self.controller.data_root / "jobs").iterdir()))
        self.assertFalse(any("install" in args for args in self.runner.calls))

    def test_rebuild_keeps_key_and_previous_output(self):
        first = self.build()
        identity = self.controller.data_root / "signing" / PUBLIC_PACKAGE / "signing.p12"
        original_time = identity.stat().st_mtime_ns
        second = self.build()
        self.assertNotEqual(first["apk_path"], second["apk_path"])
        self.assertTrue(Path(first["apk_path"]).exists())
        self.assertEqual(original_time, identity.stat().st_mtime_ns)
        self.assertEqual(sum("-genkeypair" in c for c in self.runner.calls), 1)

    def test_wrong_request_and_traversal_result_never_signed(self):
        for mutate in (lambda d: {**d, "request_id": "stale"}, lambda d: {**d, "apk": "../outside.apk"}, lambda d: {**d, "kind": "diagnostic"}):
            self.runner.result_mutator = mutate
            with self.assertRaises(SetupError):
                self.build()
        self.assertFalse(any("sign" in c for c in self.runner.calls))
        self.assertFalse((self.controller.data_root / "signing").exists())

    def test_output_inside_git_is_rejected_before_writes(self):
        checkout = self.root / "checkout"
        checkout.mkdir()
        (checkout / ".git").write_text("gitdir: elsewhere")
        with self.assertRaisesRegex(SetupError, "Git checkout"):
            self.controller.build(self.image, checkout / "out", self.provider_file)
        self.assertFalse((checkout / "out").exists())

    def test_missing_signing_identity_member_never_rotates_key(self):
        self.build()
        identity = self.controller.data_root / "signing" / PUBLIC_PACKAGE
        (identity / "password").unlink()
        with self.assertRaisesRegex(SetupError, "incomplete"):
            self.build()
        self.assertEqual(sum("-genkeypair" in c for c in self.runner.calls), 1)

    def test_install_requires_matching_receipt_and_unchanged_apk(self):
        result = self.build()
        receipt_path = Path(result["receipt_path"])
        original = receipt_path.read_text()
        receipt = json.loads(original)
        receipt["version_code"] = 999
        receipt_path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(SetupError, "receipt was changed"):
            self.controller.install(receipt_path, "SYNTHETIC")
        receipt_path.write_text(original)
        Path(result["apk_path"]).write_bytes(b"changed APK")
        with self.assertRaisesRegex(SetupError, "APK changed"):
            self.controller.install(receipt_path, "SYNTHETIC")
        self.assertFalse(any("install" in c for c in self.runner.calls))

    def test_install_is_explicit_device_scoped_and_readback_verified(self):
        result = self.build()
        installed = self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertEqual(installed["status"], "installed")
        self.assertFalse(installed["gameplay_verified"])
        calls = [c for c in self.runner.calls if "install" in c]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1:5], ["-s", "SYNTHETIC", "install", "-r"])
        self.assertFalse(any("uninstall" in c or "clear" in c or "-d" in c for c in self.runner.calls))

    def test_unauthorized_or_conflicting_installed_signer_never_forces_update(self):
        result = self.build()
        with self.assertRaisesRegex(SetupError, "unavailable or not authorized"):
            self.controller.install(Path(result["receipt_path"]), "OTHER")
        self.runner.existing = True
        self.runner.conflicting_signer = True
        with self.assertRaisesRegex(SetupError, "different signing key"):
            self.controller.install(Path(result["receipt_path"]), "SYNTHETIC")
        self.assertFalse(any("install" in c or "uninstall" in c for c in self.runner.calls))

    def test_already_busy_rejects_concurrent_operations(self):
        self.controller._operation.acquire()
        try:
            with self.assertRaisesRegex(SetupError, "still running"):
                self.controller.inspect(self.image)
        finally:
            self.controller._operation.release()


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.apk = self.root / "fixture.apk"

    def audit(self):
        return audit_apk(self.apk, framework_sha256=hashlib.sha256(fake_framework()).hexdigest(),
                         metadata_sha256=hashlib.sha256(fake_metadata()).hexdigest())

    def test_synthetic_complete_and_16k_static_detection(self):
        synthetic_apk(self.apk, native_align=16384)
        report = self.audit()
        self.assertEqual(report["payload_files"], 2)
        self.assertTrue(report["elf_16k_compatible"])
        self.assertIsNone(report["resources_arsc_aligned"])

    def test_compressed_resources_table_is_rejected(self):
        synthetic_apk(self.apk, native_align=16384)
        with zipfile.ZipFile(self.apk) as archive:
            members = [(info.filename, archive.read(info), info.compress_type) for info in archive.infolist()]
        with zipfile.ZipFile(self.apk, "w") as archive:
            for name, data, compress in members:
                archive.writestr(name, data, compress_type=compress)
            archive.writestr("resources.arsc", b"table", compress_type=zipfile.ZIP_DEFLATED)
        with self.assertRaises(SetupError):
            self.audit()

    def test_corruption_and_diagnostic_outputs_rejected(self):
        for options in ({"corrupt": True}, {"omit": [INDEX]}, {"omit": [METADATA]}, {"omit": ["lib/arm64-v8a/libil2cpp.so"]}):
            synthetic_apk(self.apk, **options)
            with self.assertRaises(SetupError):
                self.audit()

    def test_payload_index_digest_distinguishes_equal_size_changes(self):
        synthetic_apk(self.apk, native_align=16384)
        original = self.audit()
        changed = rewrite_indexed_asset(self.apk, "ab/synthetic.ab", lambda data: bytes([data[0] ^ 1]) + data[1:])
        report = self.audit()
        self.assertEqual(original["payload_files"], report["payload_files"])
        self.assertEqual(original["payload_bytes"], report["payload_bytes"])
        self.assertNotEqual(original["payload_index_sha256"], report["payload_index_sha256"])
        self.assertEqual(report["payload_index_sha256"], changed)

    def test_payload_transition_reuses_adds_and_retains_removed_rows(self):
        base = [("aa" * 32, 4, "UnityFramework"), ("bb" * 32, 4, "ab/keep.ab")]
        self.assertEqual(payload_transition(base, list(reversed(base)))["kind"], "identical")
        added = base + [("cc" * 32, 4, "ab/new.ab")]
        self.assertEqual(payload_transition(base, added), {
            "kind": "additive", "compatible": True, "changed": 0, "added": 1, "removed": 0,
            "removed_rows_retained": True})
        self.assertEqual(payload_transition(added, base)["kind"], "removed-only")
        self.assertTrue(payload_transition(added, base)["removed_rows_retained"])
        same_size = [("aa" * 32, 4, "UnityFramework"), ("dd" * 32, 4, "ab/keep.ab")]
        blocked = payload_transition(base, same_size)
        self.assertEqual(blocked["kind"], "incompatible")
        self.assertFalse(blocked["compatible"])
        self.assertEqual(blocked["changed"], 1)
        renamed = [("aa" * 32, 4, "UnityFramework"), ("bb" * 32, 4, "ab/Keep.ab")]
        self.assertFalse(payload_transition(base, renamed)["compatible"])

    def test_index_rejects_duplicate_traversal_and_truncation(self):
        digest = hashlib.sha256(b"x").hexdigest()
        for content in (f"2\n{digest}\t1\t../save\n", f"2\n{digest}\t1\tUnityFramework\n{digest}\t1\tUnityFramework\n", "30001\n", "1\ninvalid\n"):
            with self.assertRaises(SetupError):
                parse_index(content.encode())

    def test_debug_and_wrong_launcher_cannot_be_release(self):
        for output in (BADGING + "application-debuggable\n", BADGING.replace("BootstrapActivity", "AnotherActivity"), BADGING.replace("sdkVersion:'26'", "sdkVersion:'19'")):
            with self.assertRaises(SetupError):
                parse_badging(output, PUBLIC_PACKAGE)

    def test_json_duplicates_and_windows_paths_rejected(self):
        path = self.root / "invalid.json"
        path.write_text('{"schema":1,"schema":2}')
        with self.assertRaises(SetupError):
            strict_json(path)
        for value in ("../file", "NUL.txt", "a/file:stream", "a\\b", "/tmp/file", "folder/ends."):
            with self.assertRaises(SetupError):
                safe_relative(value)

    def test_exclusive_lock_blocks_second_process_profile(self):
        with exclusive_setup_lock(self.root):
            with self.assertRaises(SetupError):
                with exclusive_setup_lock(self.root):
                    self.fail("second lock acquired")

    def test_argv_runner_never_invokes_shell_or_leaks_raw_error(self):
        runner = ProcessRunner(threading.Event())
        marker = self.root / "unexpected"
        value = "$(touch unexpected); & private-path"
        output = runner.run([sys.executable, "-c", "import sys;print(sys.argv[1])", value], cwd=self.root, label="Fixture")
        self.assertEqual(output.strip(), value)
        self.assertFalse(marker.exists())
        with self.assertRaises(SetupError) as caught:
            runner.run([sys.executable, "-c", "import sys; print('PRIVATE-IDENTIFIER'); sys.exit(3)"], cwd=self.root, label="Fixture")
        self.assertNotIn("PRIVATE-IDENTIFIER", str(caught.exception))

    def test_runner_timeout_stops_child(self):
        runner = ProcessRunner(threading.Event())
        with self.assertRaisesRegex(SetupError, "timed out"):
            runner.run([sys.executable, "-c", "import time; time.sleep(15)"], cwd=self.root, label="Fixture", timeout=0.05)


if __name__ == "__main__":
    unittest.main()
