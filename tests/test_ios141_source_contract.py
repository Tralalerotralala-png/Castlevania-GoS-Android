"""Synthetic Mach-O tests only. No original game bytes, licenses or assets."""
import hashlib
import importlib.util
from pathlib import Path
import struct
import unittest

source = Path(__file__).resolve().parents[1] / "tools/verify_ios141_source_contract.py"
spec = importlib.util.spec_from_file_location("original_source_verify", source)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def fake_macho() -> bytearray:
    data = bytearray(1024)
    struct.pack_into("<IiiIIIII", data, 0, 0xFEEDFACF, 0x0100000C, 0, 6, 1, 72, 0, 0)
    struct.pack_into("<II16sQQQQiiII", data, 32, 0x19, 72, b"__TEXT", 0x1000, 512, 256, 512, 7, 5, 0, 0)
    return data


class SourceContractTests(unittest.TestCase):
    def test_arm64_mapping(self):
        b = fake_macho()
        segments = m.macho_segments(b)
        self.assertEqual(m.map_vm(segments, 0x1000, 0x1004), 256)
        self.assertEqual(m.map_vm(segments, 0x11FC, 0x1200), 764)
        with self.assertRaisesRegex(ValueError, "not uniquely"):
            m.map_vm(segments, 0x11FC, 0x1204)

    def test_macho_validation_rejects_bad_cpu(self):
        b = fake_macho()
        struct.pack_into("<i", b, 4, 7)
        with self.assertRaisesRegex(ValueError, "ARM64"):
            m.macho_segments(b)

    def test_metadata_and_source_sha_mismatch_fail_closed(self):
        b = fake_macho()
        metadata = struct.pack("<II", 0xFAB11BAF, 27)
        with self.assertRaisesRegex(ValueError, "UnityFramework SHA"):
            m.inspect(bytes(b), metadata)
        with self.assertRaisesRegex(ValueError, "metadata SHA"):
            m.inspect(bytes(b), metadata, framework_sha=hashlib.sha256(b).hexdigest())

    def test_truncated_segment_and_overlapping_range_rejected(self):
        b = fake_macho()
        struct.pack_into("<Q", b, 32 + 48, 2048)
        with self.assertRaises(ValueError):
            m.macho_segments(b)
        with self.assertRaises(ValueError):
            m.map_vm([(0, 10, 0), (0, 10, 10)], 2, 5)

    def test_branch_witness_constant(self):
        self.assertEqual(m.BR_X3_WORD, 0xD61F0060)
        self.assertEqual(m.BR_X3_VA, 0x11D5A70)


if __name__ == "__main__":
    unittest.main()
