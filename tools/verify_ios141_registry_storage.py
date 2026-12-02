#!/usr/bin/env python3
"""Read-only original iOS v1.4.1 build93 IL2CPP v27 field generic-type verifier.

Original private UnityFramework and metadata must stay on the user's machine.
Static type evidence is NOT a managed receiver/MethodInfo or an Android call.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import struct
from pathlib import Path
from verify_ios141_source_contract import macho_segments, map_vm, FRAMEWORK_SHA, METADATA_SHA

FIELDS = (
    ('m_VirtualAxes', 6806, 'Dictionary`2', ('string', 'VirtualAxis')),
    ('m_VirtualButtons', 6808, 'Dictionary`2', ('string', 'VirtualButton')),
    ('m_AlwaysUseVirtual', 14126, 'List`1', ('string',)),
)

def table(data: bytes, offset: int, stride: int) -> tuple[int, int]:
    if offset + 8 > len(data):
        raise ValueError("metadata header truncated")
    at, size = struct.unpack_from("<II", data, offset)
    if at < 256 or at > len(data) or size > len(data)-at or size % stride:
        raise ValueError("bad metadata table bounds or stride")
    return at, size // stride

def checked_map(binary: bytes, segs, va: int, size: int) -> int:
    if size <= 0 or va < 0:
        raise ValueError("invalid source read size/address")
    return map_vm(segs, va, va+size)

def u64(binary, segs, va):
    return struct.unpack_from("<Q",binary,checked_map(binary,segs,va,8))[0]

def u32(binary, segs, va):
    return struct.unpack_from("<I",binary,checked_map(binary,segs,va,4))[0]

def name(metadata, strings, index):
    offset, count = strings
    if index < 0 or index >= count:
        raise ValueError("metadata name index out of range")
    start = offset + index
    end = metadata.find(b"\0",start,min(offset+count,start+512))
    if end < 0:
        raise ValueError("invalid metadata string")
    return metadata[start:end].decode("utf-8")

def resolve_field_types(binary: bytes, metadata: bytes, metadata_reg: int,
                        fields=FIELDS, *, pinned_layout=True) -> dict:
    if len(metadata) < 256 or struct.unpack_from("<II",metadata) != (0xFAB11BAF,27):
        raise ValueError("expected IL2CPP metadata v27")
    segs=macho_segments(binary)
    names=table(metadata,24,1)
    type_at,type_count=table(metadata,160,88)
    field_at,field_count=table(metadata,96,12)
    candidates=[]
    for i in range(type_count):
        ni,nsi=struct.unpack_from("<II",metadata,type_at+88*i)
        if name(metadata,names,ni)=="VirtualInput" and name(metadata,names,nsi)=="UnityStandardAssets.CrossPlatformInput":
            candidates.append(i)
    if len(candidates)!=1:
        raise ValueError("original VirtualInput type missing or ambiguous")
    row=struct.unpack_from("<16I8H2I",metadata,type_at+88*candidates[0])
    first,count=row[8],row[18]
    if first>field_count or count>field_count-first:
        raise ValueError("invalid VirtualInput field range")
    actual={}
    for j in range(first,first+count):
        ni,index,_=struct.unpack_from("<IiI",metadata,field_at+j*12)
        key=name(metadata,names,ni)
        if key in actual: raise ValueError("duplicate source field name")
        actual[key]=index
    # Il2CppMetadataRegistration: typesCount at +0x30, types pointer at +0x38.
    registered=u64(binary,segs,metadata_reg+0x30)
    type_ptrs=u64(binary,segs,metadata_reg+0x38)
    if registered<1 or registered>200000:
        raise ValueError("invalid type registration count")
    checked_map(binary,segs,type_ptrs,registered*8)
    if pinned_layout and (registered,type_ptrs)!=(56791,0x48160E8):
        raise ValueError("source-locked type registration mismatch")
    def typerec(ptr):
        data=u64(binary,segs,ptr)
        enum=(u32(binary,segs,ptr+8)>>16)&0xff
        return enum,data
    def class_name(ptr):
        enum,index=typerec(ptr)
        if enum not in (0x11,0x12) or index>=type_count:
            raise ValueError("generic class argument not an original declared class")
        ni,nsi=struct.unpack_from("<II",metadata,type_at+88*index)
        return name(metadata,names,ni),name(metadata,names,nsi)
    def generic_field(index):
        if index<0 or index>=registered:
            raise ValueError("field type-index outside registration")
        typeptr=u64(binary,segs,type_ptrs+8*index)
        enum,gclass=typerec(typeptr)
        if enum!=0x15: raise ValueError("field is not generic instance type")
        base_ptr=u64(binary,segs,gclass)
        inst=u64(binary,segs,gclass+8)
        base,namespace=class_name(base_ptr)
        argc=u32(binary,segs,inst)
        if argc<1 or argc>8: raise ValueError("bad generic argument count")
        argv=u64(binary,segs,inst+8)
        checked_map(binary,segs,argv,argc*8)
        args=[]
        for i in range(argc):
            arg=u64(binary,segs,argv+8*i)
            kind,_=typerec(arg)
            if kind==0x0e: args.append("string")
            elif kind in (0x11,0x12): args.append(class_name(arg)[0])
            else: raise ValueError("unsupported original generic argument type")
        return base,namespace,tuple(args)
    result={}
    for field,index,base,arguments in fields:
        if field not in actual: raise ValueError("original source field missing")
        if actual[field]!=index: raise ValueError("original field type-index differs")
        classname,namespace,args=generic_field(index)
        if (classname,namespace,args)!=(base,"System.Collections.Generic",arguments):
            raise ValueError("original generic class or argument identity mismatch")
        result[field]={"field_type_index":index,
                       "managed_type":base+"<"+", ".join(arguments)+">"}
    return result

def inspect(binary: bytes, metadata: bytes) -> dict:
    if hashlib.sha256(binary).hexdigest()!=FRAMEWORK_SHA:
        raise ValueError("UnityFramework SHA-256 mismatch")
    if hashlib.sha256(metadata).hexdigest()!=METADATA_SHA:
        raise ValueError("global-metadata SHA-256 mismatch")
    report=resolve_field_types(binary,metadata,0x47D0400)
    return {"status":"PASS","classification":"original private STATIC declared field types ONLY",
            "registry_fields":report,"live_receiver_or_MethodInfo_proven":False,
            "original_method_executed_on_android":False,"gameplay_proven":False}

def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--unityframework",required=True,type=Path)
    p.add_argument("--metadata",required=True,type=Path)
    a=p.parse_args()
    try:
        result=inspect(a.unityframework.read_bytes(),a.metadata.read_bytes())
        code=0
    except (OSError,ValueError,UnicodeError,struct.error) as e:
        result={"status":"BLOCKED","error":str(e),"gameplay_proven":False}
        code=2
    print(json.dumps(result,indent=2,sort_keys=True))
    return code

if __name__=="__main__":
    raise SystemExit(main())
