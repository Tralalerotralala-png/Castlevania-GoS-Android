"""Resource-table alignment is measured from the ZIP local header."""
from __future__ import annotations

from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

from gos_setup.apk import stored_entry_data_offset
from gos_setup.common import SetupError


def _write_apk(path: Path, *, aligned: bool) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("pad.bin", b"x")
        archive.writestr("AndroidManifest.xml", b"manifest")
        info = zipfile.ZipInfo("resources.arsc")
        info.compress_type = zipfile.ZIP_STORED
        if aligned:
            pos = archive.fp.tell()
            name_len = len(b"resources.arsc")
            rem = (pos + 30 + name_len) % 4
            if rem:
                need = (4 - rem) % 4
                info.extra = struct.pack("<HH", 0xD935, need) + (b"\x00" * need)
        archive.writestr(info, b"resource-table")


class ResourceTableAlignmentTests(unittest.TestCase):
    def test_local_header_reports_aligned_and_unaligned_tables(self):
        with tempfile.TemporaryDirectory() as td:
            aligned = Path(td) / "aligned.apk"
            unaligned = Path(td) / "unaligned.apk"
            _write_apk(aligned, aligned=True)
            _write_apk(unaligned, aligned=False)
            with zipfile.ZipFile(aligned) as archive:
                info = archive.getinfo("resources.arsc")
                self.assertEqual(stored_entry_data_offset(aligned, info) % 4, 0)
            with zipfile.ZipFile(unaligned) as archive:
                info = archive.getinfo("resources.arsc")
                self.assertNotEqual(stored_entry_data_offset(unaligned, info) % 4, 0)

    def test_damaged_local_header_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "broken.apk"
            _write_apk(path, aligned=True)
            with zipfile.ZipFile(path) as archive:
                info = archive.getinfo("resources.arsc")
            raw = bytearray(path.read_bytes())
            raw[info.header_offset:info.header_offset + 4] = b"XXXX"
            path.write_bytes(raw)
            with self.assertRaises(SetupError):
                stored_entry_data_offset(path, info)


if __name__ == "__main__":
    unittest.main()
