#!/usr/bin/env python3
"""Resolve original iOS 1.4.1 build93 input method *static* VAs via CodeGenModule.

Only analyze user-owned private source. Never publish game files or disassembly.
Unslid iOS function starts are NOT executable Android pointers or runtime targets.
"""
from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path

from verify_ios141_source_contract import inspect as inspect_source, macho_segments, map_vm
from verify_ios141_virtual_slot import virtual_slot

FIRSTPASS_NAME = b"Assembly-CSharp-firstpass.dll\x00"
KNOWN_ANCHORS = {
    50093: 0x11D5988,  # ButtonHandler.SetDownState
    50100: 0x11D5F38,  # ButtonHandler_SimpleButton.OnPointerDown
    50121: 0x11D59F4,  # CrossPlatformInputManager.SetButtonDown
}
TARGETS = (
    ("VirtualInput.SetButtonDown", 50204, 0x06000AC0, 9),
    ("MobileInput.SetButtonDown", 50217, 0x06000ACD, 9),
    ("StandaloneInput.SetButtonDown", 50236, 0x06000AE0, 9),
)


def firstpass_metadata_range(metadata: bytes) -> tuple[int, int]:
    """Compute codegen module's contiguous method range from v27 image/types."""
    if len(metadata) < 256 or struct.unpack_from("<II", metadata) != (0xFAB11BAF, 27):
        raise ValueError("unsupported IL2CPP metadata")
    strings, strsize = struct.unpack_from("<II", metadata, 24)
    types, typesize = struct.unpack_from("<II", metadata, 160)
    images, imagesize = struct.unpack_from("<II", metadata, 168)
    methods, methodssize = struct.unpack_from("<II", metadata, 48)
    for label, pos, size, stride in (("strings",strings,strsize,1),("types",types,typesize,88),
                                   ("images",images,imagesize,40),("methods",methods,methodssize,32)):
        if pos < 256 or pos > len(metadata) or size > len(metadata)-pos or size % stride:
            raise ValueError("malformed " + label + " range")
    target_string = FIRSTPASS_NAME[:-1]
    found = []
    for index in range(imagesize//40):
        name_index, _, start, count = struct.unpack_from("<IiiI", metadata, images+index*40)
        if name_index >= strsize:
            raise ValueError("bad image name index")
        at = strings+name_index
        end = metadata.find(b"\x00", at, min(strings+strsize, at+512))
        if end < 0: raise ValueError("invalid metadata image name")
        if metadata[at:end] == target_string:
            found.append((start,count))
    if len(found) != 1:
        raise ValueError("Assembly-CSharp-firstpass image missing/ambiguous")
    first_type,count=found[0]
    if first_type < 0 or count <= 0 or first_type+count>typesize//88:
        raise ValueError("firstpass type bounds invalid")
    ranges=[]
    for i in range(first_type,first_type+count):
        t=types+i*88
        first=struct.unpack_from("<I",metadata,t+9*4)[0]
        number=struct.unpack_from("<H",metadata,t+16*4)[0]
        if not number: continue
        if first == 0xffffffff or first+number>methodssize//32:
            raise ValueError("firstpass method bounds invalid")
        ranges.append((first,first+number))
    if not ranges:
        raise ValueError("firstpass image has no methods")
    ranges.sort()
    for prev,cur in zip(ranges,ranges[1:]):
        if prev[1]!=cur[0]: raise ValueError("firstpass methods are not contiguous")
    return ranges[0][0], ranges[-1][1]-ranges[0][0]


def read_module_table(binary: bytes, module_name: bytes, count: int) -> tuple[list[tuple[int,int,int]], int]:
    """Locate one original codegen module via its unique name/relocated pointer."""
    segments=macho_segments(binary)
    if binary.count(module_name)!=1:
        raise ValueError("codegen module string not unique")
    string_fileoff=binary.find(module_name)
    string_vas=[a+(string_fileoff-off) for a,b,off in segments if off<=string_fileoff<off+b-a]
    if len(string_vas)!=1:
        raise ValueError("codegen module name not uniquely mapped")
    name_ref=struct.pack("<Q",string_vas[0])
    if binary.count(name_ref)!=1:
        raise ValueError("codegen module record not uniquely referenced")
    rec=binary.find(name_ref)
    if rec+24>len(binary):raise ValueError("codegen module record truncated")
    recorded_count,method_ptr_table=struct.unpack_from("<QQ",binary,rec+8)
    if recorded_count!=count or method_ptr_table%8:
        raise ValueError("codegen pointer count/alignment mismatch")
    start=map_vm(segments,method_ptr_table,method_ptr_table+count*8)
    return segments,start


def read_original_method_va(binary: bytes, metadata: bytes, first_method: int,
                            count: int, method_index: int, *, zero_ok: bool=False,
                            table: tuple[list[tuple[int,int,int]],int]|None=None) -> int:
    if method_index < first_method or method_index >= first_method+count:
        raise ValueError("method index outside codegen module")
    segs,start=table if table is not None else read_module_table(binary,FIRSTPASS_NAME,count)
    va=struct.unpack_from("<Q",binary,start+8*(method_index-first_method))[0]
    if va==0 and zero_ok:return va
    if va%4 or va==0 or not any(a<=va<end for a,end,_ in segs if a==0):
        raise ValueError("method pointer not in executable __TEXT region")
    return va


def inspect_codegen(binary: bytes, metadata: bytes) -> dict:
    inspect_source(binary,metadata)  # checks BOTH SHA and three original bodies
    slot=virtual_slot(metadata)     # checks both concrete overrides in authentic v27 metadata
    first,count=firstpass_metadata_range(metadata)
    if (first,count)!=(47453,6981):
        raise ValueError("unexpected source-locked firstpass method range")
    segments,start=read_module_table(binary,FIRSTPASS_NAME,count)
    table=(segments,start)
    for idx,expected_va in KNOWN_ANCHORS.items():
        if read_original_method_va(binary,metadata,first,count,idx,table=table)!=expected_va:
            raise ValueError("codegen pointer table does not reproduce authenticated control anchor")
    out=[]
    for name,index,token,slot_number in TARGETS:
        met_off,met_size=struct.unpack_from("<II",metadata,48)
        if index>=met_size//32:
            raise ValueError("method index outside metadata method table")
        tkn=struct.unpack_from("<I",metadata,met_off+index*32+20)[0]
        stored_slot=struct.unpack_from("<H",metadata,met_off+index*32+28)[0]
        if (tkn,stored_slot)!=(token,slot_number):
            raise ValueError("candidate token/slot mismatch")
        addr=read_original_method_va(binary,metadata,first,count,index,zero_ok=name.startswith("VirtualInput."),table=table)
        if name.startswith("VirtualInput.") and addr!=0:
            raise ValueError("abstract base virtual method unexpectedly has a body")
        out.append({"method":name,"method_token":hex(token),"original_unslid_iOS_VA":hex(addr),
                    "body_address_source":"authenticated firstpass CodeGenModule methodPointer table"})
    return {"status":"PASS","classification":"authenticated STATIC function address mapping ONLY",
            "module":"Assembly-CSharp-firstpass.dll","module_method_count":count,
            "metadata_virtual_slot":slot["slot_index"],"method_pointers":out,
            "runtime_concrete_type_proven":False,"runtime_MethodInfo_proven":False,
            "android_execution_proven":False,"gameplay_proven":False}


def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--unityframework",type=Path,required=True)
    p.add_argument("--metadata",type=Path,required=True)
    p.add_argument("--report",type=Path)
    args=p.parse_args()
    try:
        result=inspect_codegen(args.unityframework.read_bytes(),args.metadata.read_bytes())
        code=0
    except (ValueError,OSError) as exc:
        result={"status":"BLOCKED","classification":"source verification only","error":str(exc),
                "android_execution_proven":False}
        code=2
    output=json.dumps(result,sort_keys=True,indent=2)+"\n"
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(output,encoding="utf-8")
    print(output,end="")
    return code

if __name__=="__main__":
    raise SystemExit(main())
