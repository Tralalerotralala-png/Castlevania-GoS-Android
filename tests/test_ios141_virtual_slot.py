"""Synthetic IL2CPP v27 fixture tests. Never ships original game metadata."""
from pathlib import Path
import hashlib
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_ios141_virtual_slot as slot


def fixture() -> tuple[bytearray, dict[str, int]]:
    # Minimal *synthetic* v27 metadata: 4 types, 4 methods, 1 field, 30 vtable entries.
    strings = bytearray(b"\x00")
    indexes: dict[str, int] = {}
    for string in ("UnityStandardAssets.CrossPlatformInput",
                   "UnityStandardAssets.CrossPlatformInput.PlatformSpecific",
                   "CrossPlatformInputManager", "VirtualInput", "MobileInput", "StandaloneInput",
                   "SetButtonDown", "activeInput"):
        indexes[string] = len(strings)
        strings.extend(string.encode("utf-8") + b"\x00")

    types = bytearray(4 * 88)
    method_rows = bytearray(4 * 32)
    field_rows = bytearray(12)
    vtable_rows = bytearray(30 * 4)
    for i, (name, namespace, token, virtual_slot) in enumerate(slot.EXPECTED):
        vals = [0] * 26
        vals[0], vals[1] = indexes[name], indexes[namespace]
        vals[2] = 100 if name == "VirtualInput" else 101 + i
        vals[4] = 100 if name in ("MobileInput", "StandaloneInput") else 0xffffffff
        vals[8] = 0 if i == 0 else 0xffffffff  # first manager field is static activeInput
        vals[9] = i     # one method for each synthetic type
        vals[14] = 10 * max(0, i-1)
        vals[16] = 1    # method_count
        vals[18] = 1 if i == 0 else 0
        vals[21] = 0 if i == 0 else 10  # vtable_count
        vals[25] = 0x02000001 + i
        struct.pack_into("<16I8H2I", types, i*88, *vals)
        struct.pack_into("<IiiiiIHHHH", method_rows, i*32,
                         indexes["SetButtonDown"], i, 1, 0, -1, token, 0x86, 0, virtual_slot, 1)
        if i >= 2:
            struct.pack_into("<I", vtable_rows, (i-1)*10*4 + 9*4, 0x60000001 | (i << 1))
    struct.pack_into("<IiI", field_rows, 0, indexes["activeInput"], 1, 0x04000001)

    metadata = bytearray(256)
    struct.pack_into("<II", metadata, 0, 0xFAB11BAF, 27)
    locations = {}
    for h, label, content in ((24,"strings",strings),(48,"methods",method_rows),
                              (96,"fields",field_rows),(144,"vtable",vtable_rows),(160,"types",types)):
        locations[label] = len(metadata)
        struct.pack_into("<II", metadata, h, len(metadata), len(content))
        metadata.extend(content)
    return metadata, locations


class SlotProvenanceTests(unittest.TestCase):
    def test_exact_virtual_slot_9_and_two_overrides(self):
        data, _ = fixture()
        proof = slot.virtual_slot(data, source_locked=False)
        self.assertEqual(proof["slot_index"], 9)
        self.assertEqual([x["method"] for x in proof["concrete_overrides"]],
                         ["MobileInput.SetButtonDown", "StandaloneInput.SetButtonDown"])
        self.assertFalse(proof["runtime_concrete_type_identified"])
        self.assertFalse(proof["android_game_method_executed"])

    def test_unpinned_source_rejected_by_default(self):
        data, _ = fixture()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            slot.virtual_slot(data)

    def test_corrupted_metadata_header_rejected(self):
        data, _ = fixture()
        struct.pack_into("<I", data, 4, 29)
        with self.assertRaisesRegex(ValueError, "v27"):
            slot.virtual_slot(data, source_locked=False)

    def test_wrong_implementation_vtable_pointer_rejected(self):
        data, offsets = fixture()
        struct.pack_into("<I", data, offsets["vtable"] + 19*4, 0x60000001 | (3 << 1))
        with self.assertRaisesRegex(ValueError, "not authenticated"):
            slot.virtual_slot(data, source_locked=False)

    def test_wrong_method_slot_rejected(self):
        data, offsets = fixture()
        struct.pack_into("<H", data, offsets["methods"] + 2*32+28, 8)
        with self.assertRaisesRegex(ValueError, "token/slot/arity"):
            slot.virtual_slot(data, source_locked=False)

    def test_wrong_receiver_inheritance_rejected(self):
        data, offsets = fixture()
        struct.pack_into("<I", data, offsets["types"] + 2*88 + 4*4, 999)
        with self.assertRaisesRegex(ValueError, "does not derive"):
            slot.virtual_slot(data, source_locked=False)

    def test_not_first_static_field_rejected(self):
        data, offsets = fixture()
        struct.pack_into("<I", data, offsets["fields"], 0)  # empty string
        with self.assertRaisesRegex(ValueError, "not first"):
            slot.virtual_slot(data, source_locked=False)

    def test_truncated_table_rejected(self):
        data, _ = fixture()
        struct.pack_into("<I", data, 160+4, 99999999)
        with self.assertRaisesRegex(ValueError, "bounds"):
            slot.virtual_slot(data, source_locked=False)

    def test_corrupted_override_token_rejected(self):
        data, offsets = fixture()
        struct.pack_into("<I", data, offsets["methods"] + 2*32+20, 0x06000001)
        with self.assertRaisesRegex(ValueError, "token/slot/arity"):
            slot.virtual_slot(data, source_locked=False)


if __name__ == "__main__":
    unittest.main()
