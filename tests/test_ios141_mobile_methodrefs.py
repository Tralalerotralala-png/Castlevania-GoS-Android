"""Synthetic IL2CPP v27 MethodRef and AArch64 load tests; no original bytes."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from verify_ios141_mobile_methodrefs import decode_ref,decode_ldr_methodref,SITES,REFS

def synthetic_load_x2_from_x8(offset):
    if offset%8 or offset//8>=4096:
        raise ValueError("bad scaled load offset")
    return 0xF9400102|((offset//8)<<10)

class OriginalGenericMethodRefTests(unittest.TestCase):
    def test_metadata_methodspec_index_contract(self):
        self.assertEqual([(name,index) for name,_,index,_,_ in REFS],
                         [("ContainsKey",24453),("get_Item",24456)])
        self.assertEqual(decode_ref(0xC000BF0B),24453)
        self.assertEqual(decode_ref(0xC000BF11),24456)

    def test_wrong_metadata_usage_kind_fails_closed(self):
        for token in (0xA000BF0B,0xE000BF0B,0x0000BF0B):
            with self.assertRaisesRegex(ValueError,"not an uninitialized"):
                decode_ref(token)

    def test_corrupted_uninitialized_flag_or_width_fails_closed(self):
        for token in (0xC000BF0A,-1,0x1C000BF0B):
            with self.assertRaisesRegex(ValueError,"not an uninitialized"):
                decode_ref(token)

    def test_all_six_methodinfo_load_shapes_and_offsets(self):
        self.assertEqual(len(SITES),6)
        for _,offset in SITES:
            self.assertEqual(decode_ldr_methodref(synthetic_load_x2_from_x8(offset)),offset)

    def test_wrong_address_register_or_destination_rejected(self):
        for word in (synthetic_load_x2_from_x8(0x810)^1,
                     synthetic_load_x2_from_x8(0x810)^0x20,0):
            with self.assertRaisesRegex(ValueError,"not a 64-bit"):
                decode_ldr_methodref(word)

    def test_changed_load_offset_detectable(self):
        self.assertNotEqual(decode_ldr_methodref(synthetic_load_x2_from_x8(0x818)),0x810)

if __name__=="__main__":unittest.main()
