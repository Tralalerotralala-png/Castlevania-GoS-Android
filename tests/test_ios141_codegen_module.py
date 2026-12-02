"""Synthetic CodeGenModule and v27 metadata fixtures only; no proprietary bytes."""
import struct
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import verify_ios141_codegen_module as codegen
from test_ios141_virtual_slot import fixture as slot_fixture


def fake_module(methods=(0x600,0x700,0,0x800)):
    b=bytearray(0x3000)
    struct.pack_into("<IiiIIIII",b,0,0xFEEDFACF,0x0100000C,0,6,3,3*72,0,0)
    for i,(name,va) in enumerate(((b"__TEXT",0),(b"__DATA_CONST",0x1000),(b"__DATA",0x2000))):
        struct.pack_into("<II16sQQQQiiII",b,32+i*72,0x19,72,name,va,0x1000,va,0x1000,7,5,0,0)
    b[0x400:0x400+len(codegen.FIRSTPASS_NAME)]=codegen.FIRSTPASS_NAME
    struct.pack_into("<QQQ",b,0x1100,0x400,len(methods),0x2100)
    for i,p in enumerate(methods):struct.pack_into("<Q",b,0x2100+i*8,p)
    return b


def fake_metadata_image():
    meta,sections=slot_fixture()
    strings=sections["strings"]
    label=b"Assembly-CSharp-firstpass.dll\x00"
    index=struct.unpack_from("<I",meta,24+4)[0]
    # The fixture's strings block is followed by other blocks; append a new
    # independent strings section, updating only the header's two fields.
    new_string_index=index
    old_strings=bytes(meta[strings:strings+index])
    offset=len(meta)
    struct.pack_into("<II",meta,24,offset,len(old_strings)+len(label))
    meta.extend(old_strings+label)
    image_off=len(meta)
    struct.pack_into("<II",meta,168,image_off,40)
    meta.extend(struct.pack("<IiiIiIiIiI",new_string_index,0,0,4,-1,0,-1,1,0,0))
    return meta


class CodeGenModuleTests(unittest.TestCase):
    def test_module_name_count_and_static_method_pointers(self):
        b=fake_module()
        segs,start=codegen.read_module_table(b,codegen.FIRSTPASS_NAME,4)
        self.assertEqual(start,0x2100)
        for i,expected in enumerate((0x600,0x700,0,0x800)):
            self.assertEqual(codegen.read_original_method_va(b,b"",7,4,7+i,zero_ok=i==2,table=(segs,start)),expected)

    def test_wrong_module_count_rejected(self):
        with self.assertRaisesRegex(ValueError,"count"):
            codegen.read_module_table(fake_module(),codegen.FIRSTPASS_NAME,3)

    def test_wrong_module_pointer_rejected(self):
        b=fake_module()
        struct.pack_into("<Q",b,0x1100+16,0x5000)
        with self.assertRaisesRegex(ValueError,"not uniquely mapped"):
            codegen.read_module_table(b,codegen.FIRSTPASS_NAME,4)

    def test_duplicate_module_string_rejected(self):
        b=fake_module()
        b[0x500:0x500+len(codegen.FIRSTPASS_NAME)]=codegen.FIRSTPASS_NAME
        with self.assertRaisesRegex(ValueError,"not unique"):
            codegen.read_module_table(b,codegen.FIRSTPASS_NAME,4)

    def test_bad_pointer_address_and_alignment_rejected(self):
        b=fake_module((0x601,0x700,0,0x800))
        with self.assertRaisesRegex(ValueError,"not in executable"):
            codegen.read_original_method_va(b,b"",7,4,7)
        b=fake_module((0x2100,0x700,0,0x800))
        with self.assertRaisesRegex(ValueError,"not in executable"):
            codegen.read_original_method_va(b,b"",7,4,7)

    def test_missing_abstract_method_rejected_without_zero_ok(self):
        with self.assertRaisesRegex(ValueError,"not in executable"):
            codegen.read_original_method_va(fake_module(),b"",7,4,9)

    def test_method_index_outside_module_rejected(self):
        with self.assertRaisesRegex(ValueError,"outside"):
            codegen.read_original_method_va(fake_module(),b"",7,4,11)

    def test_metadata_image_range_from_fixture(self):
        self.assertEqual(codegen.firstpass_metadata_range(fake_metadata_image()),(0,4))

    def test_invalid_metadata_image_range_rejected(self):
        d=fake_metadata_image()
        image_off=struct.unpack_from("<I",d,168)[0]
        struct.pack_into("<I",d,image_off+12,999)
        with self.assertRaisesRegex(ValueError,"type bounds"):
            codegen.firstpass_metadata_range(d)

    def test_invalid_metadata_header_rejected(self):
        d=fake_metadata_image()
        struct.pack_into("<I",d,4,29)
        with self.assertRaisesRegex(ValueError,"unsupported"):
            codegen.firstpass_metadata_range(d)

if __name__=="__main__":unittest.main()
