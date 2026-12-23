"""Resolve previously unmapped samples at verified PLT stubs, keeping external PCs separate."""
import argparse
from collections import Counter
from pathlib import Path
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_audit import SAMPLE_APKS
from sound_series import load
from toca_elf import Elf
from toca_hotspots import THREADS,WINDOWS
import toca_samples as samples
import toca_origins


def run(folder):
    state=load(folder/"series.json")
    audit=load(folder/"audit-v1.json")
    hits=load(folder/"samples-v1.json")
    sources={key:file_hash(folder/(key+"-v1.json")) for key in ("audit","samples","hotspots")}
    game=state["game"]
    first,last=WINDOWS[game][0]
    profile=audit["results"][-1]
    path=folder.parent/profile["name"]
    origins="origins" in state
    digest=toca_origins.APKS[game] if origins else SAMPLE_APKS[game]
    apk=folder.parent/"private-controls"/digest[:12]/(game+"-ordered.apk")
    sampler=toca_origins if origins else samples
    checked=sampler.module(apk,digest,sampler.MAPS[game])[:2]
    if (state["apk"]!=digest or not state["complete"] or state["runs"][-1]!=path.name or
            audit["series"]!=file_hash(folder/"series.json") or audit["diagnostic"]["samples"]!=sources["samples"] or
            load(folder/"hotspots-v1.json")["sources"]["samples"]!=sources["samples"] or
            hits["module"]!=sampler.MAPS[game] or profile["phase"]!="profile" or
            hits.get("period_ns")!=(toca_origins.PERIOD if origins else None) or
            file_hash(path/"run.json")!=hits["profile"] or profile["manifest"]!=hits["profile"] or
            hits["raw"]!=profile["minute"]["sources"]["runtime-waits.txt"]):
        raise ValueError("unmatched sampling evidence")
    raw=path/"runtime-waits.txt"
    if file_hash(raw)!=hits["raw"]: raise ValueError("different raw PC journal")
    with zipfile.ZipFile(apk) as z: elf=Elf(z.read("lib/arm64-v8a/libpilot.so"))
    plt=elf.plt()
    segment,table=checked
    if any(not segment["lo"]<=pc<pc+16<=segment["hi"] or pc%16 for pc in plt):
        raise ValueError("misplaced PLT")
    totals={k:Counter() for k in THREADS}
    blocks=[]
    observations=samples.observations(raw.read_text(errors="replace"),segment,first,last,hits["tids"],
                                      period=hits.get("period_ns",2317000))
    for (i,f,pcs,over),b in zip(observations,hits["blocks"],strict=True):
        thread=THREADS[i]
        labels=[samples.locate(pc,table) for pc in pcs]
        if ((thread,f,len(pcs),over)!=(b["thread"],b["first"],b["count"],b["overruns"]) or
                dict(Counter(labels))!=b["functions"]):
            raise ValueError("different sampling block")
        targets=Counter()
        for pc,label in zip(pcs,labels):
            sym=plt.get(pc&~15)
            if sym and label!="unmapped": raise ValueError("ambiguous attribution")
            if label!="unmapped": continue
            # A defined symbol may be interposed at load time. Label the
            # requested destination only, never the execution of the callee.
            tag="defined/" if sym and sym.section else "import/"
            targets[tag+sym.name if sym else "unknown"]+=1
        totals[thread].update(targets)
        blocks.append(dict(first=f,thread=thread,targets=dict(targets.most_common())))
    for name,c in totals.items():
        if sum(c.values())!=hits["totals"][name]["unmapped"]: raise ValueError("lost samples")
    target=folder/"plt-v1.json"
    save_audit(target,dict(sources=sources,apk=digest,segment=segment,stubs=len(plt),blocks=blocks,
                           totals={k:dict(v.most_common()) for k,v in totals.items()}))
    print(target,file_hash(target))
    for k,c in totals.items():
        print(k,Counter({tag:sum(n for name,n in c.items() if name.startswith(tag)) for tag in ("defined/","import/","unknown")}),
              c.most_common(4))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--series",nargs="+",type=Path,required=True)
    for folder in p.parse_args().series: run(folder.resolve())
