"""Bind TOCA thread-clock samples to executable bytes and field-aligned producer and render work."""
import argparse
from bisect import bisect_right
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import zipfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit


MAPS={"toca2":"fbee4f7e4dffacd8c61c316197851d711f029d7a148e4214471123ea17968430",
      "toca3":"e83afb59cae5f9bfcc2a8b2c0485c1ff197658786cb3c0d747a63e8d5aa1f869"}


def instrument(work):
    path=work/"game.cpp"
    code=once(path.read_text(),'#include "toca_cpu.hpp"','#include "toca_samples.hpp"')
    for i,(name,field) in enumerate((("producer","ps2::frames_run()"),("renderer","f"))):
        anchor=f"toca_cpu::sample(toca_cpu::{name},{field});"
        code=once(code,anchor,anchor+f"\n        toca_samples::boundary({i},{field});")
    anchor="    if(toca_sound::mode && stop){"
    code=once(code,anchor,'''    const bool samples_ok=!toca_sound::detail || toca_samples::finish();
'''+anchor)
    anchor="    if(probeEnv && !rig::finish())"
    path.write_text(once(code,anchor,'    if(!samples_ok) return "Incomplete TOCA samples";\n'+anchor))
    path=work/"link.sh"
    code=once(path.read_text(),",-s,-soname",",-soname")
    path.write_text(code+'''
python3 -B "$src/toca_samples.py" --symbols "$out/libpilot.so" "$tmp"
''')


