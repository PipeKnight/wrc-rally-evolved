"""Verify linked FTOI programs, both sticky arms and the two 68-entry dispatch tables."""
import hashlib
import struct
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_box_link import address,references
from toca_elf import Elf,signed
from toca_normal_link import EFU,archive
from toca_recip_link import dispatch,stock_sizes,KICK
from toca_samples import executable


VISITS="_ZN10toca_fixed6visitsE"


def body(refs,stubs,obj,fn,pc,cold):
    section=obj.sections[fn.section]
    original=obj.bytes(section)[fn.addr:fn.addr+fn.size]
    linked=refs.at(".text",pc,fn.size)
    if pc%4 or not fn.size or fn.size%4 or len(original)!=fn.size: raise ValueError("invalid FTOI body")
    rel={}
    for pos,kind,s,add in obj.relocations(obj.section(".rela"+section.name),section):
        if not fn.addr<=pos<fn.addr+fn.size: continue
        off=pos-fn.addr
        if off%4 or off in rel: raise ValueError("overlapping FTOI relocations")
        rel[off]=(kind,s,add)
    result=dict(pc=pc,words=fn.size//4-len(rel),calls=[],kicks=[],efu=[],slots=[],constants=[],plain=[],scaled=[])
    pages={}
    sticky=None
    for off in range(0,fn.size,4):
        before,=struct.unpack_from("<I",original,off)
        word,=struct.unpack_from("<I",linked,off)
        here=pc+off
        if off not in rel:
            if before!=word: raise ValueError(f"changed FTOI word {fn.name}+{off:#x}")
            opcode=word&~0x3ff
            if opcode==0x4ea1b800: result["plain"].append(here)
            if opcode==0x4f3cfc00: result["scaled"].append(here)
            continue
        kind,s,add=rel[off]
        if kind in (282,283):
            target=here+4*signed(word&0x3ffffff,26)
            if word>>26!=(37 if kind==283 else 5): raise ValueError("changed branch opcode")
            if not s.name:
                if cold is None or sticky is not None or kind!=282 or (s.section,add)!=(cold.section,cold.addr):
                    raise ValueError("wrong sticky branch")
                sticky=target
            else:
                if kind!=283 or add or not (target in stubs and stubs[target].name==s.name or
                                            s.name in refs.defined and target==refs.defined[s.name].addr):
                    raise ValueError("wrong FTOI call to "+s.name)
                result["calls"].append(here)
                if s.name==KICK: result["kicks"].append(here)
                if s.name==EFU: result["efu"].append(here)
            continue
        ref=s,add
        if kind in (275,311):
            if word==0xd503201f and kind==275 and rel.get(off+4)==(277,s,add):
                pages[ref]=None
            else:
                if (before^word)&0x9f00001f: raise ValueError("wrong FTOI page register")
                pages[ref]=address(word,here,True)
            continue
        if ref not in pages or kind not in (277,286,299,312): raise ValueError("unknown FTOI load")
        width={277:1,286:8,299:16,312:8}[kind]
        if pages[ref] is None:
            if kind!=277 or (before^word)&31: raise ValueError("wrong relaxed register")
            dest=address(word,here,False)
        else:
            if (before^word)&~0x3ffc00: raise ValueError("wrong FTOI load opcode or register")
            dest=pages[ref]+(word>>10&4095)*width
        if kind==312:
            if s.name!=VISITS or add: raise ValueError("unexpected counter")
            refs.at(".got",dest,8)
            refs.pointer(dest,VISITS,1025)
            result["slots"].append(here)
        else:
            data=obj.sections[s.section]
            if kind==277:
                if data.name not in (".rodata",".rodata.str1.1"): raise ValueError("wrong jump table")
                width=2
            elif data.name!=".rodata.cst"+str(width): raise ValueError("wrong FTOI constant type")
            if refs.at(".rodata",dest,width)!=obj.bytes(data)[add:add+width]:
                raise ValueError("changed FTOI constant or table")
            result["constants"].append(dest)
    if (sticky is None)!=(cold is None) or len(result["slots"])!=int(cold is not None):
        raise ValueError("missing sticky branch or counter")
    return result,sticky


def compare(native,obj,meta,standalone,sizes):
    elf=Elf(native)
    segment=executable(native)
    text=elf.section(".text")
    if not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"]: raise ValueError("invalid FTOI text")
    refs=references(elf,standalone)
    stubs=elf.plt()
    programs=meta["inputs"]["selected"]
    if refs.defined[VISITS].size!=8*len(programs): raise ValueError("wrong FTOI counters")
    symbols={s.name:s for s in obj.symbols(obj.section(".symtab")) if s.info&15==2}
    changed={}
    bodies={}
    asm=meta["disassembly"]
    for ident in programs:
        hot=f"_ZN10toca_fixed20vu1_{ident}ERN3ps27Vu0RegsEPh"
        cold=f"_ZN10toca_fixedL22vu1_{ident}_cERN3ps27Vu0RegsEPhRNS0_5vuops5VuDazERj"
        stock=hot.replace("10toca_fixed","10mobile_gen")
        changed[stock]=hot
        pc=refs.defined[hot].addr
        if (pc==refs.defined[stock].addr or refs.defined[hot].size!=symbols[hot].size or
                refs.defined[stock].size!=sizes[stock] or sizes[stock]!=asm["stock"][ident]["instructions"]*4):
            raise ValueError("unmatched stock or FTOI extent")
        bodies[ident],dest=body(refs,stubs,obj,symbols[hot],pc,symbols[cold])
        if standalone and dest!=refs.defined[cold].addr: raise ValueError("wrong FTOI sticky destination")
        bodies[ident+"_c"],_=body(refs,stubs,obj,symbols[cold],dest,None)
        for label,sym in ((ident,hot),(ident+"_c",cold)):
            row=bodies[label]
            expected=asm["fixed"][label]
            if (symbols[sym].size!=expected["instructions"]*4 or len(row["kicks"])!=expected["kick_sites"] or
                    len(row["calls"])!=expected["ops"]["bl"] or len(row["scaled"])!=expected["ftoi4"] or
                    len(row["plain"])!=expected["ftoi0"]+expected["other_fcvtzs"]):
                raise ValueError("unmatched conversion or branch counts "+label)
    if (len({v["pc"] for v in bodies.values()})!=len(bodies) or
            sum(len(v["efu"]) for v in bodies.values())!={"dtm":0,"osc":42}[meta["key"]]):
        raise ValueError("aliased FTOI functions or wrong timed EFU coverage")
    tables=dispatch(refs,obj,changed)
    return dict(segment=segment,bodies=bodies,tables=dict(stock=tables["stock"],fixed=tables["recip"]))


def linked(stage,game,digest,*,save=False):
    import toca_fixed_device as device
    key=device.leaf.KEYS[game]
    folder,lib,meta=device.build(stage,key)
    sizes=stock_sizes(stage/lib,meta)
    apk=archive(game,digest)
    if file_hash(apk)!=digest: raise ValueError("different FTOI pilot")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        dex=z.read("classes.dex")
    if (native.count(device.OBJECT[key].encode())!=1 or b"[toca-fixed]" not in native or
            b"[fixed-program]" not in native or any(tag in native for tag in
            (b"[toca-recip]",b"[toca-position]",b"[toca-normal]",b"[fixed-check]")) or
            b"tocaLeaf" not in dex or b"Invalid TOCA fixed arm" not in dex):
        raise ValueError("unmatched FTOI markers or selector")
    obj=Elf((folder/"leaf.o").read_bytes())
    report=dict(apk=digest,arm=device.ARM[key],files=meta["files"],native=hashlib.sha256(native).hexdigest(),
                differential=compare((folder/"check-leaf").read_bytes(),obj,meta,True,sizes),
                pilot=compare(native,obj,meta,False,sizes))
    if save: save_audit(apk.parent/"linked-fixed-v1.json",report)
    return report
