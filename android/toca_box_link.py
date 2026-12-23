"""Verify the VU0 code, constants, call counter and both dispatch tables after linking."""
import argparse
from pathlib import Path
import struct
from types import SimpleNamespace
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
import toca_box_device as box
from toca_elf import Elf,signed
from toca_samples import executable


SYMBOL="_ZN8toca_box20vu0_"+box.KEY+"ERN3ps27Vu0RegsEPh"
STOCK=SYMBOL.replace("8toca_box","10mobile_gen")
COUNT="_ZN8toca_box5callsE"
REGISTER="_ZN3ps22vu17register_programsEPKNS0_7ProgramEj"


def address(ins,pc,page):
    imm=signed(((ins>>5&0x7ffff)<<2)|(ins>>29&3),21)
    if ins&0x9f000000!=(0x90000000 if page else 0x10000000):
        raise ValueError("wrong address instruction")
    return (pc&~4095)+4096*imm if page else pc+imm


def references(elf,standalone):
    """Resolve LLD data, code and relocation references for a World Tour VU object."""
    symbols=elf.symbols(elf.section(".symtab" if standalone else ".dynsym"))
    defined={s.name:s for s in symbols if s.addr}
    stubs=elf.plt()
    dyn=elf.section(".rela.dyn")
    rel={}
    for pos,kind,s,add in elf.relocations(dyn,elf.sections[dyn.info]):
        if pos in rel: raise ValueError("duplicate relocation")
        rel[pos]=(kind,s,add)

    def at(sec,pc,n):
        section=elf.section(sec)
        if not section.addr<=pc<=section.addr+section.size-n: raise ValueError("misplaced "+sec)
        start=section.offset+pc-section.addr
        return elf.data[start:start+n]

    def pointer(slot,name,kind):
        target=defined[name]
        fmt,s,add=rel.get(slot,(0,None,0))
        if not (fmt==1027 and not s.name and add==target.addr if standalone else
                fmt==kind and s.name==name and s.addr==target.addr and not add):
            raise ValueError("wrong reference to "+name)

    def branch(pc,word,name,link):
        dest=pc+4*signed(word&0x3ffffff,26)
        if word>>26!=(37 if link else 5) or not (
                dest==defined[name].addr or dest in stubs and stubs[dest].name==name):
            raise ValueError("wrong branch to "+name)

    return SimpleNamespace(defined=defined,rel=rel,at=at,pointer=pointer,branch=branch)


def compare(native,obj,*,standalone):
    elf=Elf(native)
    segment=executable(native)
    text=elf.section(".text")
    if not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"]:
        raise ValueError("wrong text bounds")
    refs=references(elf,standalone)
    defined,at=refs.defined,refs.at
    fn,=[s for s in obj.symbols(obj.section(".symtab")) if s.name==SYMBOL]
    pc=defined[SYMBOL].addr
    if (fn.addr or fn.size!=5260 or defined[SYMBOL].size!=fn.size or defined[STOCK].size!=91760 or
            defined[COUNT].size!=8 or pc%4 or pc==defined[STOCK].addr):
        raise ValueError("different VU0 functions or counter")
    raw=obj.section(".text")
    code=obj.bytes(raw)[:fn.size]
    linked=at(".text",pc,fn.size)
    reloc={off:(k,s,a) for off,k,s,a in obj.relocations(obj.section(".rela.text"),raw) if off<fn.size}
    pages={}
    sizes={286:8,299:16,312:8}
    constants=[]
    for off in range(0,fn.size,4):
        before,=struct.unpack_from("<I",code,off)
        after,=struct.unpack_from("<I",linked,off)
        if off not in reloc:
            if before!=after: raise ValueError(f"changed VU0 word {off:#x}")
            continue
        kind,s,add=reloc[off]
        ref=(s,add)
        if kind==283 and s.name=="_ZN3ps22vu7stoppedEv" and not add:
            refs.branch(pc+off,after,s.name,True)
        elif kind in (275,311):
            if (before^after)&0x9f00001f: raise ValueError("wrong page register")
            pages[ref]=address(after,pc+off,True)
        elif kind in sizes:
            if (before^after)&~0x3ffc00 or ref not in pages: raise ValueError("wrong load")
            n=sizes[kind]
            loc=pages.pop(ref)+(after>>10&4095)*n
            if kind==312 and s.name==COUNT:
                at(".got",loc,n)
                refs.pointer(loc,COUNT,1025)
            else:
                if at(".rodata",loc,n)!=obj.bytes(obj.sections[s.section])[add:add+n]:
                    raise ValueError("changed integer vector constant")
                constants.append(loc)
        else: raise ValueError("unexpected VU0 relocation")
    if pages or len(reloc)!=9 or len(constants)!=3: raise ValueError("incomplete VU0 body")
    tables=registrations(refs,obj,SYMBOL,STOCK,"box")
    return dict(segment=segment,pc=pc,checked=fn.size//4-len(reloc),relocations=len(reloc),
                constants=constants,tables=tables,programs=68)


