"""Screen direct strong-function binding against the measured Android sampling images."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_box_link import REGISTER,address,references
from toca_elf import Elf,signed
from toca_ram_link import registration
from toca_samples import MAPS,executable


SRC=Path(__file__).resolve().parent
FLAG="--Bsymbolic-non-weak-functions"
LLD="c4a7473d3b8a99a32335616838af2aa85c6333091abeab423be2a905ff5f288c"
# Native sampling images, followed by the independently attributed v1 PLT samples.
CONTROL={
    "toca2":("dtm","5eafd02c71111d55ae44d378dbc05c9e97bf83ab11ff9295c4bfaa32989cf476",
             "035801","63cf803207b9672b8e11ca3fd89dd9ade76d40f5263cdf0e761123fef42f0fc3"),
    "toca3":("osc","a0f4da861b397d62d2874f6510841337b4e6a1446e6140441cb2c02247d8b01c",
             "041244","daa5781d3c4b22138c4644b85e7a6ada0185c1dfaeb5b7a574a385d7d6183cfd"),
}


def tables(elf,key,bound):
    refs=references(elf,False)
    original=refs.pointer
    def pointer(slot,name,kind):
        symbol=refs.defined[name]
        if bound and symbol.info==18:
            tag,target,add=refs.rel[slot]
            if tag!=1027 or target.name or add!=symbol.addr:
                raise ValueError("wrong locally bound dispatch pointer")
        else: original(slot,name,kind)
    refs.pointer=pointer
    ee=registration(refs,key)
    pc=refs.defined["_Z18register_mobile_vuv"].addr
    a,b,c,j=struct.unpack("<4I",refs.at(".text",pc,16))
    if b&31 or c!=0x52800881: raise ValueError("wrong VU dispatch count")
    refs.branch(pc+12,j,REGISTER,False)
    if a==0xd503201f: base=address(b,pc+4,False)
    else:
        if a&31 or b&~0x3ffc00!=0x91000000: raise ValueError("wrong VU table address")
        base=address(a,pc,True)+(b>>10&4095)
    raw=refs.at(".data.rel.ro",base,68*24)
    if {p-base for p in refs.rel if base<=p<base+len(raw)}!=set(range(8,len(raw),24)):
        raise ValueError("wrong VU dispatch slots")
    for i,(ident,_,unit) in enumerate(struct.iter_unpack("<QQQ",raw)):
        if unit not in (0,1): raise ValueError("invalid VU unit")
        pointer(base+24*i+8,f"_ZN10mobile_gen20vu{unit}_{ident:016X}ERN3ps27Vu0RegsEPh",257)
    return dict(ee=ee["entries"],units=ee["units"],programs=68,vu=hashlib.sha256(raw).hexdigest())


def symbols(elf):
    entries=elf.symbols(elf.section(".dynsym"))
    names={s.name:s for s in entries}
    if len(names)!=len(entries): raise ValueError("ambiguous dynamic symbols")
    return names


def compare(stock,local):
    before,after=map(symbols,(stock,local))
    def signature(table):
        return {k:(s.info,s.other,s.size,bool(s.section)) for k,s in table.items()}
    if signature(before)!=signature(after): raise ValueError("different exported or imported ABI")
    stubs=stock.plt()
    retained=local.plt()
    direct={s.name for s in stubs.values() if s.section and s.info==18}
    keep={s.name for s in stubs.values()}-direct
    if (not direct or len(stubs)!=len(direct)+len(keep) or len(retained)!=len(keep) or
            {s.name for s in retained.values()}!=keep):
        raise ValueError("binding changed weak or imported PLT entries")
    # Check every original PLT branch in exported bodies, counting aliases only once.
    text=stock.section(".text")
    linked=local.section(".text")
    data=stock.bytes(text)
    new=local.bytes(linked)
    aliases={}
    calls=Counter()
    for name,s in before.items():
        if not s.section or s.info&15!=2 or not s.size: continue
        t=after[name]
        if (stock.sections[s.section]!=text or local.sections[t.section]!=linked or
                s.addr%4 or t.addr%4 or s.size%4):
            raise ValueError("misplaced function")
        if s.addr in aliases:
            if aliases[s.addr]!=(t.addr,t.size): raise ValueError("changed function alias")
            continue
        aliases[s.addr]=(t.addr,t.size)
        p,q=s.addr-text.addr,t.addr-linked.addr
        if not (0<=p<=len(data)-s.size and 0<=q<=len(new)-s.size): raise ValueError("invalid body")
        for i,(ins,) in enumerate(struct.iter_unpack("<I",data[p:p+s.size])):
            if ins&0x7c000000!=0x14000000: continue
            sym=stubs.get(s.addr+4*i+4*signed(ins&0x3ffffff,26))
            if sym is None: continue
            word,=struct.unpack_from("<I",new,q+4*i)
            dest=t.addr+4*i+4*signed(word&0x3ffffff,26)
            if (ins^word)>>26: raise ValueError("changed link or tail call")
            if sym.name in direct:
                if dest!=after[sym.name].addr: raise ValueError("wrong direct branch to "+sym.name)
                calls["direct"]+=1
            else:
                if dest not in retained or retained[dest].name!=sym.name:
                    raise ValueError("wrong retained PLT target")
                calls["weak" if sym.section else "import"]+=1
    if not all(calls[k] for k in ("direct","weak","import")): raise ValueError("incomplete branch coverage")
    return dict(bodies=len(aliases),branches=dict(calls),stubs=len(stubs),remaining=len(retained),
                weak=sum(bool(s.section) for s in retained.values()),
                cxx_runtime=sorted(k for k in direct if k.startswith("__cxa_"))),direct,keep


def coverage(game,direct,keep):
    _,_,stamp,digest=CONTROL[game]
    root=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"/("toca-samples-20261223-"+stamp)
    plt=root/"plt-v1.json"
    raw=root/"samples-v1.json"
    if file_hash(plt)!=digest: raise ValueError("changed PLT evidence")
    hist=json.loads(plt.read_bytes())
    if file_hash(raw)!=hist["sources"]["samples"]: raise ValueError("different CPU profile")
    totals=json.loads(raw.read_bytes())["totals"]
    result={}
    for thread,hits in hist["totals"].items():
        counts=Counter()
        for label,n in hits.items():
            origin,name=label.split("/",1)
            if name in direct and origin=="defined": kind="strong"
            elif name in keep: kind="weak" if origin=="defined" else "import"
            else: raise ValueError("unmatched sampled target")
            counts[kind]+=n
        if sum(counts.values())!=totals[thread]["unmapped"]: raise ValueError("lost PLT hits")
        result[thread]=dict(counts,delivered=sum(totals[thread].values()))
    return result


def screen(game,work):
    stage=Path.cwd()
    key,expected,_,profile=CONTROL[game]
    target=stage/"ordered-host"/(key+"-binding-v1.json")
    module=work/"packages"/game/"lib/arm64-v8a/libpilot.so"
    linker=stage/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin/ld.lld"
    if (not all(p.resolve(strict=True).is_relative_to(Path.home()) for p in (SRC,stage,work,target.parent,module,linker))
            or file_hash(linker)!=LLD or file_hash(module)!=expected or file_hash(work/"module.json")!=MAPS[game]):
        raise ValueError("different sampler, map or linker: "+file_hash(module)+" "+file_hash(work/"module.json"))
    stock=Elf(module.read_bytes())
    for name in ("module.json","symbols.nm.gz"):
        (work/name).rename(work/("stock-"+name))
    path=work/"link.sh"
    command=once(path.read_text(),",-soname",","+FLAG+",-soname")
    variant=work/"binding.sh"
    variant.write_text(command)
    subprocess.run(["bash",variant,game,"arm64-v8a"],check=True)
    local=Elf(module.read_bytes())
    changes,direct,keep=compare(stock,local)
    entries=tables(stock,key,False)
    if entries!=tables(local,key,True): raise ValueError("different EE or VU dispatch")
    result=dict(game=game,flag=FLAG,lld=LLD,stock=expected,local=file_hash(module),
                old=executable(stock.data),new=executable(local.data),dispatch=entries,**changes,
                profile=profile,hits=coverage(game,direct,keep),tool=file_hash(Path(__file__)))
    save_audit(target,result)
    print(target,file_hash(target),result)


if __name__=="__main__":
    screen(sys.argv[1],Path(sys.argv[2]))