def executable(data):
    if data[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",data,18)[0]!=183:
        raise ValueError("not a little-endian ARM64 ELF")
    start=struct.unpack_from("<Q",data,32)[0]
    stride,n=struct.unpack_from("<HH",data,54)
    if stride!=56: raise ValueError("invalid load headers")
    segments=[]
    for i in range(n):
        kind,flags,off,addr,_,size,*_=struct.unpack_from("<II6Q",data,start+i*stride)
        if kind==1 and flags&1:
            if not addr or not size or off+size>len(data): raise ValueError("invalid executable segment")
            segments.append(dict(lo=addr,hi=addr+size,sha256=hashlib.sha256(data[off:off+size]).hexdigest()))
    segment,=segments
    return segment


def symbols(module,work,*,source=None):
    if not all(p.resolve(strict=True).is_relative_to(Path.home()) for p in (work,module)):
        raise ValueError("non-native module")
    segment=executable(module.read_bytes())
    whole=file_hash(module)
    nm=subprocess.check_output(["llvm-nm","-n","-S","-C","--defined-only",module])
    index(nm.decode(),segment)
    table=work/"symbols.nm.gz"
    table.write_bytes(gzip.compress(nm,compresslevel=6,mtime=0))
    subprocess.run(["llvm-strip","--strip-all",module],check=True)
    if executable(module.read_bytes())!=segment: raise ValueError("stripping changed executable addresses or bytes")
    save_audit(work/"module.json",dict(native=file_hash(module),unstripped=whole,segment=segment,table=file_hash(table),
                                      source=source or file_hash(Path(__file__).with_suffix(".hpp"))))


def index(text,segment):
    entries={}
    for line in text.splitlines():
        cols=line.split(None,3)
        if len(cols)!=4 or cols[2] not in ("t","T","w","W"): continue
        start,size=map(lambda x:int(x,16),cols[:2])
        if not size: continue
        if not segment["lo"]<=start<start+size<=segment["hi"]: raise ValueError("symbol outside executable")
        # A linker can fold aliases. Preserve the ambiguity in the report.
        end,names=entries.setdefault(start,(start+size,set()))
        if end!=start+size: raise ValueError("conflicting function extent")
        names.add(cols[3])
    starts=sorted(entries)
    if not starts or any(entries[a][0]>b for a,b in zip(starts,starts[1:])):
        raise ValueError("missing or overlapping executable symbols")
    return starts,{a:(end," | ".join(sorted(names))) for a,(end,names) in entries.items()}


def locate(pc,table):
    if not pc: return "external"
    starts,entries=table
    i=bisect_right(starts,pc)-1
    if i<0: return "unmapped"
    end,name=entries[starts[i]]
    return name if pc<end else "unmapped"


def module(apk,digest,proof,*,source=None):
    root=apk.parent
    meta=root/"module.json"
    table=root/"symbols.nm.gz"
    if file_hash(meta)!=proof or file_hash(apk)!=digest: raise ValueError("different sampling APK or map")
    data=json.loads(meta.read_bytes())
    with zipfile.ZipFile(apk) as z: native=z.read("lib/arm64-v8a/libpilot.so")
    if (hashlib.sha256(native).hexdigest()!=data["native"] or executable(native)!=data["segment"] or
            file_hash(table)!=data["table"] or data["source"]!=(source or file_hash(Path(__file__).with_suffix(".hpp")))):
        raise ValueError("unmatched instruction map")
    return data["segment"],index(gzip.decompress(table.read_bytes()).decode(),data["segment"])


def observations(raw,segment,first,last,tids,*,period=2317000):
    lines=iter(l for l in raw.splitlines() if l.startswith("[pc-"))
    if (len(set(tids))!=2 or len(tids)!=2 or min(tids)<=0 or
            next(lines,None)!=f'[pc-module] {first} {last} {period} {segment["lo"]} {segment["hi"]}'):
        raise ValueError("wrong sampling range, clock or threads")
    for i,tid in enumerate(tids):
        total=0
        for a in range(first,last,100):
            tag,thread,owner,field,count,over=next(lines,"").split()
            n=int(count)
            total+=n
            if ((tag,thread,owner,field)!=("[pc-block]",str(i),str(tid),str(a)) or
                    n<50 or total>65536 or not 0<=int(over)<65536):
                raise ValueError("incomplete or misplaced CPU sample block")
            pcs=[]
            while len(pcs)<n:
                row=next(lines,"")
                if not re.fullmatch(r"\[pc-data\](?: [0-9a-f]{1,8}){"+str(min(n-len(pcs),32))+"}",row):
                    raise ValueError("wrong sample row length")
                pcs.extend(int(v,16) for v in row.split()[1:])
            if any(pc and (pc%4 or not segment["lo"]<=pc<segment["hi"]) for pc in pcs):
                raise ValueError("unaligned or foreign sample")
            yield i,a,pcs,int(over)
    if next(lines,None) is not None: raise ValueError("surplus CPU samples")


def report(path,result,minute,checked,*,period=2317000):
    segment,table=checked
    first,last=minute.window[1:3]
    text=(path/"timing.log").read_text()
    pid=json.loads((path/"sound-display.json").read_bytes())["pid"]
    tids=[]
    for label in ("timing","render"):
        marks=re.findall(rf"\s{pid}\s+(\d+) I PS2Pilot: {label} field=(\d+) ",text)
        race=[(int(t),int(f)) for t,f in marks if int(f)>first]
        tid,={t for t,f in race}
        if tid==pid or [f for t,f in race]!=list(range(first+100,last+1,100)):
            raise ValueError("wrong producer or renderer markers")
        tids.append(tid)
    journal=path/"runtime-waits.txt"
    raw=journal.read_text(errors="replace")
    blocks={b["first"]:b for b in result["minute"]["threads"]}
    counts=[Counter(),Counter()]
    summary=[]
    for i,a,pcs,over in observations(raw,segment,first,last,tids,period=period):
        thread=("main","render")[i]
        cpu=blocks[a][thread]["cpu_ms"]*100
        if abs(cpu-(len(pcs)+over)*(period/1e6))>max(25,cpu*.1):
            raise ValueError("sample coverage disagrees with thread clock")
        hits=Counter(locate(pc,table) for pc in pcs)
        counts[i].update(hits)
        summary.append(dict(thread=thread,first=a,cpu_ms=cpu,count=len(pcs),overruns=over,
                            functions=dict(hits.most_common())))
    return dict(raw=file_hash(journal),pid=pid,tids=tids,blocks=summary,
                totals={name:dict(c.most_common()) for name,c in zip(("main","render"),counts)})


def diagnosis(folder,results,minute,checked):
    """Keep signal-instrumented data out of entry and comparative timing gates."""
    if ([(r["phase"],r["cell"]) for r in results]!=[("oracle",2),("verify",3),("profile",3)] or
            minute.grid or any(r["worker"] for r in results)):
        raise ValueError("unmatched serial sampling plan")
    profile=results[-1]
    data=report(folder.parent/profile["name"],profile,minute,checked)
    if data["raw"]!=profile["minute"]["sources"]["runtime-waits.txt"]:
        raise ValueError("changed CPU sampling journal")
    proof=MAPS[minute.game]
    target=folder/"samples-v1.json"
    save_audit(target,dict(module=proof,profile=profile["manifest"],**data))
    return dict(module=proof,samples=file_hash(target),
                counts={name:sum(v.values()) for name,v in data["totals"].items()},
                overruns=sum(b["overruns"] for b in data["blocks"]))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--instrument",type=Path)
    mode.add_argument("--symbols",nargs=2,type=Path)
    args=p.parse_args()
    if args.instrument: instrument(args.instrument)
    else: symbols(*args.symbols)
