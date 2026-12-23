"""Verify both affine tables, all hot and sticky bodies and the shared original transform."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import struct
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_box_link import address,references
from toca_elf import Elf,signed
from toca_normal_link import EFU,archive
from toca_recip_link import dispatch,stock_sizes,KICK
from toca_samples import executable
import toca_position_device as device


ORIGINAL="_ZN11toca_matrix6Matrix8originalEDv4_jS1_S1_S1_S1_"
VISITS="_ZN13toca_position6visitsE"


def body(refs,stubs,obj,fn,pc,cold):
    section=obj.sections[fn.section]
    original=obj.bytes(section)[fn.addr:fn.addr+fn.size]
    linked=refs.at(".text",pc,fn.size)
    if pc%4 or not fn.size or fn.size%4 or len(original)!=fn.size: raise ValueError("invalid affine extent")
    entries={}
    for pos,kind,s,add in obj.relocations(obj.section(".rela"+section.name),section):
        if not fn.addr<=pos<fn.addr+fn.size: continue
        off=pos-fn.addr
        if off%4 or off in entries: raise ValueError("ambiguous affine relocation")
        entries[off]=(kind,s,add)
    pages={}
    totals=Counter(fixed=fn.size//4-len(entries))
    sticky=None
    for off in range(0,fn.size,4):
        before,=struct.unpack_from("<I",original,off)
        word,=struct.unpack_from("<I",linked,off)
        here=pc+off
        if off not in entries:
            if before!=word: raise ValueError(f"changed affine word {fn.name}+{off:#x}")
            continue
        kind,s,add=entries[off]
        if kind in (282,283):
            target=here+4*signed(word&0x3ffffff,26)
            if word>>26!=(37 if kind==283 else 5): raise ValueError("changed branch opcode")
            if not s.name:
                if cold is None or sticky is not None or kind!=282 or (s.section,add)!=(cold.section,cold.addr):
                    raise ValueError("unexpected affine branch")
                sticky=target
            elif kind!=283 or add or not (target in stubs and stubs[target].name==s.name or
                                           s.name in refs.defined and target==refs.defined[s.name].addr):
                raise ValueError("wrong call to "+s.name)
            totals["branches"]+=1
            totals["guards"]+=s.name==ORIGINAL
            totals["kick_sites"]+=s.name==KICK
            totals["efu_sites"]+=s.name==EFU
            continue
        ref=s,add
        if kind in (275,311):
            if word==0xd503201f and kind==275 and entries.get(off+4)==(277,s,add):
                pages[ref]=None
            else:
                if (before^word)&0x9f00001f: raise ValueError("changed page register")
                pages[ref]=address(word,here,True)
            totals["pages"]+=1
            continue
        if ref not in pages or kind not in (277,286,299,312): raise ValueError("unknown affine load")
        width={277:1,286:8,299:16,312:8}[kind]
        if pages[ref] is None:
            if kind!=277 or (before^word)&31: raise ValueError("wrong relaxed register")
            dest=address(word,here,False)
        else:
            if (before^word)&~0x3ffc00: raise ValueError("wrong load opcode or register")
            dest=pages[ref]+(word>>10&4095)*width
        if kind==312:
            if s.name!=VISITS or add: raise ValueError("unexpected counter")
            refs.at(".got",dest,8)
            refs.pointer(dest,VISITS,1025)
            totals["got"]+=1
        else:
            data=obj.sections[s.section]
            if kind==277:
                if data.name not in (".rodata",".rodata.str1.1"): raise ValueError("wrong jump table")
                width=2
            elif data.name!=".rodata.cst"+str(width): raise ValueError("wrong affine vector type")
            if refs.at(".rodata",dest,width)!=obj.bytes(data)[add:add+width]:
                raise ValueError("changed affine constant or table")
            totals["constants"]+=1
    if (sticky is None)!=(cold is None) or totals["got"]!=int(cold is not None):
        raise ValueError("missing sticky branch or counter")
    return dict(pc=pc,**totals),sticky


def compare(native,obj,meta,standalone,sizes):
    elf=Elf(native)
    segment=executable(native)
    text=elf.section(".text")
    if not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"]: raise ValueError("invalid affine text")
    refs=references(elf,standalone)
    stubs=elf.plt()
    programs=meta["inputs"]["selected"]
    if refs.defined[VISITS].size!=8*len(programs): raise ValueError("wrong affine counters")
    symbols={s.name:s for s in obj.symbols(obj.section(".symtab")) if s.info&15==2}
    # The helper is weak. The differential defines it too, so require the
    # selected COMDAT to be exactly the 78 relocation-free object words.
    helper=symbols[ORIGINAL]
    selected=refs.defined[ORIGINAL]
    original=obj.bytes(obj.sections[helper.section])
    if (helper.addr or helper.size!=312 or selected.size!=helper.size or selected.addr%4 or
            refs.at(".text",selected.addr,selected.size)!=original):
        raise ValueError("changed original transform")
    changed={}
    bodies={}
    asm=meta["disassembly"]
    for ident,(_,labels) in zip(programs,device.arm.position.GROUPS[meta["key"]],strict=True):
        hot=f"_ZN13toca_position20vu1_{ident}ERN3ps27Vu0RegsEPh"
        cold=f"_ZN13toca_positionL22vu1_{ident}_cERN3ps27Vu0RegsEPhRNS0_5vuops5VuDazERj"
        stock=hot.replace("13toca_position","10mobile_gen")
        changed[stock]=hot
        pc=refs.defined[hot].addr
        if (pc==refs.defined[stock].addr or refs.defined[hot].size!=symbols[hot].size or
                refs.defined[stock].size!=sizes[stock] or sizes[stock]!=asm["stock"][ident]["instructions"]*4):
            raise ValueError("unmatched stock or affine extent")
        bodies[ident],dest=body(refs,stubs,obj,symbols[hot],pc,symbols[cold])
        if standalone and dest!=refs.defined[cold].addr: raise ValueError("wrong affine sticky destination")
        bodies[ident+"_c"],_=body(refs,stubs,obj,symbols[cold],dest,None)
        for label,sym in ((ident,hot),(ident+"_c",cold)):
            row=bodies[label]
            expected=asm["position"][label]
            if (symbols[sym].size!=expected["instructions"]*4 or row["kick_sites"]!=expected["kick_sites"] or
                    row["guards"]!=len(labels.split()) or row["guards"]!=expected["guards"] or
                    row["branches"]!=expected["ops"]["bl"]+int(sym==hot)):
                raise ValueError("unmatched affine instruction, guard or branch counts")
    if (len({v["pc"] for v in bodies.values()})!=len(bodies) or
            sum(v["efu_sites"] for v in bodies.values())!={"dtm":0,"osc":42}[meta["key"]]):
        raise ValueError("aliased affine functions or wrong timed EFU coverage")
    tables=dispatch(refs,obj,changed)
    return dict(segment=segment,bodies=bodies,original=selected.addr,
                tables=dict(stock=tables["stock"],position=tables["recip"]))


def linked(stage,game,digest):
    key=device.leaf.KEYS[game]
    folder,lib,meta=device.build(stage,key)
    sizes=stock_sizes(stage/lib,meta)
    apk=archive(game,digest)
    if file_hash(apk)!=digest: raise ValueError("different affine pilot")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        dex=z.read("classes.dex")
    if (native.count(device.OBJECT[key].encode())!=1 or b"[toca-position]" not in native or
            b"[position-program]" not in native or any(tag in native for tag in
            (b"[toca-normal]",b"[toca-recip]",b"[position-check]",b"[position-count]")) or
            b"tocaLeaf" not in dex or b"Invalid TOCA position arm" not in dex):
        raise ValueError("unmatched affine markers or selector")
    obj=Elf((folder/"leaf.o").read_bytes())
    report=dict(apk=digest,arm=device.ARM[key],files=meta["files"],native=hashlib.sha256(native).hexdigest(),
                differential=compare((folder/"check-leaf").read_bytes(),obj,meta,True,sizes),
                pilot=compare(native,obj,meta,False,sizes))
    path=apk.parent/"linked-position-v1.json"
    save_audit(path,report)
    return file_hash(path)


def verify(stage,game):
    from sound_audit import POSITION_APKS
    return linked(stage,game,POSITION_APKS[game])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    for game in device.leaf.KEYS: print(game,verify(args.stage,game))
