#!/usr/bin/env python3
"""Source-lock original iOS 1.4.1 startup input defaults (PRIVATE files only).

Evidence is STATIC source identity / control flow. Runtime input object, IL2CPP
method pointers and executable Android game logic are NOT established.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from verify_ios141_codegen_module import (
    inspect_codegen, firstpass_metadata_range, read_module_table,
    read_original_method_va, FIRSTPASS_NAME,
)
from verify_ios141_source_contract import macho_segments, map_vm

# Identity of the ORIGINAL method ranges, externally reproducible as hashes.
INIT_INDEX = 50104
INIT_START, INIT_END = 0x11E50CC, 0x11E51B0
INIT_SHA256 = '1a1cbf86e5e49624979ecc08b14fb6af9bbb7918ea965a7ce46ba57e21ec7a1a'
SWITCH_INDEX = 50106
SWITCH_START, SWITCH_END = 0x11E5254, 0x11E530C
SWITCH_SHA256 = 'b75082d278b6cb31756bfa873ffb327031673118c358c055b37a50a36c6721e3'
MOBILE_CTOR_INDEX, HARDWARE_CTOR_INDEX = 50230, 50245
EXPECTED_CLASS_FIELDS = ('activeInput', 's_TouchInput', 's_HardwareInput')


def encode_bl(pc: int, target: int) -> int:
    displacement = target - pc
    if displacement % 4 or not -(1 << 27) <= displacement < (1 << 27):
        raise ValueError('branch target cannot be represented')
    return 0x94000000 | ((displacement // 4) & 0x03FFFFFF)


def decode_bl(pc: int, word: int) -> int:
    if word & 0xFC000000 != 0x94000000:
        raise ValueError('expected AArch64 BL')
    imm26 = word & 0x03FFFFFF
    if imm26 & 0x02000000:
        imm26 -= 0x04000000
    return pc + imm26 * 4


def encode_cond_branch(pc: int, target: int, *, cond: int = 0) -> int:
    displacement = target - pc
    if displacement % 4 or not -(1 << 20) <= displacement < (1 << 20):
        raise ValueError('conditional branch target out of range')
    return 0x54000000 | (((displacement // 4) & 0x7FFFF) << 5) | cond


def decode_cond_branch(pc: int, word: int) -> tuple[int, int]:
    if word & 0xFF000010 != 0x54000000:
        raise ValueError('expected AArch64 conditional branch')
    imm19 = (word >> 5) & 0x7FFFF
    if imm19 & 0x40000:
        imm19 -= 0x80000
    return pc + imm19 * 4, word & 15


def encode_cbnz_w(pc: int, target: int, register: int) -> int:
    displacement = target - pc
    if displacement % 4 or not -(1 << 20) <= displacement < (1 << 20):
        raise ValueError('CBNZ branch target out of range')
    return 0x35000000 | (((displacement // 4) & 0x7FFFF) << 5) | register


def encode_ldr_x(rt: int, rn: int, offset: int = 0) -> int:
    if offset % 8 or not 0 <= offset <= 32760:
        raise ValueError('64-bit load offset invalid')
    return 0xF9400000 | ((offset // 8) << 10) | (rn << 5) | rt


def encode_str_x(rt: int, rn: int, offset: int = 0) -> int:
    if offset % 8 or not 0 <= offset <= 32760:
        raise ValueError('64-bit store offset invalid')
    return 0xF9000000 | ((offset // 8) << 10) | (rn << 5) | rt


def encode_str_pre_x(rt: int, rn: int, offset: int) -> int:
    if not -(1 << 8) <= offset < (1 << 8):
        raise ValueError('pre-index offset invalid')
    return 0xF8000C00 | ((offset & 0x1FF) << 12) | (rn << 5) | rt


def encode_add_x(rd: int, rn: int, offset: int) -> int:
    if not 0 <= offset < (1 << 12):
        raise ValueError('ADD immediate invalid')
    return 0x91000000 | (offset << 10) | (rn << 5) | rd



def encode_mov_x(rd: int, rm: int) -> int:
    if not (0 <= rd <= 31 and 0 <= rm <= 31):
        raise ValueError('invalid AArch64 MOV register')
    return 0xAA0003E0 | (rm << 16) | rd


def encode_cmp_w_imm(rn: int, value: int) -> int:
    if not (0 <= rn <= 31 and 0 <= value < 4096):
        raise ValueError('invalid AArch64 CMP register/immediate')
    return 0x7100001F | (value << 10) | (rn << 5)


def check_control_flow(words: dict[int, int], mobile_ctor_va: int,
                       hardware_ctor_va: int) -> dict:
    """Check register-transfer/branch witnesses without executing original code.

    The two original method body hashes are separately required by inspect().
    This helper is synthetic-testable with fixture instruction words.
    """
    def word(pc: int) -> int:
        if pc not in words:
            raise ValueError('missing original instruction witness at ' + hex(pc))
        return words[pc]

    def require(pc: int, expected: int, explanation: str) -> None:
        if word(pc) != expected:
            raise ValueError('input selection flow mismatch: ' + explanation)

    if decode_bl(0x11E5150, word(0x11E5150)) != mobile_ctor_va:
        raise ValueError('mobile constructor target mismatch')
    if decode_bl(0x11E5178, word(0x11E5178)) != hardware_ctor_va:
        raise ValueError('hardware constructor target mismatch')

    # Both newly constructed IL2CPP objects returned via x0 are kept in x19,
    # then stored in the class static-field block in source-defined order.
    require(0x11E5148, encode_mov_x(19, 0), 'first object return stored in x19')
    require(0x11E5170, encode_mov_x(19, 0), 'second object return stored in x19')
    require(0x11E5158, encode_ldr_x(0, 8, 0xB8), 'first static fields base')
    require(0x11E515C, encode_str_pre_x(19, 0, 8), 'mobile pointer in second field')
    require(0x11E5180, encode_ldr_x(0, 8, 0xB8), 'second static fields base')
    require(0x11E5184, encode_str_pre_x(19, 0, 16), 'hardware pointer in third field')
    require(0x11E5194, encode_ldr_x(0, 8, 0xB8), 'final static fields base')
    require(0x11E5198, encode_ldr_x(1, 0, 8), 'load MobileInput as startup default')
    require(0x11E519C, encode_str_x(1, 0, 0), 'store MobileInput as activeInput')

    # SwitchActiveInputMethod parameter w19: 1 selects MobileInput (field+8);
    # 0 selects StandaloneInput (field+16); anything else returns.
    require(0x11E5284, encode_cmp_w_imm(19, 1), 'switch parameter compare with 1')
    if decode_cond_branch(0x11E5288, word(0x11E5288)) != (0x11E52C0, 0):
        raise ValueError('switch mobile branch mismatch')
    require(0x11E528C, encode_cbnz_w(0x11E528C, 0x11E5300, 19),
            'switch rejects values other than 0 or 1')
    require(0x11E52B8, encode_add_x(8, 0, 16), 'switch 0 chooses hardware input')
    require(0x11E52E8, encode_add_x(8, 0, 8), 'switch 1 chooses mobile input')
    require(0x11E52EC, encode_ldr_x(1, 8), 'load selected input object')
    require(0x11E52F0, encode_str_x(1, 0), 'update activeInput')
    # 0 path branches to the same load/store at 0x11e52ec.
    displacement = 0x11E52EC - 0x11E52BC
    require(0x11E52BC, 0x14000000 | ((displacement // 4) & 0x03FFFFFF),
            'switch arms converge on active-input write')
    return {'default_implementation': 'MobileInput',
            'switch_value_0': 'StandaloneInput', 'switch_value_1': 'MobileInput',
            'invalid_switch_values': 'no state change',
            'runtime_active_object_observed': False}


def validate_metadata_fields(metadata: bytes) -> tuple[str, str, str]:
    """Confirm original v27 class-field names and order with hard bounds."""
    if len(metadata) < 256 or struct.unpack_from('<II', metadata) != (0xFAB11BAF, 27):
        raise ValueError('metadata version mismatch')
    def sec(h: int, stride: int) -> tuple[int, int]:
        start, size = struct.unpack_from('<II', metadata, h)
        if start < 256 or size % stride or start > len(metadata) or size > len(metadata)-start:
            raise ValueError('malformed metadata table')
        return start, size // stride
    strings, length = sec(24, 1)
    types, ntypes = sec(160, 88)
    fields, nfields = sec(96, 12)
    def name(index: int) -> str:
        if index < 0 or index >= length: raise ValueError('bad metadata string index')
        at = strings + index
        end = metadata.find(b'\x00', at, min(strings+length,at+512))
        if end < 0:raise ValueError('bad metadata name termination')
        return metadata[at:end].decode('utf-8')
    hits=[]
    for i in range(ntypes):
        row = struct.unpack_from('<16I8H2I',metadata,types+i*88)
        if name(row[0])=='CrossPlatformInputManager' and name(row[1])=='UnityStandardAssets.CrossPlatformInput':
            first, num = row[8], row[18]
            if num < 3 or first > nfields or num > nfields-first:
                raise ValueError('invalid manager field range')
            names=[]
            for j in range(first,first+3):
                field_name,_,_ = struct.unpack_from('<IiI',metadata,fields+j*12)
                names.append(name(field_name))
            hits.append(tuple(names))
    if hits != [EXPECTED_CLASS_FIELDS]:
        raise ValueError('original class fields ambiguous or reordered')
    return hits[0]



def validate_enum_values(metadata: bytes) -> dict[str, int]:
    """Read actual v27 enum field defaults; reject spoofed enum mode numbers."""
    if len(metadata) < 256 or struct.unpack_from('<II', metadata) != (0xFAB11BAF, 27):
        raise ValueError('original enum metadata version mismatch')
    def section(header: int, stride: int) -> tuple[int, int]:
        start, size = struct.unpack_from('<II', metadata, header)
        if start < 256 or start > len(metadata) or size % stride or size > len(metadata)-start:
            raise ValueError('malformed enum metadata table')
        return start, size // stride
    strings, length = section(24, 1)
    types, ntypes = section(160, 88)
    fields, nfields = section(96, 12)
    defaults, ndefaults = section(64, 12)
    values, nvalues = section(72, 1)
    def name(index: int) -> str:
        if index < 0 or index >= length: raise ValueError('enum metadata string index')
        at = strings + index
        end = metadata.find(b'\x00',at,min(strings+length,at+512))
        if end < 0: raise ValueError('enum metadata string termination')
        return metadata[at:end].decode('utf-8')
    enums = []
    for i in range(ntypes):
        row = struct.unpack_from('<16I8H2I',metadata,types+i*88)
        if name(row[0]) != 'ActiveInputMethod':continue
        if name(row[1]) != '' or row[18] != 3:
            raise ValueError('unexpected ActiveInputMethod enum signature')
        first = row[8]
        if first > nfields or row[18] > nfields-first:
            raise ValueError('enum field bounds invalid')
        expected_names = ('value__', 'Hardware', 'Touch')
        actual_names = []
        for j in range(first,first+3):
            field_name,_,_ = struct.unpack_from('<IiI',metadata,fields+j*12)
            actual_names.append(name(field_name))
        if tuple(actual_names) != expected_names:
            raise ValueError('enum field names/order mismatch')
        entries={}
        for j in range(ndefaults):
            field_id,_,data_index = struct.unpack_from('<iii',metadata,defaults+j*12)
            if field_id not in (first+1,first+2):continue
            if field_id in entries or data_index<0 or data_index+4>nvalues:
                raise ValueError('enum field default missing/ambiguous/bounds')
            entries[field_id]=struct.unpack_from('<i',metadata,values+data_index)[0]
        if entries != {first+1:0, first+2:1}:
            raise ValueError('enum default constants are not Hardware=0, Touch=1')
        enums.append({'Hardware':entries[first+1], 'Touch':entries[first+2]})
    if len(enums)!=1:
        raise ValueError('original ActiveInputMethod enum missing or ambiguous')
    return enums[0]


def inspect(binary: bytes, metadata: bytes) -> dict:
    inspect_codegen(binary,metadata) # validates exact both private hashes, method bodies, pointer table
    fields = validate_metadata_fields(metadata)
    modes = validate_enum_values(metadata)
    first,count=firstpass_metadata_range(metadata)
    table=read_module_table(binary,FIRSTPASS_NAME,count)
    module=lambda i: read_original_method_va(binary,metadata,first,count,i,table=table)
    if (module(INIT_INDEX),module(SWITCH_INDEX)) != (INIT_START,SWITCH_START):
        raise ValueError('original startup method VA mismatch')
    if (module(MOBILE_CTOR_INDEX),module(HARDWARE_CTOR_INDEX)) != (0x1291CF0,0x12E72F8):
        raise ValueError('source-verified constructor pointer mismatch')
    segments=macho_segments(binary)
    for start,end,expected in ((INIT_START,INIT_END,INIT_SHA256),
                               (SWITCH_START,SWITCH_END,SWITCH_SHA256)):
        offset=map_vm(segments,start,end)
        if hashlib.sha256(binary[offset:offset+end-start]).hexdigest()!=expected:
            raise ValueError('startup/switch method body is not original')
    addresses=(0x11E5148,0x11E5150,0x11E5158,0x11E515C,0x11E5170,0x11E5178,
               0x11E5180,0x11E5184,0x11E5194,0x11E5198,0x11E519C,
               0x11E5284,0x11E5288,0x11E528C,0x11E52B8,0x11E52BC,
               0x11E52E8,0x11E52EC,0x11E52F0)
    words={va:struct.unpack_from('<I',binary,map_vm(segments,va,va+4))[0] for va in addresses}
    observed=check_control_flow(words,module(MOBILE_CTOR_INDEX),module(HARDWARE_CTOR_INDEX))
    return {'status':'PASS','classification':'original PRIVATE STATIC init/switch path ONLY',
            'source':'iOS 1.4.1 build93',
            'metadata_class':'UnityStandardAssets.CrossPlatformInput.CrossPlatformInputManager',
            'fields':list(fields),'original_switch_enum':modes,
            'init_va':hex(INIT_START),'switch_va':hex(SWITCH_START),
            'init_body_sha256':INIT_SHA256,'switch_body_sha256':SWITCH_SHA256,
            **observed,'android_original_game_method_executed':False,'gameplay_proven':False}


def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--unityframework', type=Path, required=True)
    p.add_argument('--metadata',type=Path,required=True)
    p.add_argument('--report',type=Path,help='optional status-only JSON, not original bytes')
    a=p.parse_args()
    try:
        result=inspect(a.unityframework.read_bytes(),a.metadata.read_bytes())
        code=0
    except (OSError,ValueError,UnicodeError) as exc:
        result={'status':'BLOCKED','classification':'source-only verification',
                'error':str(exc),'android_original_game_method_executed':False}
        code=2
    out=json.dumps(result,indent=2,sort_keys=True)+'\n'
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        a.report.write_text(out,encoding='utf-8')
    print(out,end='')
    return code


if __name__=='__main__':
    raise SystemExit(main())