def registrations(refs,obj,symbol,stock,variant):
    # LLD can relax ADRP + ADD to NOP + ADR. Follow the actual table
    # selected by each wrapper, even when both contain identical keys.
    table=obj.section(".data.rel.ro")
    entries=list(obj.relocations(obj.section(".rela.data.rel.ro"),table))
    if len(entries)!=68 or table.size!=68*24 or sum(s.name==symbol for _,_,s,_ in entries)!=1:
        raise ValueError("wrong VU dispatch count")
    tables={}
    for arm,wrapper in (("stock","_Z18register_mobile_vuv"),(variant,"_Z16register_leaf_vuv")):
        start=refs.defined[wrapper].addr
        a,b,count,jump=struct.unpack("<4I",refs.at(".text",start,16))
        if count!=0x52800881 or b&31: raise ValueError("wrong registration arguments")
        refs.branch(start+12,jump,REGISTER,False)
        if a==0xd503201f: base=address(b,start+4,False)
        else:
            if a&31 or b&~0x3ffc00!=0x91000000: raise ValueError("wrong registration table load")
            base=address(a,start,True)+(b>>10&4095)
        if refs.at(".data.rel.ro",base,table.size)!=obj.bytes(table):
            raise ValueError("wrong VU keys or units")
        if {p-base for p in refs.rel if base<=p<base+table.size}!=set(range(8,table.size,24)):
            raise ValueError("wrong dispatch slots")
        for i,(off,kind,s,add) in enumerate(entries):
            if off!=24*i+8 or kind!=257 or add: raise ValueError("wrong dispatch relocation")
            refs.pointer(base+off,stock if arm=="stock" and s.name==symbol else s.name,257)
        tables[arm]=base
    return tables


def linked(stage,apk,digest,*,save=True):
    folder,_,files=box.build(stage)
    if file_hash(apk)!=digest: raise ValueError("different VU0 APK")
    with zipfile.ZipFile(apk) as z: native=z.read("lib/arm64-v8a/libpilot.so")
    if native.count(box.OBJECT.encode())!=1: raise ValueError("wrong VU0 object marker")
    obj=Elf((folder/"leaf.o").read_bytes())
    report=dict(apk=digest,arm=box.ARM,files=files,pilot=compare(native,obj,standalone=False),
                differential=compare((folder/"check-leaf").read_bytes(),obj,standalone=True))
    if not save: return report
    path=apk.parent/"linked-box-v1.json"
    save_audit(path,report)
    return file_hash(path)


def verify(stage):
    from sound_audit import BOX_APKS
    digest=BOX_APKS["toca3"]
    apk=box.SRC.parents[1]/"toca-race-driver-3/local/android/private-controls"/digest[:12]/"toca3-ordered.apk"
    return linked(stage,apk,digest)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    print(verify(p.parse_args().stage))
