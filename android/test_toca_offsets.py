"""Use small ARM64 and PC fixtures to test evidence joins without private images."""
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import toca_binding as binding
from toca_elf import Symbol
import toca_offsets as offsets


class Samples(unittest.TestCase):
    def test_instruction_words_and_order(self):
        text=struct.pack("<2I",0xd503201f,0xd65f03c0)
        section=SimpleNamespace(addr=0x100,size=8)
        a=" 100: d503201f nop\n"
        b=" 104: d65f03c0 ret\n"
        def decode(dump,start=0x100):
            with patch.object(offsets.subprocess,"check_output",return_value=dump):
                return offsets.decode(None,text,section,start,0x108)
        self.assertEqual(decode(a+b)[0x104],["d65f03c0","ret"])
        for bad in (a,b,b+a,a+a+b,a+b.replace("c0","c1"),a+b.replace("104","108")):
            with self.assertRaises(ValueError): decode(bad)
        with self.assertRaises(ValueError): decode(a+b,0x101)

    def test_block_owner_pc_overruns_and_plt_must_agree(self):
        lines=["[pc-module] 100 200 2317000 256 512"]
        counts={"work":48,"external":1,"unmapped":1}
        hits=dict(tids=[22,33],blocks=[],totals={})
        plt=dict(blocks=[])
        for i,thread in enumerate(("main","render")):
            lines.extend([f"[pc-block] {i} {hits['tids'][i]} 100 50 7",
                          "[pc-data] 0 180"+" 100"*30,"[pc-data]"+" 100"*18])
            hits["blocks"].append(dict(thread=thread,first=100,count=50,overruns=7,functions=counts))
            hits["totals"][thread]=counts
            plt["blocks"].append(dict(thread=thread,first=100,targets={"defined/stub":1}))
        stub={384:SimpleNamespace(name="stub",section=1)}
        raw="\n".join(lines)
        def read(log,stubs=stub,profile=hits):
            return offsets.blocks(log,dict(lo=256,hi=512),([256],{256:(260,"work")}),stubs,profile,plt,(100,200))
        self.assertEqual(read(raw)["main"][0][1][256],48)
        for bad in ("\n".join(lines[:-1]),raw.replace("50 7","50 8"),raw.replace("22 ","33 "),
                    raw.replace("0 180","0 181"),raw.replace("0 180","0 200"),raw.replace("0 180","0 100")):
            with self.assertRaises(ValueError): read(bad)
        with self.assertRaises(ValueError): read(raw,{})
        with self.assertRaises(ValueError): read(raw,profile=dict(hits,totals={}))
        with self.assertRaises(ValueError): read(raw,profile=dict(hits,blocks=hits["blocks"][:1]))


class Binding(unittest.TestCase):
    @staticmethod
    def image(bound):
        start=0x200 if bound else 0x100
        text=SimpleNamespace(addr=start)
        strong=Symbol("direct",18,0,1,start+12,4)
        weak=Symbol("weak",34,0,1,start+16,4)
        external=Symbol("extern",18,0,0,0,0)
        caller=Symbol("caller",18,0,1,start,12)
        syms=[caller,caller._replace(name="alias"),strong,weak,external]
        stubs={0x410:weak,0x420:external}
        if not bound: stubs[0x400]=strong
        code=bytearray(struct.pack("<5I",0x94000000+((strong.addr if bound else 0x400)-start)//4,
                     0x14000000+(0x410-start-4)//4,0x94000000+(0x420-start-8)//4,0xd65f03c0,0xd65f03c0))
        return SimpleNamespace(section=lambda name:text,sections=[None,text],symbols=lambda _:syms,
                               bytes=lambda _:code,plt=lambda:stubs)

    def test_binding_preserves_aliases_abi_calls_and_weak_stubs(self):
        stock=self.image(False)
        result,direct,keep=binding.compare(stock,self.image(True))
        self.assertEqual((result["bodies"],direct,keep),(3,{"direct"},{"weak","extern"}))
        self.assertEqual(result["branches"],dict(direct=1,weak=1,**{"import":1}))
        for i in (0,3,4,8):
            image=self.image(True)
            image.bytes(None)[i]^=0x80 if i==3 else 1
            with self.assertRaises(ValueError): binding.compare(stock,image)
        for index,change in ((1,dict(addr=0x204)),(2,dict(other=1)),(2,dict(size=8)),(3,dict(info=18))):
            image=self.image(True)
            syms=image.symbols(None)
            syms[index]=syms[index]._replace(**change)
            with self.assertRaises(ValueError): binding.compare(stock,image)
        image=self.image(True)
        del image.plt()[0x410]
        with self.assertRaises(ValueError): binding.compare(stock,image)

    def test_bound_vu_table_follows_every_local_pointer(self):
        wrapper=0x1000
        base=0x3000
        code=struct.pack("<4I",0xd0000000,0x91000000,0x52800881,0x14000000)
        table=b"".join(struct.pack("<QQQ",k,0,1) for k in range(68))
        defined={"_Z18register_mobile_vuv":SimpleNamespace(addr=wrapper)}
        rel={}
        for i in range(68):
            dest=0x8000+i*4
            defined[f"_ZN10mobile_gen20vu1_{i:016X}ERN3ps27Vu0RegsEPh"]=SimpleNamespace(info=18,addr=dest)
            rel[base+24*i+8]=(1027,SimpleNamespace(name=""),dest)
        def read(sec,pc,n):
            self.assertEqual((pc,n),(wrapper,16) if sec==".text" else (base,len(table)))
            return code if sec==".text" else table
        def check(entries):
            refs=SimpleNamespace(defined=defined,rel=entries,at=read,branch=lambda *_:None,pointer=None)
            with patch.object(binding,"references",return_value=refs), \
                    patch.object(binding,"registration",return_value=dict(entries="checked",units=207)):
                return binding.tables(None,"dtm",True)
        self.assertEqual(check(rel)["programs"],68)
        for bad in ({**rel,base+8:rel[base+32]},{**rel,base:rel[base+8]},dict(list(rel.items())[:-1])):
            with self.assertRaises(ValueError): check(bad)
        code=code[:8]+struct.pack("<I",0x52800861)+code[12:]
        with self.assertRaises(ValueError): check(rel)
