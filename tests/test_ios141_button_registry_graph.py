"""No original game bytes: synthetic metadata and ARM64 branch witness tests."""
from pathlib import Path
import importlib.util
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_ios141_button_registry_graph as g


def synthetic_metadata(field_names=g.EXPECTED_FIELDS):
    values = ["", "VirtualInput", "UnityStandardAssets.CrossPlatformInput", *field_names]
    strings = bytearray()
    offsets = {}
    for value in values:
        if value not in offsets:
            offsets[value] = len(strings)
            strings.extend(value.encode("utf-8") + b"\x00")
    fields = bytearray(12 * len(field_names))
    for i, name in enumerate(field_names):
        struct.pack_into("<IiI", fields, 12 * i, offsets[name], 0, 0)
    row = [0] * 26
    row[0] = offsets["VirtualInput"]
    row[1] = offsets["UnityStandardAssets.CrossPlatformInput"]
    row[8] = 0
    row[18] = len(field_names)
    types = struct.pack("<16I8H2I", *row)
    meta = bytearray(256)
    struct.pack_into("<II", meta, 0, 0xFAB11BAF, 27)
    at = {}
    for header, name, value in ((24,"strings",strings),(96,"fields",fields),(160,"types",types)):
        at[name] = len(meta)
        struct.pack_into("<II", meta, header, len(meta), len(value))
        meta.extend(value)
    return meta, at


def encode_branch(pc: int, target: int, kind: str) -> int:
    delta = target - pc
    if delta % 4 or delta < -(1 << 27) or delta >= (1 << 27):
        raise ValueError("branch out of range")
    return {"B":0x14000000,"BL":0x94000000}[kind] | ((delta // 4) & 0x03FFFFFF)


def sample_edges():
    return {pc: encode_branch(pc,target,kind) for pc,kind,target,_ in g.EDGES}


class RegistryGraphTests(unittest.TestCase):
    def test_four_realistic_direct_edges(self):
        proof = g.check_edges(sample_edges())
        self.assertEqual(len(proof), 4)
        self.assertTrue(proof[-1]["edge"].endswith("VirtualInput.RegisterVirtualButton"))

    def test_correct_signed_negative_immediate_branch(self):
        self.assertEqual(g.branch_target(0x1291588,
                          encode_branch(0x1291588, 0x129134C, "BL"), "BL"), 0x129134C)

    def test_wrong_branch_kind_rejected(self):
        edges = sample_edges()
        pc,_,target,_ = g.EDGES[0]
        edges[pc] = encode_branch(pc,target,"B")
        with self.assertRaisesRegex(ValueError,"kind mismatch"):
            g.check_edges(edges)

    def test_wrong_branch_target_rejected(self):
        edges = sample_edges()
        pc,kind,target,_ = g.EDGES[2]
        edges[pc] = encode_branch(pc,target+4,kind)
        with self.assertRaisesRegex(ValueError,"target mismatch"):
            g.check_edges(edges)

    def test_missing_edge_rejected(self):
        edges = sample_edges()
        edges.pop(g.EDGES[3][0])
        with self.assertRaisesRegex(ValueError,"missing"):
            g.check_edges(edges)

    def test_unknown_branch_kind_rejected(self):
        with self.assertRaisesRegex(ValueError,"unsupported"):
            g.branch_target(0x1000,0,"BLR")

    def test_virtual_input_field_names_and_order(self):
        metadata,_ = synthetic_metadata()
        self.assertEqual(g.virtual_input_fields(metadata),g.EXPECTED_FIELDS)

    def test_wrong_dictionary_field_rejected(self):
        labels = list(g.EXPECTED_FIELDS)
        labels[2] = "not_the_original_registry"
        metadata,_ = synthetic_metadata(labels)
        with self.assertRaisesRegex(ValueError,"field order"):
            g.virtual_input_fields(metadata)

    def test_bad_metadata_version_rejected(self):
        metadata,_ = synthetic_metadata()
        struct.pack_into("<I",metadata,4,29)
        with self.assertRaisesRegex(ValueError,"v27"):
            g.virtual_input_fields(metadata)

    def test_truncated_fields_rejected(self):
        metadata,_ = synthetic_metadata()
        struct.pack_into("<I",metadata,96+4,999999)
        with self.assertRaisesRegex(ValueError,"bounds"):
            g.virtual_input_fields(metadata)


if __name__ == "__main__":
    unittest.main()
