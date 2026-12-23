"""Verify all selected hot/cold ARM64 bodies, their dependency targets and both VU tables."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import struct
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_box_link import REGISTER,address,references
from toca_elf import Elf,signed
from toca_samples import executable
import toca_recip_device as device


ORIGINAL="_ZN10toca_recip8originalERN3ps27Vu0RegsEjj"
VISITS="_ZN10toca_recip6visitsE"
FALLBACK="_ZN10toca_recip8fallbackE"
KICK="_ZN3ps22vu4kickEij"


def stock_sizes(archive,meta):
    # The instruction histogram excludes a final operand-less RET. Use the
    # original archive's ELF extents rather than guessing a padding allowance.
    raw=archive.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=meta["control"] or not raw.startswith(b"!<arch>\n"):
        raise ValueError("unmatched VU archive")
    pos=8
    sizes={}
    for member in ("/","vu1_000.o/","vu1_001.o/","vu1_002.o/","vu1_table.o/"):
        head=raw[pos:pos+60]
        if head[:16].rstrip()!=member.encode() or head[58:]!=b"`\n":
            raise ValueError("unexpected VU member")
        n=int(head[48:58])
        pos+=60
        data=raw[pos:pos+n]
        pos+=n+n%2
        if member=="/": continue
        unit=Elf(data)
        for sym in unit.symbols(unit.section(".symtab")):
            if not sym.section or not sym.name.startswith("_ZN10mobile_gen20vu1_"): continue
            if sym.info&15!=2 or sym.name in sizes or not sym.size or sym.size%4:
                raise ValueError("invalid stock extent")
            sizes[sym.name]=sym.size
    if pos!=len(raw): raise ValueError("trailing VU member")
    return sizes


def dispatch(refs,obj,changed):
    table=obj.section(".data.rel.ro")
    rows=obj.bytes(table)
    if len(rows)!=68*24: raise ValueError("wrong VU dispatch extent")
    slots=list(obj.relocations(obj.section(".rela.data.rel.ro"),table))
    result={}
    for arm,wrapper in (("stock","_Z18register_mobile_vuv"),("recip","_Z16register_leaf_vuv")):
        pc=refs.defined[wrapper].addr
        a,b,count,call=struct.unpack("<4I",refs.at(".text",pc,16))
        if count!=0x52800881 or b&31: raise ValueError("wrong VU count or table register")
        refs.branch(pc+12,call,REGISTER,False)
        if a==0xd503201f: base=address(b,pc+4,False)
        else:
            if a&31 or b&~0x3ffc00!=0x91000000: raise ValueError("wrong VU table address")
            base=address(a,pc,True)+(b>>10&4095)
        if (refs.at(".data.rel.ro",base,len(rows))!=rows or
                {p-base for p in refs.rel if base<=p<base+len(rows)}!=set(range(8,len(rows),24))):
            raise ValueError("wrong VU keys, units or slots")
        seen=set()
        for i,((key,_,unit),(off,kind,s,add)) in enumerate(zip(struct.iter_unpack("<QQQ",rows),slots,strict=True)):
            stock=f"_ZN10mobile_gen20vu{unit}_{key:016X}ERN3ps27Vu0RegsEPh"
            target=changed.get(stock,stock)
            if off!=24*i+8 or kind!=257 or add or s.name!=target or unit not in (0,1):
                raise ValueError("changed registration in object")
            if stock!=target: seen.add(stock)
            refs.pointer(base+off,stock if arm=="stock" else target,257)
        if seen!=set(changed): raise ValueError("incomplete VU subset")
        result[arm]=base
    if result["stock"]==result["recip"]: raise ValueError("duplicate VU table")
    return result


def body(refs,stubs,obj,fn,pc,cold=None):
    section=obj.sections[fn.section]
    code=obj.bytes(section)[fn.addr:fn.addr+fn.size]
    linked=refs.at(".text",pc,fn.size)
    if not fn.size or fn.size%4 or pc%4 or len(code)!=fn.size: raise ValueError("wrong body extent")
    rel={}
    for pos,kind,s,add in obj.relocations(obj.section(".rela"+section.name),section):
        if not fn.addr<=pos<fn.addr+fn.size: continue
        off=pos-fn.addr
        if off%4 or off in rel: raise ValueError("bad code relocation")
        rel[off]=(kind,s,add)
    pages={}
    counters=Counter(fixed=fn.size//4-len(rel))
    cold_pc=None
    for off in range(0,len(code),4):
        before,=struct.unpack_from("<I",code,off)
        after,=struct.unpack_from("<I",linked,off)
        if off not in rel:
            if before!=after: raise ValueError(f"{fn.name}: changed word at {off:#x}")
            continue
        kind,s,add=rel[off]
        here=pc+off
        if kind in (282,283):
            dest=here+4*signed(after&0x3ffffff,26)
            if after>>26!=(37 if kind==283 else 5): raise ValueError("wrong call opcode")
            if not s.name:
                if cold is None or cold_pc or kind!=282 or cold.section!=s.section or cold.addr!=add:
                    raise ValueError("unexpected cold dispatch")
                cold_pc=dest
            elif add or not (dest in stubs and stubs[dest].name==s.name or
                             s.name in refs.defined and dest==refs.defined[s.name].addr):
                raise ValueError("wrong call to "+s.name)
            if s.name==KICK: counters["kick_sites"]+=1
            if s.name==ORIGINAL: counters["guards"]+=1
            counters["branches"]+=1
            continue
        ref=s,add
        if kind in (275,311):
            if after==0xd503201f and kind==275 and rel.get(off+4)==(277,s,add):
                pages[ref]=None
            else:
                if (before^after)&0x9f00001f: raise ValueError("wrong page register")
                pages[ref]=address(after,here,True)
            counters["pages"]+=1
            continue
        if ref not in pages or kind not in (277,286,299,312): raise ValueError("unknown load")
        width={277:1,286:8,299:16,312:8}[kind]
        if pages[ref] is None:
            if kind!=277 or (before^after)&31: raise ValueError("invalid relaxed address")
            dest=address(after,here,False)
        else:
            if (before^after)&~0x3ffc00: raise ValueError("changed load or address register")
            dest=pages[ref]+(after>>10&4095)*width
        if kind==312:
            name=FALLBACK if fn.name==ORIGINAL else VISITS
            if s.name!=name or add: raise ValueError("unexpected counter")
            refs.at(".got",dest,8)
            refs.pointer(dest,name,1025)
            counters["got"]+=1
        else:
            data=obj.sections[s.section]
            if kind==277:
                # The two-byte jump tables include a {2,0} pair folded into
                # a zero-terminated string by the compiler.
                if data.name not in (".rodata",".rodata.str1.1"): raise ValueError("wrong table")
                width=2
            elif data.name!=".rodata.cst"+str(width): raise ValueError("wrong vector width")
            if refs.at(".rodata",dest,width)!=obj.bytes(data)[add:add+width]:
                raise ValueError("different VU constant or table")
            counters["constants"]+=1
    if (cold is not None)!=(cold_pc is not None) or counters["got"]!=int(cold is not None or fn.name==ORIGINAL):
        raise ValueError("missing reciprocal guard or visits")
    return dict(pc=pc,**counters),cold_pc


def compare(native,obj,meta,standalone,sizes):
    elf=Elf(native)
    segment=executable(native)
    text=elf.section(".text")
    if not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"]: raise ValueError("invalid text")
    refs=references(elf,standalone)
    stubs=elf.plt()
    symbols={s.name:s for s in obj.symbols(obj.section(".symtab")) if s.info&15==2}
    programs=meta["inputs"]["selected"]
    if refs.defined[VISITS].size!=8*len(programs) or refs.defined[FALLBACK].size!=8:
        raise ValueError("misplaced visit counters")
    changed={}
    bodies={}
    for key in programs:
        hot=f"_ZN10toca_recip20vu1_{key}ERN3ps27Vu0RegsEPh"
        cold=f"_ZN10toca_recipL22vu1_{key}_cERN3ps27Vu0RegsEPhRNS0_5vuops5VuDazERj"
        stock=hot.replace("10toca_recip","10mobile_gen")
        changed[stock]=hot
        pc=refs.defined[hot].addr
        if (pc==refs.defined[stock].addr or refs.defined[hot].size!=symbols[hot].size or
                refs.defined[stock].size!=sizes[stock]):
            raise ValueError("wrong stock or reciprocal body")
        bodies[key],dest=body(refs,stubs,obj,symbols[hot],pc,symbols[cold])
        if standalone and dest!=refs.defined[cold].addr: raise ValueError("wrong sticky dispatch")
        bodies[key+"_c"],_=body(refs,stubs,obj,symbols[cold],dest)
    for label,b in bodies.items():
        expected=meta["disassembly"]["recip"][label]
        if b["kick_sites"]!=expected["kick_sites"] or b["guards"]!=expected["guards"]:
            raise ValueError("different guard or kick coverage")
    bodies["fallback"],_=body(refs,stubs,obj,symbols[ORIGINAL],refs.defined[ORIGINAL].addr)
    if len({v["pc"] for v in bodies.values()})!=len(bodies): raise ValueError("aliased reciprocal bodies")
    return dict(segment=segment,bodies=bodies,tables=dispatch(refs,obj,changed))


def linked(stage,game,apk,digest,*,save=True):
    key=device.leaf.KEYS[game]
    folder,archive,meta=device.build(stage,key)
    sizes=stock_sizes(stage/archive,meta)
    if file_hash(apk)!=digest: raise ValueError("different reciprocal APK")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        dex=z.read("classes.dex")
    if (native.count(device.OBJECT[key].encode())!=1 or b"[toca-recip]" not in native or
            b"tocaLeaf" not in dex or b"Invalid TOCA reciprocal arm" not in dex):
        raise ValueError("missing VU object or selector")
    obj=Elf((folder/"leaf.o").read_bytes())
    report=dict(apk=digest,arm=device.ARM[key],files=meta["files"],native=hashlib.sha256(native).hexdigest(),
                differential=compare((folder/"check-leaf").read_bytes(),obj,meta,True,sizes),
                pilot=compare(native,obj,meta,False,sizes))
    if not save: return report
    path=apk.parent/"linked-recip-v1.json"
    save_audit(path,report)
    return file_hash(path)


def verify(stage,game):
    from sound_audit import RECIP_APKS
    digest=RECIP_APKS[game]
    path=device.recip.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    return linked(stage,game,path/(game+"-ordered.apk"),digest)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    for game in device.leaf.KEYS: print(game,verify(args.stage,game))
