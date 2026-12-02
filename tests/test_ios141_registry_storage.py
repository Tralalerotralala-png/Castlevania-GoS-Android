"""Synthetic Mach-O and IL2CPP metadata tests; no game bytes or source."""
import struct
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_ios141_registry_storage as s

def fixture():
    binary=bytearray(16384)
    struct.pack_into("<IiiIIIII",binary,0,0xFEEDFACF,0x0100000C,0,6,1,72,0,0)
    struct.pack_into("<II16sQQQQiiII",binary,32,0x19,72,b"__DATA",0,len(binary),0,len(binary),7,3,0,0)
    strings=bytearray(b"\0")
    names={}
    for word in ("VirtualInput","UnityStandardAssets.CrossPlatformInput",
                 "<virtualMousePosition>k__BackingField","m_VirtualAxes",
                 "m_VirtualButtons","m_AlwaysUseVirtual","Dictionary`2",
                 "List`1","System.Collections.Generic","VirtualAxis","VirtualButton"):
        names[word]=len(strings)
        strings.extend(word.encode("utf-8")+b"\0")
    meta=bytearray(256)
    struct.pack_into("<II",meta,0,0xFAB11BAF,27)
    at=len(meta)
    struct.pack_into("<II",meta,24,at,len(strings))
    meta.extend(strings)
    fields=bytearray(48)
    for i,(name,index) in enumerate((
        ("<virtualMousePosition>k__BackingField",0),("m_VirtualAxes",1),
        ("m_VirtualButtons",2),("m_AlwaysUseVirtual",3))):
        struct.pack_into("<IiI",fields,i*12,names[name],index,0x04000000+i)
    at=len(meta)
    struct.pack_into("<II",meta,96,at,len(fields))
    meta.extend(fields)
    types=bytearray(5*88)
    for i,(name,ns) in enumerate((
        ("VirtualInput","UnityStandardAssets.CrossPlatformInput"),
        ("Dictionary`2","System.Collections.Generic"),
        ("List`1","System.Collections.Generic"),("VirtualAxis",""),("VirtualButton",""))):
        row=[0]*26
        row[0],row[1]=names[name],names.get(ns,0)
        if i==0:
            row[8],row[18]=0,4
        struct.pack_into("<16I8H2I",types,88*i,*row)
    at=len(meta)
    struct.pack_into("<II",meta,160,at,len(types))
    meta.extend(types)
    # Synthetic type registration and pointer chain.
    registration=0x200
    table=0x300
    struct.pack_into("<QQ",binary,registration+0x30,10,table)
    cursor=0x500
    def alloc(size):
        nonlocal cursor
        at=cursor
        cursor+=(size+7)&~7
        return at
    def record(data,kind):
        p=alloc(16)
        struct.pack_into("<QI",binary,p,data,kind<<16)
        return p
    str_type=record(0,0x0e)
    axis_type=record(3,0x12)
    button_type=record(4,0x12)
    dict_type=record(1,0x12)
    list_type=record(2,0x12)
    entries=[]
    for index,base,args in ((1,dict_type,(str_type,axis_type)),
                             (2,dict_type,(str_type,button_type)),
                             (3,list_type,(str_type,))):
        argv=alloc(8*len(args))
        for j,pointer in enumerate(args):
            struct.pack_into("<Q",binary,argv+8*j,pointer)
        inst=alloc(16)
        struct.pack_into("<I",binary,inst,len(args))
        struct.pack_into("<Q",binary,inst+8,argv)
        generic_class=alloc(32)
        struct.pack_into("<QQ",binary,generic_class,base,inst)
        descriptor=record(generic_class,0x15)
        struct.pack_into("<Q",binary,table+8*index,descriptor)
        entries.append((descriptor,generic_class,inst,argv))
    return binary,meta,entries

EXPECTED=(
    ("m_VirtualAxes",1,"Dictionary`2",("string","VirtualAxis")),
    ("m_VirtualButtons",2,"Dictionary`2",("string","VirtualButton")),
    ("m_AlwaysUseVirtual",3,"List`1",("string",)),
)

class RegistryStorageTests(unittest.TestCase):
    def test_three_generic_storage_types(self):
        b,m,_=fixture()
        actual=s.resolve_field_types(b,m,0x200,EXPECTED,pinned_layout=False)
        self.assertEqual(actual["m_VirtualButtons"]["managed_type"],
                         "Dictionary`2<string, VirtualButton>")
        self.assertEqual(actual["m_AlwaysUseVirtual"]["managed_type"],
                         "List`1<string>")

    def test_wrong_dictionary_argument_fails_closed(self):
        b,m,r=fixture()
        inst=r[1][2]
        argv=struct.unpack_from("<Q",b,inst+8)[0]
        b[argv+8:argv+16]=b[argv:argv+8]
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            s.resolve_field_types(b,m,0x200,EXPECTED,pinned_layout=False)

    def test_bad_generic_argument_count_rejected(self):
        b,m,r=fixture()
        struct.pack_into("<I",b,r[0][2],9)
        with self.assertRaisesRegex(ValueError,"argument count"):
            s.resolve_field_types(b,m,0x200,EXPECTED,pinned_layout=False)

    def test_bad_type_registration_count_rejected(self):
        b,m,_=fixture()
        struct.pack_into("<Q",b,0x230,2)
        with self.assertRaisesRegex(ValueError,"type-index outside registration"):
            s.resolve_field_types(b,m,0x200,EXPECTED,pinned_layout=False)

    def test_field_index_spoofing_rejected(self):
        b,m,_=fixture()
        bad=(("m_VirtualButtons",6808,"Dictionary`2",("string","VirtualButton")),)
        with self.assertRaisesRegex(ValueError,"type-index differs"):
            s.resolve_field_types(b,m,0x200,bad,pinned_layout=False)

    def test_file_hashes_required_for_original_claim(self):
        b,m,_=fixture()
        with self.assertRaisesRegex(ValueError,"UnityFramework SHA-256"):
            s.inspect(b,m)

    def test_invalid_type_table_stride_rejected(self):
        b,m,_=fixture()
        old=struct.unpack_from("<I",m,164)[0]
        struct.pack_into("<I",m,164,old+1)
        with self.assertRaisesRegex(ValueError,"table bounds or stride"):
            s.resolve_field_types(b,m,0x200,EXPECTED,pinned_layout=False)

    def test_invalid_class_pointer_rejected(self):
        b,m,r=fixture()
        struct.pack_into("<Q",b,r[0][1],0xFFFFFFFFF)
        with self.assertRaisesRegex(ValueError,"not uniquely mapped"):
            s.resolve_field_types(b,m,0x200,EXPECTED,pinned_layout=False)

    def test_original_registration_pin_fail_closed(self):
        b,m,_=fixture()
        with self.assertRaisesRegex(ValueError,"source-locked type registration"):
            s.resolve_field_types(b,m,0x200,EXPECTED)

if __name__=="__main__":
    unittest.main()
