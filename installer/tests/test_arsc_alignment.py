"""Resource-table alignment gates (Recompa error -124, issue #18).

Package installers that enforce the targetSdk >= 30 rule require a stored
resources.arsc whose entry data starts on a 4-byte boundary. Both builders now
pad their own local headers; these tests pin the audit report and the
controller gate that rejects a signed package which is still misaligned after
alignment, plus the compressed-table rejection added with v1.1.4.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

from gos_setup.apk import audit_apk
from gos_setup.common import SetupError
import test_setup as fixtures


ARSC = b"\x00\x00\x01\x00" + b"synthetic resource table" * 3


def _entry_cost(name: str, data: bytes) -> int:
    """Local header (30 + name) plus stored payload; fixture entries carry no extra."""
    return 30 + len(name.encode("utf-8")) + len(data)


def append_arsc(path, *, residue: int | None = None, compress=zipfile.ZIP_STORED):
    """Rebuild the package with a padding entry and resources.arsc whose data
    starts at an offset congruent to `residue` modulo 4 (None leaves it free)."""
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        files = [(info.filename, archive.read(info), info.compress_type) for info in archive.infolist()]
    pad_name = "zzz-alignment-pad.bin"
    base = sum(_entry_cost(name, data) for name, data, _ in files) + _entry_cost(pad_name, b"")
    pad_size = 0 if residue is None else (residue - base - _entry_cost("resources.arsc", b"")) % 4
    with zipfile.ZipFile(path, "w") as archive:
        for name, data, comp in files:
            info = zipfile.ZipInfo(name)
            info.compress_type = comp
            archive.writestr(info, data)
        pad_info = zipfile.ZipInfo(pad_name)
        pad_info.compress_type = zipfile.ZIP_STORED
        archive.writestr(pad_info, b"P" * pad_size)
        arsc_info = zipfile.ZipInfo("resources.arsc")
        arsc_info.compress_type = compress
        archive.writestr(arsc_info, ARSC)


def data_offset(path, name: str) -> int:
    with zipfile.ZipFile(Path(path)) as archive:
        info = archive.getinfo(name)
        return info.header_offset + 30 + len(info.filename.encode("utf-8")) + len(info.extra)


def audit(path):
    return audit_apk(
        Path(path),
        framework_sha256=hashlib.sha256(fixtures.fake_framework()).hexdigest(),
        metadata_sha256=hashlib.sha256(fixtures.fake_metadata()).hexdigest(),
    )


class ArscAuditTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "package.apk"

    def test_aligned_stored_table_is_reported(self):
        fixtures.synthetic_apk(self.path)
        append_arsc(self.path, residue=0)
        self.assertEqual(data_offset(self.path, "resources.arsc") % 4, 0)
        self.assertIs(audit(self.path)["resources_arsc_aligned"], True)

    def test_misaligned_table_is_reported_without_rejecting_before_alignment(self):
        fixtures.synthetic_apk(self.path)
        append_arsc(self.path, residue=2)
        self.assertNotEqual(data_offset(self.path, "resources.arsc") % 4, 0)
        # The unsigned audit must still pass: zipalign is allowed to repair it.
        self.assertIs(audit(self.path)["resources_arsc_aligned"], False)

    def test_missing_table_reports_none(self):
        fixtures.synthetic_apk(self.path)
        self.assertIsNone(audit(self.path)["resources_arsc_aligned"])

    def test_compressed_table_is_rejected(self):
        fixtures.synthetic_apk(self.path)
        append_arsc(self.path, residue=0, compress=zipfile.ZIP_DEFLATED)
        with self.assertRaisesRegex(SetupError, "stored, not compressed"):
            audit(self.path)


class ArscControllerGateTests(unittest.TestCase):
    """The simulated zipalign copies bytes, so a misaligned unsigned table stays
    misaligned through signing and must fail the post-sign gate."""

    def setUp(self):
        self.fixture = fixtures.SetupTests("test_synthetic_build_binds_payload_output_and_authenticated_receipt")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def _build_with_arsc(self, residue):
        original = fixtures.synthetic_apk

        def unaligned(path, **kwargs):
            original(path, **kwargs)
            append_arsc(path, residue=residue)

        with patch("test_setup.synthetic_apk", unaligned):
            return self.fixture.build()

    def test_signed_package_with_repaired_alignment_is_accepted(self):
        result = self._build_with_arsc(residue=0)
        import json
        receipt = json.loads(Path(result["receipt_path"]).read_text())
        self.assertIs(receipt["audit"]["resources_arsc_aligned"], True)

    def test_signed_package_still_misaligned_is_rejected(self):
        with self.assertRaisesRegex(SetupError, "not 4-byte aligned"):
            self._build_with_arsc(residue=2)


if __name__ == "__main__":
    unittest.main()