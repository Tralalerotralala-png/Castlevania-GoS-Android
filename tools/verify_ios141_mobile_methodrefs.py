#!/usr/bin/env python3
"""PRIVATE source-locked IL2CPP v27 MobileInput Dictionary MethodRef checker.

Only user-held original iOS 1.4.1 build93 UnityFramework and metadata inputs.
Emits derived identifiers, never original bytes/code or runtime pointers.
"""
import argparse,struct,json
from pathlib import Path
from verify_ios141_mobile_button_lifecycle import inspect as source_proof
from verify_ios141_source_contract import macho_segments,map_vm

META_REG=0x47D0400
REFS=(("ContainsKey",0x4A7F810,24453,12202,0x06002FAB),
      ("get_Item",0x4A7F828,24456,12195,0x06002FA4))
SITES=((0x1291574,0x810),(0x129159C,0x828),
       (0x1291618,0x810),(0x1291640,0x828),
       (0x12916BC,0x810),(0x12916E4,0x828))

def decode_ldr_methodref(word):
    # Decode AArch64 LDR X2,[X8,#imm] without embedding game instruction bytes.
    if (word&0xFFC003FF)!=0xF9400102:
        raise ValueError("not a 64-bit AArch64 LDR x2 from x8")
    return ((word>>10)&0xFFF)*8

def decode_ref(word):
    # Unity v27 MethodRef usage kind=6, low bit=uninitialized marker.
    if not 0<=word<=0xFFFFFFFF or word>>29!=6 or not word&1:
        raise ValueError("not an uninitialized v27 MethodRef usage")
    return (word&0x1FFFFFFF)>>1

def inspect(binary,metadata):
    source_proof(binary,metadata)  # SHA-locked original + 12 direct B/BL edges
    segs=macho_segments(binary)
    def read(va,fmt):
        size=struct.calcsize(fmt)
        return struct.unpack_from(fmt,binary,map_vm(segs,va,va+size))
    def section(header,stride):
        start,length=struct.unpack_from("<II",metadata,header)
        if start<256 or start>len(metadata) or length>len(metadata)-start or length%stride:
            raise ValueError("invalid metadata table bounds")
        return start,length//stride
    strings,string_count=section(24,1)
    methods,method_count=section(48,32)
    types,type_count=section(160,88)
    def name(index):
        if not 0<=index<string_count:raise ValueError("bad metadata name index")
        at=strings+index
        end=metadata.find(b"\0",at,min(at+512,strings+string_count))
        if end<0:raise ValueError("unterminated metadata string")
        return metadata[at:end].decode("utf-8")
    instance_count,instance_table=read(META_REG+0x10,"<QQ")
    spec_count,spec_table=read(META_REG+0x40,"<QQ")
    if (instance_count,spec_count)!=(10414,109889):
        raise ValueError("original generic registration count mismatch")
    map_vm(segs,instance_table,instance_table+8*instance_count)
    map_vm(segs,spec_table,spec_table+12*spec_count)
    proven=[];class_inst=None
    for label,cell,expected_index,method_def,expected_token in REFS:
        decoded=decode_ref(read(cell,"<Q")[0])
        if decoded!=expected_index or decoded>=spec_count:
            raise ValueError("original MethodRef index mismatch")
        definition,instance,method_instance=read(spec_table+12*decoded,"<iii")
        if (definition,instance,method_instance)!=(method_def,2174,-1):
            raise ValueError("original MethodSpec context mismatch")
        if not 0<=definition<method_count:raise ValueError("MethodDef out of bounds")
        row=struct.unpack_from("<IiiiiIHHHH",metadata,methods+32*definition)
        if not 0<=row[1]<type_count:raise ValueError("declaring TypeDef out of bounds")
        owner=struct.unpack_from("<16I8H2I",metadata,types+88*row[1])
        if (name(row[0]),row[5],row[9],name(owner[0]),name(owner[1]))!=(
                label,expected_token,1,"Dictionary"+chr(96)+"2","System.Collections.Generic"):
            raise ValueError("original generic MethodDefinition signature mismatch")
        class_inst=instance
        proven.append({"method":"Dictionary<string,VirtualButton>."+label,
                       "MethodSpec_index":decoded,"usage_cell_iOS":hex(cell),
                       "MethodDef_token":hex(expected_token)})
    inst=read(instance_table+8*class_inst,"<Q")[0]
    argc=read(inst,"<I")[0]
    argv=read(inst+8,"<Q")[0]
    if argc!=2:raise ValueError("generic instantiation argument count mismatch")
    map_vm(segs,argv,argv+16)
    arg0=read(argv,"<Q")[0];arg1=read(argv+8,"<Q")[0]
    k0=(read(arg0+8,"<I")[0]>>16)&255
    k1=(read(arg1+8,"<I")[0]>>16)&255
    typeidx=read(arg1,"<Q")[0]
    if (k0,k1,typeidx)!=(0x0E,0x12,7615):
        raise ValueError("original generic string/VirtualButton instantiation mismatch")
    button_type=struct.unpack_from("<16I8H2I",metadata,types+88*typeidx)
    if name(button_type[0])!="VirtualButton" or name(button_type[1])!="":
        raise ValueError("original VirtualButton class mismatch")
    for site,offset in SITES:
        if decode_ldr_methodref(read(site,"<I")[0])!=offset:
            raise ValueError("source MethodRef load mismatch")
    return {"status":"PASS",
            "classification":"original private STATIC generic MethodRef proof only",
            "dictionary_type":"Dictionary<string, VirtualButton>",
            "methodrefs":proven,"source_load_sites_verified":len(SITES),
            "runtime_MethodInfo_proven":False,"live_managed_receiver_proven":False,
            "complete_native_helper_ABI_proven":False,
            "android_original_game_method_executed":False,"gameplay_proven":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--unityframework",type=Path,required=True)
    p.add_argument("--metadata",type=Path,required=True)
    a=p.parse_args()
    try:
        result=inspect(a.unityframework.read_bytes(),a.metadata.read_bytes());code=0
    except (OSError,ValueError,UnicodeError,struct.error) as e:
        result={"status":"BLOCKED","error":str(e),"android_original_game_method_executed":False};code=2
    print(json.dumps(result,sort_keys=True,indent=2));return code

if __name__=="__main__":raise SystemExit(main())
