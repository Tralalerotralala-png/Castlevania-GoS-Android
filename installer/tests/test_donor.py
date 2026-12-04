"""Synthetic archives only: no game binaries, metadata or assets are fixtures."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import os
from pathlib import Path
import plistlib
import shutil
import stat
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch
import warnings
import zipfile

from gos_setup.donor import DonorError, DonorPolicy, extract_donor, inspect_donor
import gos_setup.donor as donor


APP = "Payload/Synthetic.app"
FRAMEWORK = APP + "/Frameworks/UnityFramework.framework/UnityFramework"
METADATA = APP + "/Data/Managed/Metadata/global-metadata.dat"
ASSET = APP + "/Data/Synthetic.asset"


def fake_framework(*, cryptid: int | None = 0, cpu: int = 0x0100000C) -> bytes:
    command_size = 72 + (24 if cryptid is not None else 0)
    total = 32 + command_size + 32
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, cpu, 0, 6, 1 + (cryptid is not None), command_size, 0, 0)
    segment = struct.pack("<II16sQQQQiiII", 0x19, 72, b"__TEXT", 0x100000000, total, 0, total, 5, 5, 0, 0)
    encryption = struct.pack("<6I", 0x2C, 24, 32 + command_size, 32, cryptid, 0) if cryptid is not None else b""
    return header + segment + encryption + bytes(range(32))


def fake_metadata(version: int = 27) -> bytes:
    return struct.pack("<II", 0xFAB11BAF, version) + b"synthetic metadata fixture"


class StatOverride:
    def __init__(self, original, **overrides):
        self.original = original
        self.__dict__.update(overrides)

    def __getattr__(self, name):
        return getattr(self.original, name)


class DonorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.archive = self.root / "game.ipa"
        self.framework = fake_framework()
        self.metadata = fake_metadata()
        self.policy = replace(
            DonorPolicy(), profile_id="synthetic-test-only",
            framework_sha256=hashlib.sha256(self.framework).hexdigest(),
            metadata_sha256=hashlib.sha256(self.metadata).hexdigest(),
        )

    def tearDown(self):
        self.temp.cleanup()

    def create(self, *, extra=None, remove=(), substitutions=None, properties=None, plist_format=plistlib.FMT_BINARY, compression=zipfile.ZIP_DEFLATED):
        props = {"CFBundleShortVersionString": "1.4.2", "CFBundleVersion": "101", "CFBundleIdentifier": "org.example.synthetic"}
        if properties:
            props.update(properties)
        files = {
            APP + "/Info.plist": plistlib.dumps(props, fmt=plist_format),
            FRAMEWORK: self.framework,
            METADATA: self.metadata,
            ASSET: b"Synthetic, independently authored asset.",
            "iTunesMetadata.plist": b"excluded-from-extraction",
        }
        files.update(substitutions or {})
        for name in remove:
            files.pop(name, None)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(self.archive, "w", compression=compression) as archive:
                for name, value in files.items():
                    archive.writestr(name, value)
                for name, value in extra or []:
                    if isinstance(name, str):
                        # ZipInfo normalizes Windows separators at construction.
                        # Preserve the requested raw bytes for hostile fixtures.
                        info = zipfile.ZipInfo(name)
                        info.filename = info.orig_filename = name
                        info.compress_type = compression
                        name = info
                    archive.writestr(name, value)
        return self.archive

    def inspect(self, **kwargs):
        return inspect_donor(self.archive, policy=kwargs.get("policy", self.policy))

    def reject(self, **kwargs):
        with self.assertRaises(DonorError):
            self.inspect(**kwargs)

    def test_valid_binary_plist_inspection_and_extraction(self):
        self.create()
        report = self.inspect()
        self.assertEqual(report.file_count, 4)
        self.assertEqual(report.version, "1.4.2")
        self.assertEqual(report.framework_sha256, self.policy.framework_sha256)
        self.assertNotIn(str(self.root), str(report.to_dict()))
        self.assertFalse(report.to_dict()["game_build_verified"])
        destination = self.root / "prepared"
        result = extract_donor(report, destination)
        self.assertEqual(result, destination / APP)
        self.assertEqual((destination / FRAMEWORK).read_bytes(), self.framework)
        self.assertEqual((destination / METADATA).read_bytes(), self.metadata)
        self.assertEqual((destination / ASSET).read_bytes(), b"Synthetic, independently authored asset.")
        self.assertFalse((destination / "iTunesMetadata.plist").exists())
        self.assertFalse((destination / ".gos-source.ipa").exists())
        self.assertEqual(hashlib.sha256(self.archive.read_bytes()).hexdigest(), report.archive_sha256)

    def test_ios142_framework_alias_is_accepted_and_reported(self):
        offline = bytearray(fake_framework())
        offline[-1] ^= 1
        offline = bytes(offline)
        alias = hashlib.sha256(offline).hexdigest()
        self.create(substitutions={FRAMEWORK: offline})
        policy = replace(self.policy, framework_sha256=hashlib.sha256(b"unused-primary").hexdigest(),
                         framework_sha256_aliases=(alias,))
        report = self.inspect(policy=policy)
        self.assertEqual(report.framework_sha256, alias)
        self.assertEqual(report.to_dict()["framework_sha256"], alias)

    def test_xml_plist_and_no_encryption_command_are_supported(self):
        binary = fake_framework(cryptid=None)
        self.create(substitutions={FRAMEWORK: binary}, plist_format=plistlib.FMT_XML)
        report = self.inspect(policy=replace(self.policy, framework_sha256=hashlib.sha256(binary).hexdigest()))
        self.assertEqual(report.build, "101")

    def test_path_stat_timestamp_precision_does_not_false_positive(self):
        self.create()
        original_stat = Path.stat

        def skewed_path_stat(path, *args, **kwargs):
            result = original_stat(path, *args, **kwargs)
            if path.name == self.archive.name:
                return StatOverride(result, st_mtime_ns=result.st_mtime_ns + 100, st_ctime_ns=result.st_ctime_ns + 100)
            return result

        with patch.object(Path, "stat", skewed_path_stat):
            report = self.inspect()
        self.assertEqual(report.archive_sha256, hashlib.sha256(self.archive.read_bytes()).hexdigest())

    def test_same_descriptor_timestamp_change_is_still_rejected(self):
        self.create()
        original_fstat = os.fstat
        original_metadata = donor._metadata
        checked = False

        def finish_metadata(*args, **kwargs):
            nonlocal checked
            original_metadata(*args, **kwargs)
            checked = True

        def changed_fstat(fd):
            result = original_fstat(fd)
            return StatOverride(result, st_mtime_ns=result.st_mtime_ns + 100) if checked else result

        with patch("gos_setup.donor.os.fstat", changed_fstat), patch("gos_setup.donor._metadata", finish_metadata):
            with self.assertRaisesRegex(DonorError, "changed during inspection"):
                self.inspect()

    def test_reopened_path_file_identity_change_is_rejected(self):
        self.create()
        original_fstat = os.fstat
        first_fd = None

        def replaced_fstat(fd):
            nonlocal first_fd
            if first_fd is None:
                first_fd = fd
            result = original_fstat(fd)
            return StatOverride(result, st_ino=result.st_ino + 1) if fd != first_fd else result

        with patch("gos_setup.donor.os.fstat", replaced_fstat):
            with self.assertRaisesRegex(DonorError, "changed during inspection"):
                self.inspect()

    def test_framework_embedded_metadata_layout(self):
        alternate = APP + "/Frameworks/UnityFramework.framework/Data/Managed/Metadata/global-metadata.dat"
        self.create(remove=[METADATA], extra=[(alternate, self.metadata)])
        self.assertEqual(self.inspect().metadata_member, alternate)

    def test_ambiguous_metadata_layout_rejected(self):
        alternate = APP + "/Frameworks/UnityFramework.framework/Data/Managed/Metadata/global-metadata.dat"
        self.create(extra=[(alternate, self.metadata)])
        self.reject()

    def test_wrong_version_and_build_rejected(self):
        for properties in ({"CFBundleShortVersionString": "1.4.0"}, {"CFBundleVersion": "102"}, {"CFBundleVersion": 101}):
            with self.subTest(properties=properties):
                self.create(properties=properties)
                self.reject()

    def test_wrong_binary_and_metadata_hash_rejected(self):
        for field in ("framework_sha256", "metadata_sha256"):
            with self.subTest(field=field):
                self.create()
                self.reject(policy=replace(self.policy, **{field: "0" * 64}))

    def test_encrypted_framework_is_not_decrypted(self):
        binary = fake_framework(cryptid=1)
        self.create(substitutions={FRAMEWORK: binary})
        policy = replace(self.policy, framework_sha256=hashlib.sha256(binary).hexdigest())
        with self.assertRaisesRegex(DonorError, "does not decrypt"):
            self.inspect(policy=policy)

    def test_non_arm64_and_malformed_macho_rejected(self):
        truncated_commands = bytearray(self.framework)
        struct.pack_into("<I", truncated_commands, 20, 0xFFFFFFFF)
        bad_count = bytearray(self.framework)
        struct.pack_into("<I", bad_count, 16, 65537)
        short_segment = bytearray(self.framework)
        struct.pack_into("<I", short_segment, 36, 8)
        for binary in (fake_framework(cpu=7), b"short", bytes(truncated_commands), bytes(bad_count), bytes(short_segment)):
            with self.subTest(binary=binary[:8]):
                self.create(substitutions={FRAMEWORK: binary})
                self.reject(policy=replace(self.policy, framework_sha256=hashlib.sha256(binary).hexdigest()))

    def test_metadata_header_checked_even_with_matching_hash(self):
        binary = fake_metadata(29)
        self.create(substitutions={METADATA: binary})
        self.reject(policy=replace(self.policy, metadata_sha256=hashlib.sha256(binary).hexdigest()))

    def test_missing_required_entries_rejected(self):
        for name in (APP + "/Info.plist", FRAMEWORK, METADATA):
            with self.subTest(name=name):
                self.create(remove=[name])
                self.reject()

    def test_two_top_level_apps_rejected(self):
        self.create(extra=[("Payload/Second.app/Info.plist", b"x")])
        self.reject()

    def test_duplicate_and_case_colliding_names_rejected(self):
        for name in (ASSET, ASSET.upper(), APP + "/Data", APP + "/Info.plist/child"):
            with self.subTest(name=name):
                self.create(extra=[(name, b"x")])
                self.reject()

    def test_implicit_directory_case_and_unicode_aliases_rejected(self):
        for entries in (
            [(APP + "/data/another", b"x")],
            [(APP + "/Data/caf\u00e9/a", b"a"), (APP + "/Data/cafe\u0301/b", b"b")],
        ):
            with self.subTest(entries=entries):
                self.create(extra=entries)
                self.reject()

    def test_explicit_empty_deflated_directories_are_supported(self):
        self.create(extra=[("Payload/", b""), (APP + "/", b""), (APP + "/Data/", b"")])
        report = self.inspect()
        result = extract_donor(report, self.root / "new")
        self.assertTrue((result / "Data/Synthetic.asset").is_file())

    def test_unsafe_portable_names_rejected_even_outside_application(self):
        for name in (
            "../escape", "/absolute", "C:/drive", "x\\escape", "a/../escape", "a/./b", "a//b",
            "a/NUL.txt", "a/COM1", "a/COM\u00b9.txt", "a/LPT\u00b2", "a/file:stream", "a/ends.", "a/ends ", "a/line\nname", "a/dir//",
        ):
            with self.subTest(name=name):
                self.create(extra=[(name, b"")])
                with zipfile.ZipFile(self.archive) as archive:
                    self.assertEqual(archive.infolist()[-1].orig_filename, name)
                self.reject()

    def test_symbolic_and_special_archive_entries_rejected(self):
        for file_type in (stat.S_IFLNK, stat.S_IFIFO):
            info = zipfile.ZipInfo(APP + "/Data/Link")
            info.create_system = 3
            info.external_attr = (file_type | 0o777) << 16
            self.create(extra=[(info, b"outside")])
            self.reject()

    def test_archive_and_expanded_size_limits(self):
        self.create()
        for policy in (
            replace(self.policy, max_archive_bytes=30),
            replace(self.policy, max_total_bytes=32),
            replace(self.policy, max_member_bytes=16),
            replace(self.policy, max_members=2),
            replace(self.policy, max_central_directory_bytes=32),
            replace(self.policy, max_plist_bytes=16),
            replace(self.policy, max_metadata_bytes=8),
        ):
            with self.subTest(policy=policy):
                self.reject(policy=policy)

    def test_compression_bomb_rejected(self):
        self.create(extra=[(APP + "/Data/large", b"\x00" * (1024 * 1024))])
        self.reject(policy=replace(self.policy, max_ratio=100))

    def test_unsupported_zip_compression_rejected(self):
        self.create(compression=zipfile.ZIP_BZIP2)
        self.reject()

    def test_malformed_and_non_ipa_archives_rejected(self):
        self.archive.write_bytes(b"not a zip")
        self.reject()
        self.create()
        renamed = self.archive.with_suffix(".dmg")
        self.archive.rename(renamed)
        with self.assertRaisesRegex(DonorError, "different donor"):
            inspect_donor(renamed, policy=self.policy)

    def test_plist_invalid_structure_and_bundle_identity(self):
        for value in (b"garbage", plistlib.dumps(["wrong structure"]), b"<?xml version='1.0'?><plist><bad>"):
            with self.subTest(value=value):
                self.create(substitutions={APP + "/Info.plist": value})
                self.reject()
        self.create()
        self.reject(policy=replace(self.policy, bundle_id="org.example.other"))

    def test_source_changed_after_inspection_is_rejected_before_writes(self):
        self.create()
        report = self.inspect()
        self.create(extra=[(APP + "/Data/changed", b"new")])
        destination = self.root / "new"
        with self.assertRaisesRegex(DonorError, "changed"):
            extract_donor(report, destination)
        self.assertFalse(destination.exists())

    def test_report_tampering_is_rejected(self):
        self.create()
        report = replace(self.inspect(), app_root="../outside")
        destination = self.root / "new"
        with self.assertRaises(DonorError):
            extract_donor(report, destination)
        self.assertFalse(destination.exists())

    def test_snapshot_hash_rechecks_source_after_inspection(self):
        self.create()
        report = self.inspect()
        # Model a source change after the last inspection, before its copy.
        self.create(substitutions={ASSET: b"unexpected replacement"})
        destination = self.root / "new"
        with patch("gos_setup.donor.inspect_donor", return_value=report):
            with self.assertRaisesRegex(DonorError, "changed while preparing"):
                extract_donor(report, destination)
        self.assertFalse(destination.exists())

    def test_existing_destination_is_never_overwritten(self):
        self.create()
        report = self.inspect()
        destination = self.root / "existing"
        destination.mkdir()
        sentinel = destination / "keep"
        sentinel.write_bytes(b"keep exactly")
        with self.assertRaisesRegex(DonorError, "never overwritten"):
            extract_donor(report, destination)
        self.assertEqual(sentinel.read_bytes(), b"keep exactly")

    def test_git_checkout_and_worktree_destinations_rejected(self):
        self.create()
        report = self.inspect()
        for kind in ("directory", "file"):
            with self.subTest(kind=kind):
                checkout = self.root / kind
                checkout.mkdir()
                marker = checkout / ".git"
                if kind == "directory":
                    marker.mkdir()
                else:
                    marker.write_text("gitdir: /not-used")
                with self.assertRaisesRegex(DonorError, "outside Git"):
                    extract_donor(report, checkout / "new")
                self.assertFalse((checkout / "new").exists())

    def test_symbolic_source_and_destination_paths_rejected(self):
        self.create()
        report = self.inspect()
        source_link = self.root / "source-link.ipa"
        folder_link = self.root / "folder-link"
        try:
            source_link.symlink_to(self.archive)
            folder_link.symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links are unavailable to this test user")
        with self.assertRaises(DonorError):
            inspect_donor(source_link, policy=self.policy)
        with self.assertRaises(DonorError):
            extract_donor(report, folder_link / "new")

    def test_disk_space_checked_before_extraction(self):
        self.create()
        report = self.inspect()
        usage = shutil.disk_usage(self.root)._replace(free=0)
        with patch("gos_setup.donor.shutil.disk_usage", return_value=usage):
            with self.assertRaisesRegex(DonorError, "free space"):
                extract_donor(report, self.root / "new")
        self.assertFalse((self.root / "new").exists())

    def test_cancelled_inspection_and_extraction_stop_before_writes(self):
        self.create()
        report = self.inspect()
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaisesRegex(DonorError, "cancelled"):
            inspect_donor(self.archive, policy=self.policy, cancelled=cancelled)
        destination = self.root / "new"
        with self.assertRaisesRegex(DonorError, "cancelled"):
            extract_donor(report, destination, cancelled=cancelled)
        self.assertFalse(destination.exists())

    def test_mid_extraction_cancellation_removes_incomplete_output(self):
        self.create()
        report = self.inspect()
        destination = self.root / "new"
        class CancelWhenFirstFileExists:
            def is_set(inner):
                return (destination / APP / "Info.plist").exists()
        with self.assertRaisesRegex(DonorError, "cancelled"):
            extract_donor(report, destination, cancelled=CancelWhenFirstFileExists())
        self.assertFalse(destination.exists())
        self.assertTrue(self.archive.exists())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO test")
    def test_nonregular_source_is_refused_without_open_blocking(self):
        os.mkfifo(self.archive)
        with self.assertRaisesRegex(DonorError, "ordinary local file"):
            self.inspect()

    def test_bare_git_destination_rejected(self):
        self.create()
        report = self.inspect()
        bare = self.root / "bare.git"
        bare.mkdir()
        (bare / "HEAD").write_text("ref: refs/heads/main\n")
        (bare / "objects").mkdir()
        (bare / "refs").mkdir()
        with self.assertRaisesRegex(DonorError, "outside Git"):
            extract_donor(report, bare / "private")

    def test_policy_normalizes_hash_case(self):
        policy = replace(self.policy, framework_sha256=self.policy.framework_sha256.upper())
        self.assertEqual(policy.framework_sha256, self.policy.framework_sha256)

    def test_bad_asset_crc_cleans_only_new_destination(self):
        self.create(compression=zipfile.ZIP_STORED)
        data = bytearray(self.archive.read_bytes())
        marker = b"Synthetic, independently authored asset."
        offset = data.index(marker)
        data[offset] ^= 1
        self.archive.write_bytes(data)
        report = self.inspect()  # Asset integrity is checked as each file is extracted.
        sentinel = self.root / "unrelated"
        sentinel.write_bytes(b"keep")
        destination = self.root / "new"
        with self.assertRaises(DonorError):
            extract_donor(report, destination)
        self.assertFalse(destination.exists())
        self.assertEqual(sentinel.read_bytes(), b"keep")
        self.assertTrue(self.archive.exists())

    def test_default_policy_has_public_pins_and_synthetic_image_is_rejected(self):
        policy = DonorPolicy()
        self.assertEqual(policy.profile_id, "ios-1.4.2")
        self.assertEqual(policy.framework_sha256, "f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb")
        self.assertEqual(policy.metadata_sha256, "d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250")
        self.create()
        with self.assertRaises(DonorError):
            inspect_donor(self.archive)


if __name__ == "__main__":
    unittest.main()
