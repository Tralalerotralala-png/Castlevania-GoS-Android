"""Generated generic table tests with synthetic bytes, NOT original game data."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_ios141_generic_helpers as g


def fake_registration():
    binary = bytearray(4096)
    segments = [(0, len(binary), 0)]
    code_reg, meta_reg = 256, 336
    # Three compiled-code pointers, three genericMethodTable rows and specs.
    struct.pack_into("<QQ", binary, code_reg + 0x10, 3, 500)
    struct.pack_into("<QQ", binary, meta_reg + 0x20, 3, 600)
    struct.pack_into("<QQ", binary, meta_reg + 0x40, 3, 700)
    for i, va in enumerate((0x1000, 0x2000, 0x3000)):
        struct.pack_into("<Q", binary, 500 + i * 8, va)
    for i, entry in enumerate(((0, 0, 7), (1, 1, 8), (2, 1, 8))):
        struct.pack_into("<iii", binary, 600 + i * 12, *entry)
    for i, methoddef in enumerate((11, 22, 22)):
        struct.pack_into("<iii", binary, 700 + i * 12, methoddef, 4, -1)
    return binary, segments, code_reg, meta_reg


def fake_metadata():
    strings = b"\0ContainsKey\0Dictionary\x602\0System.Collections.Generic\0"
    name_method = 1
    name_type = name_method + len(b"ContainsKey\0")
    name_ns = name_type + len(b"Dictionary\x602\0")
    metadata = bytearray(256)
    struct.pack_into("<II", metadata, 0, 0xFAB11BAF, 27)
    s = len(metadata)
    struct.pack_into("<II", metadata, 24, s, len(strings))
    metadata.extend(strings)
    methods = bytearray(32)
    struct.pack_into("<IiiiiIHHHH", methods, 0, name_method, 0, 0, 0, -1,
                     0x06002FAB, 0, 0, 8, 1)
    m = len(metadata)
    struct.pack_into("<II", metadata, 48, m, len(methods))
    metadata.extend(methods)
    types = bytearray(88)
    struct.pack_into("<II", types, 0, name_type, name_ns)
    t = len(metadata)
    struct.pack_into("<II", metadata, 160, t, len(types))
    metadata.extend(types)
    return metadata


class GenericHelpersTests(unittest.TestCase):
    def test_read_generated_registration_offsets(self):
        binary, segments, code_reg, meta_reg = fake_registration()
        p, gmap, specs = g.read_registration_tables(binary, segments, code_reg, meta_reg)
        self.assertEqual(p, (3, 500))
        self.assertEqual(gmap, (3, 600))
        self.assertEqual(specs, (3, 700))

    def test_methoddef_users_shared_compiled_pointer(self):
        binary, segments, code_reg, meta_reg = fake_registration()
        p, gmap, specs = g.read_registration_tables(binary, segments, code_reg, meta_reg)
        index, defs = g.find_method_def_users(binary, p, gmap, specs, 0x2000)
        self.assertEqual(index, 1)
        self.assertEqual(defs, [22, 22])

    def test_unique_compiled_pointer_required(self):
        binary, segments, code_reg, meta_reg = fake_registration()
        struct.pack_into("<Q", binary, 500, 0x2000)
        p, gmap, specs = g.read_registration_tables(binary, segments, code_reg, meta_reg)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            g.find_method_def_users(binary, p, gmap, specs, 0x2000)

    def test_absent_compiled_pointer_rejected(self):
        binary, segments, code_reg, meta_reg = fake_registration()
        p, gmap, specs = g.read_registration_tables(binary, segments, code_reg, meta_reg)
        with self.assertRaisesRegex(ValueError, "absent"):
            g.find_method_def_users(binary, p, gmap, specs, 0x4000)

    def test_bad_methodspec_index_rejected(self):
        binary, segments, code_reg, meta_reg = fake_registration()
        struct.pack_into("<i", binary, 600 + 12, 999)
        p, gmap, specs = g.read_registration_tables(binary, segments, code_reg, meta_reg)
        with self.assertRaisesRegex(ValueError, "MethodSpec"):
            g.find_method_def_users(binary, p, gmap, specs, 0x2000)

    def test_negative_methoddef_index_rejected(self):
        binary, segments, code_reg, meta_reg = fake_registration()
        struct.pack_into("<i", binary, 700 + 12, -1)
        p, gmap, specs = g.read_registration_tables(binary, segments, code_reg, meta_reg)
        with self.assertRaisesRegex(ValueError, "negative"):
            g.find_method_def_users(binary, p, gmap, specs, 0x2000)

    def test_unbounded_pointer_count_rejected(self):
        binary, segments, code_reg, meta_reg = fake_registration()
        struct.pack_into("<Q", binary, code_reg + 0x10, 300000)
        with self.assertRaisesRegex(ValueError, "unbounded"):
            g.read_registration_tables(binary, segments, code_reg, meta_reg)

    def test_invalid_pointer_table_address_rejected(self):
        binary, segments, code_reg, meta_reg = fake_registration()
        struct.pack_into("<Q", binary, code_reg + 0x18, len(binary) + 1)
        with self.assertRaises(ValueError):
            g.read_registration_tables(binary, segments, code_reg, meta_reg)

    def test_source_metadata_method_identity(self):
        m = fake_metadata()
        g.verify_methoddef(m, 0, "ContainsKey", "Dictionary\x602",
                           "System.Collections.Generic", 0x06002FAB)
        with self.assertRaisesRegex(ValueError, "identity"):
            g.verify_methoddef(m, 0, "Add", "Dictionary\x602",
                               "System.Collections.Generic", 0x06002FAB)

    def test_bad_source_method_token_fails_closed(self):
        m = fake_metadata()
        method_off = struct.unpack_from("<I", m, 48)[0]
        struct.pack_into("<I", m, method_off + 20, 0x06002FA6)
        with self.assertRaisesRegex(ValueError, "identity"):
            g.verify_methoddef(m, 0, "ContainsKey", "Dictionary\x602",
                               "System.Collections.Generic", 0x06002FAB)

    def test_non_bl_branch_rejected(self):
        with self.assertRaisesRegex(ValueError, "expected AArch64 BL"):
            g.decode_direct(0x1000, 0x14000010, "BL")

    def test_negative_bl_branch_decodes(self):
        pc, target = 0x1291588, 0x129134C
        displacement = (target - pc) // 4
        word = 0x94000000 | (displacement & 0x03FFFFFF)
        self.assertEqual(g.decode_direct(pc, word, "BL"), target)

    def test_negative_b_tail_decodes(self):
        pc, target = 0x12F2078, 0x31E9AEC
        displacement = (target - pc) // 4
        word = 0x14000000 | (displacement & 0x03FFFFFF)
        self.assertEqual(g.decode_direct(pc, word, "B"), target)

    def test_bad_b_kind_rejected(self):
        with self.assertRaisesRegex(ValueError, "expected original AArch64 B"):
            g.decode_direct(0x1000, 0x94000010, "B")


if __name__ == "__main__":
    unittest.main()
