"""Verify the ARM64 EE selectors, both bodies and the original guest entry tables in each APK."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_box_link import address,references
from toca_elf import Elf,signed
from toca_samples import executable
import toca_ram as ram
import toca_ram_arm as arm
from toca_ram_device import HOST


# Hash the base, extent and all 4,096 halfwords per unit from the original split APKs.
TABLES={"dtm":"58a0f13299425abcb65df43f612fb421aea72a3df371d4a5c3cb793555b3ec19",
        "osc":"6653ddf917d538eda73a1d6bed3a82d9cb2a01be70b5de29fc9b7744e2eb502e"}
# Defined weak exports and their PLT names from the original split builds.
WEAK={"dtm":"f51ef24af1e42f39ccd9e132286ad2429891c67420a2e37691da361ee36a4e7e",
      "osc":"630f9077b465a3f65401bf3c7d2bdaa0842ec8b67c487a53eca0141662cdee84"}


def weak_exports(elf,stubs,key):
    symbols=elf.symbols(elf.section(".dynsym"))
    if len({s.name for s in symbols})!=len(symbols): raise ValueError("duplicate dynamic EE symbol")
    weak={s.name:(s.info,s.other,s.size) for s in symbols if s.addr and s.info>>4==2}
    calls=sorted(s.name for s in stubs.values() if s.addr and s.info>>4==2)
    # Only the new report and post-race clock writer differ in size.
    report="_ZN8toca_ram6reportEv"
    clock,=[s for s in weak if s.startswith("_ZN15toca_race_clock6finishE")]
    if weak.pop(clock)!=(34,0,816) or weak.pop(report)[:2]!=(34,0):
        raise ValueError("different EE journal functions")
    calls.remove(report)
    data=json.dumps([weak,calls],sort_keys=True,separators=(",",":")).encode()
    if hashlib.sha256(data).hexdigest()!=WEAK[key]: raise ValueError("different weak EE definitions or PLT")


def registration(refs,key):
    count=ram.CONFIG[key][4]
    pc=refs.defined["_Z23register_generated_codev"].addr
    a,b,c,j=struct.unpack("<4I",refs.at(".text",pc,16))
    if c!=0x52800001+(count<<5) or b&31: raise ValueError("wrong EE unit count or register")
    refs.branch(pc+12,j,"_ZN3ps214register_unitsEPKNS_8UnitInfoEj",False)
    if a==0xd503201f: base=address(b,pc+4,False)
    else:
        if a&31 or b&~0x3ffc00!=0x91000000: raise ValueError("wrong EE table address")
        base=address(a,pc,True)+(b>>10&4095)
    digest=hashlib.sha256()
    for i in range(count):
        u=f"{i:04X}"
        pos=base+24*i
        entry="_ZN3gen12entries_"+u+"E"
        refs.pointer(pos+8,ram.symbol(u),257)
        refs.pointer(pos+16,entry,257)
        data=refs.defined[entry]
        if data.size!=8192 or pos in refs.rel or pos+4 in refs.rel: raise ValueError("invalid EE table")
        digest.update(refs.at(".data.rel.ro",pos,8))
        digest.update(refs.at(".rodata",data.addr,data.size))
    if digest.hexdigest()!=TABLES[key]: raise ValueError("different generated unit or entry list")
    return dict(base=base,units=count,entries=digest.hexdigest())


def selector(refs,obj,u,index):
    name=ram.symbol(u)
    symbol=refs.defined[name]
    pc=symbol.addr
    before,_=arm.function(obj,name)
    if symbol.size!=36 or len(before)!=36: raise ValueError("wrong EE selector extent")
    code=struct.unpack("<9I",refs.at(".text",pc,36))
    masks=(0x9f00001f,0x9f00001f,~0x3ffc00,~0x3ffc00,-1,~0x3ffc00,-1)
    if any((a^b)&mask for a,b,mask in zip(code,struct.unpack("<9I",before),masks)):
        raise ValueError("changed EE selector, increment or zero branch")
    visits=address(code[0],pc,True)
    enabled=address(code[1],pc+4,True)+(code[3]>>10&4095)
    if (code[2]^code[5])&0x3ffc00: raise ValueError("unmatched EE counter access")
    for i,kind in enumerate(("ram","orig")):
        refs.branch(pc+28+4*i,code[7+i],ram.symbol(u,kind),False)
    return enabled,visits+8*(code[2]>>10&4095)-index*8


def body(refs,obj,name,slots,stubs):
    """Compare fixed runs and resolve the target of every relocated instruction."""
    code,rel=arm.function(obj,name)
    symbol=refs.defined[name]
    pc=symbol.addr
    if not pc or pc%4 or symbol.size!=len(code): raise ValueError("wrong EE code extent")
    linked=refs.at(".text",pc,len(code))
    start=0
    pages={}
    counts=Counter(fixed=len(code)//4-len(rel))
    for pos,(kind,target,add) in sorted(rel.items()):
        if code[start:pos]!=linked[start:pos]: raise ValueError(f"{name}: changed EE word before {pos:#x}")
        start=pos+4
        before,=struct.unpack_from("<I",code,pos)
        word,=struct.unpack_from("<I",linked,pos)
        here=pc+pos
        ref=target,add
        if kind in (282,283):
            dest=here+4*signed(word&0x3ffffff,26)
            if (add or word>>26!=(37 if kind==283 else 5) or
                    not (dest in stubs and stubs[dest].name==target or
                         target in refs.defined and dest==refs.defined[target].addr)):
                raise ValueError("wrong EE call to "+target)
            counts["branches"]+=1
        elif kind in (311,312):
            slot=slots[target]
            # LLD's Cortex-A53 843419 fix can move a page-crossing LDR
            # into a two-word island. Check both edges and the actual LDR.
            if kind==312 and word>>26==5:
                stub=here+4*signed(word&0x3ffffff,26)
                word,back=struct.unpack("<II",refs.at(".text",stub,8))
                if (here%4096 not in (0,4,8) or pc<=stub<pc+len(code) or back>>26!=5 or
                        stub+4+4*signed(back&0x3ffffff,26)!=here+4):
                    raise ValueError("unmatched GOT load island")
                counts["islands"]+=1
            if add or (kind==311 and ((before^word)&0x9f00001f or address(word,here,True)!=slot&~4095) or
                       kind==312 and ((before^word)&~0x3ffc00 or 8*(word>>10&4095)!=slot&4095)):
                raise ValueError("wrong GOT target for "+target)
            counts["got"]+=1
        elif kind==275:
            if word==0xd503201f and rel.get(pos+4)==(277,target,add):
                pages[ref]=None
            else:
                if (before^word)&0x9f00001f: raise ValueError("wrong EE constant address register")
                pages[ref]=address(word,here,True)
            counts["pages"]+=1
        elif kind in (299,277):
            page=pages[ref]
            if page is None:
                if kind!=277 or (before^word)&31: raise ValueError("invalid relaxed EE address")
                addr=address(word,here,False)
            else:
                if (before^word)&~0x3ffc00: raise ValueError("wrong EE load or add")
                addr=page+(word>>10&4095)*(16 if kind==299 else 1)
            section=obj.section(target)
            size=16 if kind==299 else section.size
            if (kind==277 and (add or not target.startswith(".rodata._ZN3gen")) or
                    kind==299 and target!=".rodata.cst16" or
                    refs.at(".rodata",addr,size)!=obj.bytes(section)[add:add+size]):
                raise ValueError("changed EE constant or jump table")
            counts["constants" if kind==299 else "tables"]+=1
        else: raise ValueError("unexpected EE relocation")
    if code[start:]!=linked[start:] or counts["tables"]!=1: raise ValueError("unmatched EE tail or jump table")
    return counts


def compare(native,folder,key,meta):
    elf=Elf(native)
    segment=executable(native)
    text=elf.section(".text")
    if not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"]: raise ValueError("wrong code segment")
    refs=references(elf,False)
    registration_info=registration(refs,key)
    slots={}
    for addr,(kind,s,add) in refs.rel.items():
        if kind==1025:
            if add or s.name in slots: raise ValueError("ambiguous GOT entry")
            refs.at(".got",addr,8)
            slots[s.name]=addr
    limit=refs.defined["_ZN3ps215g_store_ram_endE"]
    if (limit.size!=4 or refs.at(".data",limit.addr,4)!=struct.pack("<I",32<<20) or
            refs.defined["_ZN3ps25g_ramE"].size!=(32<<20)+64 or refs.defined["_ZN3ps25g_sprE"].size!=16384):
        raise ValueError("different EE memory configuration")
    def load(name):
        raw=(folder/name).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=meta["files"][name]: raise ValueError("changed "+name)
        return Elf(raw)
    bridge=load("ee_select.o")
    stubs=elf.plt()
    weak_exports(elf,stubs,key)
    bss=elf.section(".bss")
    state=set()
    locations={}
    totals={label:Counter() for label in ("orig","ram")}
    for i,u in enumerate(meta["inputs"]["units"]):
        state.add(selector(refs,bridge,u,i))
        for label in totals:
            name=ram.symbol(u,label)
            obj=load(f"{label}_{u}.o")
            totals[label].update(body(refs,obj,name,slots,stubs))
            locations[name]=refs.defined[name].addr
    (enabled,visits),=state
    if (len(locations)!=64 or len(set(locations.values()))!=64 or not bss.addr<=enabled<bss.addr+bss.size or
            not bss.addr<=visits<=bss.addr+bss.size-256 or visits%8 or visits<=enabled<visits+256):
        raise ValueError("different EE arm or overlapping counters")
    return dict(segment=segment,registration=registration_info,enabled=enabled,visits=visits,locations=locations,totals=totals)


def linked(stage,game,apk,digest,*,save=True):
    key,_,proof,_=HOST[game]
    folder=arm.directory(stage,key)
    path=folder/"audit-v1.json"
    if file_hash(path)!=proof or file_hash(apk)!=digest: raise ValueError("unmatched EE APK or ARM proof")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        dex=z.read("classes.dex")
    if (native.count(proof.encode())!=1 or native.count(b"[toca-ram]")!=1 or b"[ram-check]" in native or
            b"tocaRam" not in dex or b"Invalid serial EE arm" not in dex):
        raise ValueError("wrong EE probe")
    result=dict(apk=digest,arm=proof,**compare(native,folder,key,json.loads(path.read_bytes())))
    if not save: return result
    out=apk.parent/"linked-ram-v1.json"
    save_audit(out,result)
    return file_hash(out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("game",choices=HOST)
    p.add_argument("digest")
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    root=ram.SRC.parents[1]/("toca-race-driver-"+args.game[-1])/"local/android/private-controls"/args.digest[:12]
    print(linked(args.stage,args.game,root/(args.game+"-ordered.apk"),args.digest))
