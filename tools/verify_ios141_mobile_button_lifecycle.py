#!/usr/bin/env python3
"""Fail-closed private-source provenance for original MobileInput named button calls.

Only user-owned original iOS 1.4.1 build93 UnityFramework + metadata v27.
Outputs fixed source identities and hash witnesses, never game code bytes.
STATIC method identity is not runtime IL2CPP ABI, JNI, or playable game.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import struct
from pathlib import Path
from verify_ios141_button_registry_graph import inspect as verify_registration
from verify_ios141_codegen_module import firstpass_metadata_range, read_module_table, read_original_method_va, FIRSTPASS_NAME
from verify_ios141_source_contract import macho_segments, map_vm

# MethodDef index, token, original unslid iOS span, authenticated SHA-256.
METHODS = (
    ("MobileInput.SetButtonDown",50217,0x06000ACD,0x1291520,0x12915C4,"ddfb252b5bcadb6aea93fac286456b702f32fe45e26cb4a8bb03d13e8d230509"),
    ("MobileInput.SetButtonUp",50218,0x06000ACE,0x12915C4,0x1291668,"b741542364461789d105e865c098e566edbe8c8f217b62fefeca98f0acdcf231"),
    ("MobileInput.SetButtonExit",50219,0x06000ACF,0x1291668,0x129170C,"3b58bd9204d7f1ef271832b055148eb95342ee083be6d7c57b21c73630a07a91"),
)
# B/BL branch addresses, target, semantic meaning. Shared dictionary code
# addresses do NOT establish a particular generic instantiation or MethodInfo.
EDGES = (
    (0x129157C,"BL",0x2B7B0DC,"DOWN ContainsKey shared helper"),
    (0x1291588,"BL",0x129134C,"DOWN missing name -> AddButton"),
    (0x12915A4,"BL",0x2B7AD90,"DOWN dictionary get_Item shared helper"),
    (0x12915BC,"B",0x121401C,"DOWN -> VirtualButton.Pressed"),
    (0x1291620,"BL",0x2B7B0DC,"UP ContainsKey shared helper"),
    (0x129162C,"BL",0x129134C,"UP missing name -> AddButton"),
    (0x1291648,"BL",0x2B7AD90,"UP dictionary get_Item shared helper"),
    (0x1291660,"B",0x1214064,"UP -> VirtualButton.Released"),
    (0x12916C4,"BL",0x2B7B0DC,"EXIT ContainsKey shared helper"),
    (0x12916D0,"BL",0x129134C,"EXIT missing name -> AddButton"),
    (0x12916EC,"BL",0x2B7AD90,"EXIT dictionary get_Item shared helper"),
    (0x1291704,"B",0x121409C,"EXIT -> VirtualButton.Exit"),
)
REGISTRY_LOAD_SITES=(0x1291564,0x1291608,0x12916AC)
REGISTRY_FIELD_LOAD_OPCODE=0xF9401680  # original iOS receiver +0x28 (not Android C++ layout)

def decode_branch(pc: int, opcode: int, kind: str) -> int:
    form={"B":0x14000000,"BL":0x94000000}.get(kind)
    if form is None or opcode & 0xFC000000 != form:
        raise ValueError("wrong AArch64 branch form: "+kind)
    offset=opcode & 0x03FFFFFF
    if offset & 0x02000000: offset-=0x04000000
    return pc+4*offset

def check_edges(opcodes: dict[int,int]) -> list[dict]:
    result=[]
    for site,kind,target,label in EDGES:
        if site not in opcodes or decode_branch(site,opcodes[site],kind)!=target:
            raise ValueError("source branch target mismatch: "+label)
        result.append({"edge":label,"site":hex(site),"target_iOS_VA":hex(target),"kind":kind})
    return result

def inspect(binary: bytes, metadata: bytes) -> dict:
    verify_registration(binary,metadata)  # pins both original SHA-256 and upstream graph
    first,count=firstpass_metadata_range(metadata)
    pointers=read_module_table(binary,FIRSTPASS_NAME,count)
    segments=macho_segments(binary)
    methods_at,methods_size=struct.unpack_from("<II",metadata,48)
    verified=[]
    for label,index,token,start,end,hash_expected in METHODS:
        if index>=methods_size//32 or struct.unpack_from("<I",metadata,methods_at+32*index+20)[0]!=token:
            raise ValueError("source method token mismatch: "+label)
        if read_original_method_va(binary,metadata,first,count,index,table=pointers)!=start:
            raise ValueError("original CodeGenModule address mismatch: "+label)
        offset=map_vm(segments,start,end)
        if hashlib.sha256(binary[offset:offset+end-start]).hexdigest()!=hash_expected:
            raise ValueError("source body SHA-256 mismatch: "+label)
        verified.append({"method":label,"token":hex(token),"iOS_start":hex(start),"body_sha256_verified":True})
    opcodes={site:struct.unpack_from("<I",binary,map_vm(segments,site,site+4))[0] for site,*_ in EDGES}
    edges=check_edges(opcodes)
    for site in REGISTRY_LOAD_SITES:
        pos=map_vm(segments,site,site+4)
        if struct.unpack_from("<I",binary,pos)[0]!=REGISTRY_FIELD_LOAD_OPCODE:
            raise ValueError("original registry field load mismatch")
    return {"status":"PASS","classification":"PRIVATE static original iOS MobileInput named lifecycle ONLY",
            "methods":verified,"edges":edges,"iOS_instance_button_dictionary_offset":"0x28",
            "model":"missing button -> AddButton -> lookup -> Pressed/Released/Exit",
            "generic_callsite_MethodInfo_proven":False,"live_IL2CPP_receiver_proven":False,
            "android_original_game_method_executed":False,"gameplay_proven":False}

def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unityframework",type=Path,required=True)
    parser.add_argument("--metadata",type=Path,required=True)
    parser.add_argument("--report",type=Path,help="optional SAFE derived-status JSON")
    args=parser.parse_args()
    try:
        evidence=inspect(args.unityframework.read_bytes(),args.metadata.read_bytes())
        code=0
    except (OSError,ValueError,UnicodeError,struct.error) as ex:
        evidence={"status":"BLOCKED","error":str(ex),"android_original_game_method_executed":False}
        code=2
    output=json.dumps(evidence,sort_keys=True,indent=2)+"\n"
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(output,encoding="utf-8")
    print(output,end="")
    return code

if __name__=="__main__": raise SystemExit(main())
