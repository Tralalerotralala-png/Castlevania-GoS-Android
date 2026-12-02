"""Synthetic ARM64/control-flow and IL2CPP v27 fixtures only; no game contents."""
from __future__ import annotations
import struct
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from verify_ios141_active_input import (
    check_control_flow, validate_metadata_fields, validate_enum_values, encode_bl, decode_bl,
    encode_cond_branch, decode_cond_branch, encode_cbnz_w, encode_ldr_x,
    encode_str_x, encode_str_pre_x, encode_add_x, encode_mov_x, encode_cmp_w_imm,
)

MOBILE, HARDWARE = 0x1291CF0, 0x12E72F8


def synthetic_instructions() -> dict[int, int]:
    # Generated instruction identities, NOT copied from original binary.
    return {
        0x11E5148: encode_mov_x(19,0),
        0x11E5150: encode_bl(0x11E5150,MOBILE),
        0x11E5158: encode_ldr_x(0,8,0xB8),
        0x11E515C: encode_str_pre_x(19,0,8),
        0x11E5170: encode_mov_x(19,0),
        0x11E5178: encode_bl(0x11E5178,HARDWARE),
        0x11E5180: encode_ldr_x(0,8,0xB8),
        0x11E5184: encode_str_pre_x(19,0,16),
        0x11E5194: encode_ldr_x(0,8,0xB8),
        0x11E5198: encode_ldr_x(1,0,8),
        0x11E519C: encode_str_x(1,0,0),
        0x11E5284: encode_cmp_w_imm(19,1),
        0x11E5288: encode_cond_branch(0x11E5288,0x11E52C0),
        0x11E528C: encode_cbnz_w(0x11E528C,0x11E5300,19),
        0x11E52B8: encode_add_x(8,0,16),
        0x11E52BC: 0x14000000 | ((0x11E52EC-0x11E52BC)//4),
        0x11E52E8: encode_add_x(8,0,8),
        0x11E52EC: encode_ldr_x(1,8,0),
        0x11E52F0: encode_str_x(1,0,0),
    }


def synthetic_metadata(fields=('activeInput','s_TouchInput','s_HardwareInput')) -> bytearray:
    strings=bytearray(b'\0')
    ids={}
    for val in ['CrossPlatformInputManager','UnityStandardAssets.CrossPlatformInput',*fields]:
        ids[val]=len(strings)
        strings.extend(val.encode()+b'\0')
    data=bytearray(256)
    struct.pack_into('<II',data,0,0xFAB11BAF,27)
    ss=len(data)
    data.extend(strings)
    fs=len(data)
    for field in fields:
        data.extend(struct.pack('<IiI',ids[field],5,0x04000001))
    ts=len(data)
    t=[0]*26
    t[0],t[1],t[8],t[18]=ids['CrossPlatformInputManager'],ids['UnityStandardAssets.CrossPlatformInput'],0,len(fields)
    data.extend(struct.pack('<16I8H2I',*t))
    for off,start,size in ((24,ss,len(strings)),(96,fs,len(fields)*12),(160,ts,88)):
        struct.pack_into('<II',data,off,start,size)
    return data



def synthetic_enum_metadata(hardware=0,touch=1,swap_names=False) -> bytearray:
    strings=bytearray(b'\0'); ids={}
    for val in ('ActiveInputMethod','value__','Hardware','Touch'):
        ids[val]=len(strings); strings.extend(val.encode()+b'\0')
    data=bytearray(256)
    struct.pack_into('<II',data,0,0xFAB11BAF,27)
    strings_offset=len(data); data.extend(strings)
    fields_offset=len(data)
    names=('value__','Touch','Hardware') if swap_names else ('value__','Hardware','Touch')
    for name in names:
        data.extend(struct.pack('<IiI',ids[name],5,0x04000001))
    types_offset=len(data)
    typ=[0]*26
    typ[0],typ[1],typ[8],typ[18]=ids['ActiveInputMethod'],0,0,3
    data.extend(struct.pack('<16I8H2I',*typ))
    defaults_offset=len(data)
    for field_idx,data_idx in ((1,0),(2,4)):
        data.extend(struct.pack('<iii',field_idx,123,data_idx))
    values_offset=len(data)
    data.extend(struct.pack('<ii',hardware,touch))
    for header,start,size in ((24,strings_offset,len(strings)),(96,fields_offset,36),
                              (160,types_offset,88),(64,defaults_offset,24),(72,values_offset,8)):
        struct.pack_into('<II',data,header,start,size)
    return data



class ActiveInputSelectionSyntheticTests(unittest.TestCase):
    def test_default_mobile_and_switch_enum(self):
        info=check_control_flow(synthetic_instructions(),MOBILE,HARDWARE)
        self.assertEqual(info['default_implementation'],'MobileInput')
        self.assertEqual(info['switch_value_0'],'StandaloneInput')
        self.assertEqual(info['switch_value_1'],'MobileInput')
        self.assertFalse(info['runtime_active_object_observed'])

    def test_wrong_mobile_constructor_rejected(self):
        w=synthetic_instructions()
        w[0x11E5150]=encode_bl(0x11E5150,0x1291500)
        with self.assertRaisesRegex(ValueError,'mobile constructor'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_wrong_hardware_constructor_rejected(self):
        w=synthetic_instructions()
        w[0x11E5178]=encode_bl(0x11E5178,0x12E7150)
        with self.assertRaisesRegex(ValueError,'hardware constructor'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_swapped_default_input_rejected(self):
        w=synthetic_instructions()
        w[0x11E5198]=encode_ldr_x(1,0,16)
        with self.assertRaisesRegex(ValueError,'startup default'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_wrong_constructor_field_storage_rejected(self):
        w=synthetic_instructions()
        w[0x11E5184]=encode_str_pre_x(19,0,8)
        with self.assertRaisesRegex(ValueError,'hardware pointer'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_swapped_switch_selection_rejected(self):
        w=synthetic_instructions()
        w[0x11E52B8]=encode_add_x(8,0,8)
        with self.assertRaisesRegex(ValueError,'switch 0'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_switch_condition_must_use_eq(self):
        w=synthetic_instructions()
        w[0x11E5288]=encode_cond_branch(0x11E5288,0x11E52C0,cond=1)
        with self.assertRaisesRegex(ValueError,'mobile branch'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_nonenum_switch_path_must_return(self):
        w=synthetic_instructions()
        w[0x11E528C]=encode_cbnz_w(0x11E528C,0x11E52D0,19)
        with self.assertRaisesRegex(ValueError,'rejects values'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_ignored_static_state_write_rejected(self):
        w=synthetic_instructions()
        w[0x11E52F0]=encode_str_x(1,0,8)
        with self.assertRaisesRegex(ValueError,'update activeInput'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_missing_instruction_witness_rejected(self):
        w=synthetic_instructions()
        del w[0x11E5158]
        with self.assertRaisesRegex(ValueError,'missing original instruction'):
            check_control_flow(w,MOBILE,HARDWARE)

    def test_forward_and_negative_branch_decoding(self):
        self.assertEqual(decode_bl(0x1000,encode_bl(0x1000,0x2000)),0x2000)
        self.assertEqual(decode_bl(0x2000,encode_bl(0x2000,0x1000)),0x1000)
        self.assertEqual(decode_cond_branch(0x2000,encode_cond_branch(0x2000,0x1000)),(0x1000,0))

    def test_invalid_64bit_offsets_rejected(self):
        for bad in (-8,32768,7):
            with self.assertRaises(ValueError):encode_ldr_x(1,0,bad)

    def test_correct_metadata_field_order(self):
        self.assertEqual(validate_metadata_fields(synthetic_metadata()),
                         ('activeInput','s_TouchInput','s_HardwareInput'))

    def test_wrong_first_field_rejected(self):
        with self.assertRaisesRegex(ValueError,'reordered'):
            validate_metadata_fields(synthetic_metadata(('s_TouchInput','activeInput','s_HardwareInput')))

    def test_wrong_third_field_rejected(self):
        with self.assertRaisesRegex(ValueError,'reordered'):
            validate_metadata_fields(synthetic_metadata(('activeInput','s_TouchInput','hardwareInput')))

    def test_wrong_metadata_version_rejected(self):
        m=synthetic_metadata()
        struct.pack_into('<I',m,4,29)
        with self.assertRaisesRegex(ValueError,'version'):
            validate_metadata_fields(m)

    def test_truncated_field_bounds_rejected(self):
        m=synthetic_metadata()
        struct.pack_into('<I',m,96+4,9999999)
        with self.assertRaisesRegex(ValueError,'malformed metadata'):
            validate_metadata_fields(m)

    def test_missing_field_rejected(self):
        m=synthetic_metadata(('activeInput','s_TouchInput'))
        with self.assertRaisesRegex(ValueError,'invalid manager field'):
            validate_metadata_fields(m)


    def test_enum_hardware_0_touch_1(self):
        self.assertEqual(validate_enum_values(synthetic_enum_metadata()),{'Hardware':0,'Touch':1})

    def test_corrupt_enum_value_rejected(self):
        with self.assertRaisesRegex(ValueError,'Hardware=0'):
            validate_enum_values(synthetic_enum_metadata(hardware=1,touch=0))

    def test_swapped_enum_field_names_rejected(self):
        with self.assertRaisesRegex(ValueError,'names/order'):
            validate_enum_values(synthetic_enum_metadata(swap_names=True))

    def test_truncated_enum_defaults_rejected(self):
        m=synthetic_enum_metadata()
        struct.pack_into('<I',m,64+4,12)
        with self.assertRaisesRegex(ValueError,'Hardware=0'):
            validate_enum_values(m)


if __name__=='__main__':
    unittest.main()
