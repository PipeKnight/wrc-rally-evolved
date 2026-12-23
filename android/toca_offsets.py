"""Reconcile the original delivered Android PCs with exact ELF words and nearby instructions."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_audit import SAMPLE_APKS
from toca_binding import CONTROL
from toca_elf import Elf
from toca_hotspots import THREADS,WINDOWS
from toca_leaf_arm import BUILD,NDK,SRC
from toca_recip import selection
import toca_samples as samples


OBJDUMP="fd144b408c510b12cd5a6d7c93b0ec35ac33de2e26e17d5db1d1223adbffed04"
COMMON=("ps2::gs::queue::Ring::publish(","ps2::ld32(","ps2::vif::(anonymous namespace)::execute(",
        "ps2::vif::(anonymous namespace)::run(")


def blocks(raw,segment,table,stubs,hits,plt,window):
    observed=samples.observations(raw,segment,*window,hits["tids"])
    totals={k:Counter() for k in THREADS}
    hist={k:[] for k in THREADS}
    for (i,f,pcs,over),b,p in zip(observed,hits["blocks"],plt["blocks"],strict=True):
        thread=THREADS[i]
        names=Counter()
        targets=Counter()
        for pc in pcs:
            name=samples.locate(pc,table)
            names[name]+=1
            stub=stubs.get(pc&~15)
            if bool(stub)!=(name=="unmapped"): raise ValueError("unaccounted text or PLT sample")
            if stub: targets[("defined/" if stub.section else "import/")+stub.name]+=1
        if ((thread,f,len(pcs),over)!=(b["thread"],b["first"],b["count"],b["overruns"]) or
                dict(names)!=b["functions"] or p!=dict(thread=thread,first=f,targets=dict(targets))):
            raise ValueError("different field attribution")
        totals[thread].update(names)
        hist[thread].append((f,Counter(pcs)))
    if {k:dict(c) for k,c in totals.items()}!=hits["totals"]: raise ValueError("lost CPU samples")
    return hist


def decode(module,text,section,first,end):
    if not section.addr<=first<end<=section.addr+section.size or first%4 or end%4:
        raise ValueError("bad function extent")
    dump=subprocess.check_output([NDK/"llvm-objdump","-d",f"--start-address={first}",f"--stop-address={end}",module],
                                 text=True)
    result={}
    for match in re.finditer(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(.+)$",dump,re.M):
        addr,word,ins=match.groups()
        pc=int(addr,16)
        if pc in result or not first<=pc<end or int(word,16)!=struct.unpack_from("<I",text,pc-section.addr)[0]:
            raise ValueError("unmatched instruction address or bytes")
        result[pc]=[word," ".join(ins.partition(" <")[0].split())]
    if list(result)!=list(range(first,end,4)): raise ValueError("incomplete disassembly")
    return result


def run(game):
    key,expected,stamp,proof=CONTROL[game]
    root=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"
    folder=root/("toca-samples-20261223-"+stamp)
    digest=SAMPLE_APKS[game]
    apk=root/"private-controls"/digest[:12]/(game+"-ordered.apk")
    for p in (SRC,BUILD,folder,apk,NDK/"llvm-objdump"):
        if not p.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if file_hash(NDK/"llvm-objdump")!=OBJDUMP or file_hash(folder/"plt-v1.json")!=proof:
        raise ValueError("different disassembler or profile")
    plt=json.loads((folder/"plt-v1.json").read_bytes())
    state=json.loads((folder/"series.json").read_bytes())
    audit=json.loads((folder/"audit-v1.json").read_bytes())
    hits=json.loads((folder/"samples-v1.json").read_bytes())
    path=root/state["runs"][-1]
    profile=audit["results"][-1]
    raw=path/"runtime-waits.txt"
    segment,table=samples.module(apk,digest,samples.MAPS[game])
    if (any(file_hash(folder/(k+"-v1.json"))!=v for k,v in plt["sources"].items()) or
            not state["complete"] or state["game"]!=game or state["apk"]!=digest or plt["apk"]!=digest or
            file_hash(folder/"series.json")!=audit["series"] or profile["phase"]!="profile" or
            profile["name"]!=path.name or profile["manifest"]!=hits["profile"] or
            file_hash(path/"run.json")!=hits["profile"] or file_hash(raw)!=hits["raw"] or
            profile["minute"]["sources"]["runtime-waits.txt"]!=hits["raw"] or
            hits["module"]!=samples.MAPS[game] or segment!=plt["segment"]):
        raise ValueError("changed sampling inputs")
    with zipfile.ZipFile(apk) as z: elf=Elf(z.read("lib/arm64-v8a/libpilot.so"))
    if hashlib.sha256(elf.data).hexdigest()!=expected: raise ValueError("wrong sampled ELF")
    hist=blocks(raw.read_text(errors="replace"),segment,table,elf.plt(),hits,plt,WINDOWS[game][0])
    section=elf.section(".text")
    text=elf.bytes(section)
    programs=selection(key)
    labels=list(COMMON)+["mobile_gen::vu1_"+k+"(" for k in programs["selected"]]
    if key=="osc": labels.append("mobile_gen::vu0_3C0FD9FAC95B8BE1(")
    functions={}
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        module=Path(tmp)/"pilot.so"
        module.write_bytes(elf.data)
        for label in labels:
            (a,end,name),=[(a,end,n) for a,(end,n) in table[1].items() if n.startswith(label) and " | " not in n]
            code=decode(module,text,section,a,end)
            # Context is descriptive. Sampling skid and data dependencies can
            # move the observed PC away from the work that delayed retirement.
            counts=Counter({pc:sum(c[pc] for _,c in hist["main"]) for pc in code})
            if sum(counts.values())!=hits["totals"]["main"][name]: raise ValueError("lost instruction samples")
            top=[]
            for pc,n in counts.most_common(8):
                if not n: break
                neighbors={hex(q-a):code[q] for q in range(pc-12,pc+12,4) if q in code}
                top.append(dict(offset=hex(pc-a),hits=n,blocks=[c[pc] for _,c in hist["main"]],context=neighbors))
            functions[name]=dict(start=a,end=end,hits=sum(counts.values()),top=top,
                                 histogram={hex(pc-a):n for pc,n in counts.items() if n})
            print(label,functions[name]["hits"],[(t["offset"],t["hits"],t["context"][t["offset"]][1]) for t in top[:3]])
    result=dict(game=game,apk=digest,native=expected,plt=proof,raw=hits["raw"],samples=plt["sources"]["samples"],
                objdump=OBJDUMP,tool=file_hash(Path(__file__)),functions=functions,programs=programs,
                first=[f for f,_ in hist["main"]],blocks=len(hits["blocks"]),
                delivered={k:sum(v.values()) for k,v in hits["totals"].items()},
                overruns={k:sum(b["overruns"] for b in hits["blocks"] if b["thread"]==k) for k in THREADS})
    receipt=BUILD/(key+"-offsets-v1.json")
    save_audit(receipt,result)
    print(receipt,file_hash(receipt))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("games",nargs="+",choices=CONTROL)
    for game in p.parse_args().games: run(game)
