"""Second sampling pass: classify external hits and test LR-4 against the exact APK's instructions."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re
import struct
import zipfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_elf import Elf,signed
import toca_samples as samples


SRC=Path(__file__).resolve().parent
PERIOD=5167000
APKS={"toca2":"c7ef9ecfe0e14afe52e799b90a8521ba6606fa43be0042a108767d7cea704f3f",
      "toca3":"4fa73334b6fb30fb7c0d7a7a806b5a070b6bb67e4a361766855bd90a45e8bfa2"}
MAPS={"toca2":"02e5f03d162e5c9d6bfc7a7322fc46c2a131624753ec1f0c7ba86b3194d1e4a8",
      "toca3":"3c20e9adf4812d05354634fd8efed43199340a7b790d2fad461cf4926c98e208"}


def adapter():
    path=SRC/"toca_samples.hpp"
    if file_hash(path)!="e074fa57cd9ddbceb1bae5eaa0094bbbd81c9003e9f6975ed3aa0edd2871a0eb":
        raise ValueError("different base sampler")
    code=once(path.read_text(),"period=2317000",f"period={PERIOD}")
    code=once(code,"    Atomic pc[capacity]{};","    Atomic pc[capacity]{};\n    toca_origins::Outside ext[capacity]{};")
    code=once(code,"    d.overruns.fetch_add",'''    if(offset<lo || offset>=hi){
        const auto& m=static_cast<ucontext_t*>(raw)->uc_mcontext;
        d.ext[i].capture(m.pc,m.regs[30],base,lo,hi);
    }
    d.overruns.fetch_add''')
    code=once(code,"inline bool install(){","inline bool install(){\n    if(!toca_origins::before.take()) return false;")
    code=once(code,"inline bool finish(){","inline bool finish(){\n    if(!toca_origins::after.take()) return false;")
    anchor="        unsigned pos=0,missed=0;"
    code=once(code,anchor,'''        for(unsigned j=0;j<d.n.load();++j)
            if(!d.pc[j].load() && !toca_origins::emit(d.ext[j],i,j)) return false;
'''+anchor)
    return '#include "toca_origins.hpp"\n'+code


def source():
    return hashlib.sha256(adapter().encode()+(SRC/"toca_origins.hpp").read_bytes()).hexdigest()


def instrument(work):
    samples.instrument(work)
    (work/"origin_probe.hpp").write_text(adapter())
    path=work/"game.cpp"
    path.write_text(once(path.read_text(),'"toca_samples.hpp"','"origin_probe.hpp"'))
    path=work/"link.sh"
    path.write_text(once(path.read_text(),"toca_samples.py","toca_origins.py"))


def module(apk,digest,proof):
    if (digest,proof) not in [(APKS[k],MAPS[k]) for k in APKS]:
        raise ValueError("unrecognized external sampling build")
    segment,table=samples.module(apk,digest,proof,source=source())
    with zipfile.ZipFile(apk) as z: elf=Elf(z.read("lib/arm64-v8a/libpilot.so"))
    text=elf.section(".text")
    plt=elf.plt()
    if (not text.flags&4 or not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"] or
            any(not segment["lo"]<=pc<pc+16<=segment["hi"] for pc in plt) or
            b"[outside] " not in elf.data or b"dl_iterate_phdr\0" not in elf.data):
        raise ValueError("unmatched external sampling code")
    return segment,table,text.addr,elf.bytes(text),plt


def labels(key):
    text=(SRC/"toca_origins.hpp").read_text()
    body=text.split("char* "+key+"[]={",1)[1].split("};",1)[0]
    return set(re.findall(r'"([^"]+)"',body))|{"-"}


def instruction(site,checked):
    """A link register can be stale. Label the instruction; do not infer a stack frame."""
    segment,table,addr,code,plt=checked
    if not site: return "-","unknown"
    if site%4 or not segment["lo"]<=site<segment["hi"]: raise ValueError("foreign link register")
    if not addr<=site<=addr+len(code)-4: return "-","outside-text"
    op,=struct.unpack_from("<I",code,site-addr)
    if op&0xfc000000==0x94000000:
        target=site+4*signed(op&0x3ffffff,26)
        sym=plt.get(target)
        if sym: label=("defined/" if sym.section else "import/")+sym.name
        else: label="direct/"+samples.locate(target,table)
    elif op&0xfffffc1f==0xd63f0000: label="indirect"
    else: return "-","not-call"
    return samples.locate(site,table),label


def outside(raw,checked,first,last,data):
    libraries,exports=labels("libraries"),labels("exports")
    lines=iter(s for s in raw.splitlines() if s.startswith("[outside"))
    rows=samples.observations(raw,checked[0],first,last,data["tids"],period=PERIOD)
    positions=[0,0]
    blocks=[]
    counts={t:Counter() for t in ("main","render")}
    sites={}
    for (i,f,pcs,missed),block in zip(rows,data["blocks"],strict=True):
        name=("main","render")[i]
        if ((name,f,len(pcs),missed)!=(block["thread"],block["first"],block["count"],block["overruns"]) or
                dict(Counter(samples.locate(pc,checked[1]) for pc in pcs))!=block["functions"]):
            raise ValueError("different sample block")
        hit=Counter()
        for j,pc in enumerate(pcs,positions[i]):
            if pc: continue
            tag,thread,index,lib,sym,offset=next(lines,"").split()
            if ((tag,thread,index)!=("[outside]",str(i),str(j)) or
                    lib not in libraries or sym not in exports or lib=="-" and sym!="-" or
                    not re.fullmatch("[0-9a-f]{1,8}",offset)):
                raise ValueError("foreign or reordered external hit")
            site=int(offset,16)
            if site not in sites: sites[site]=instruction(site,checked)
            caller,requested=sites[site]
            hit[(lib,sym,caller,requested)]+=1
        positions[i]+=len(pcs)
        counts[name].update(hit)
        blocks.append(dict(thread=name,first=f,external=sum(hit.values()),
                           hits=[[*k,v] for k,v in hit.most_common()]))
    if next(lines,None) is not None or any(sum(c.values())!=data["totals"][k].get("external",0)
                                           for k,c in counts.items()):
        raise ValueError("unaccounted external samples")
    return dict(blocks=blocks,totals={k:[[*row,v] for row,v in c.most_common()] for k,c in counts.items()})


def diagnosis(folder,results,minute,checked):
    if ([(r["phase"],r["cell"]) for r in results]!=[("oracle",2),("verify",3),("profile",3)] or
            minute.grid or any(r["worker"] for r in results)):
        raise ValueError("unmatched origins plan")
    profile=results[-1]
    path=folder.parent/profile["name"]
    data=samples.report(path,profile,minute,checked[:2],period=PERIOD)
    journal=path/"runtime-waits.txt"
    raw=journal.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=data["raw"] or data["raw"]!=profile["minute"]["sources"]["runtime-waits.txt"]:
        raise ValueError("changed external sampling journal")
    extra=outside(raw.decode(errors="replace"),checked,*minute.window[1:3],data)
    proof=MAPS[minute.game]
    target=folder/"samples-v1.json"
    detail=folder/"origins-v1.json"
    save_audit(target,dict(module=proof,profile=profile["manifest"],period_ns=PERIOD,**data))
    save_audit(detail,dict(samples=file_hash(target),module=proof,**extra))
    return dict(module=proof,samples=file_hash(target),origins=file_hash(detail),
                counts={name:sum(v.values()) for name,v in data["totals"].items()},
                overruns=sum(b["overruns"] for b in data["blocks"]))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--instrument",type=Path)
    mode.add_argument("--symbols",nargs=2,type=Path)
    args=p.parse_args()
    if args.instrument: instrument(args.instrument)
    else:
        if (args.symbols[1]/"origin_probe.hpp").read_text()!=adapter(): raise ValueError("changed sampling probe")
        samples.symbols(*args.symbols,source=source())
