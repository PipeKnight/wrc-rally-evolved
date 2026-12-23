"""Reconcile single-producer VU1 diagnostics with independent 100-field counters."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct

from pilot_manifest import file_hash
from timing_report import report


IMAGE=struct.Struct("<QII16384s")


def inspect(lines,data,expected,game):
    images={}
    keys=set()
    for key,entry,size,code in IMAGE.iter_unpack(data):
        if size!=16384 or entry>=size or entry%8 or key in keys:
            raise ValueError("invalid or duplicate VU1 program")
        images[f"{key:016X}_{entry:04X}.bin"]=code
        keys.add(key)
    dispatch=defaultdict(Counter)
    missing=Counter()
    seen=set()
    for line in lines:
        field,pc,key,miss,chain,registered,bound,efu,timed,calls,wall,cpu=map(int,line.split())
        block=field//100*100
        if (block not in expected or not 0<=pc<16384 or pc%8 or not 0<=key<1<<64 or
                any(v not in (0,1) for v in (miss,chain,registered,bound,efu,timed)) or
                registered!=bound or bound==miss or timed!=int(efu and game=="toca3") or
                calls<=0 or wall<=0 or cpu<0 or (not miss and (cpu or block!=field))):
            raise ValueError(f"unverified VU1 decision: {line}")
        ident=(field,pc,key,miss,chain)
        if ident in seen: raise ValueError("duplicate VU1 counter")
        seen.add(ident)
        if miss: missing[block]+=calls
        reason="registered" if bound else "unregistered-chain" if chain else "unregistered-entry"
        row=dispatch[(key,pc,reason)]
        row.update(calls=calls,wall_ns=wall,interpreter_cpu_ns=cpu,chained=calls*chain,efu=calls*efu,timed_p=calls*timed)
    if (keys!={k for k,pc,reason in dispatch if reason!="registered"} or
            any(missing[block]!=n for block,n in expected.items())):
        raise ValueError(f"missing VU1 dispatch or code image: {missing} vs {expected}")
    programs=[dict(key=f"{k:016X}",entry=f"{pc:04X}",cause=reason,**v)
              for (k,pc,reason),v in sorted(dispatch.items(),key=lambda x:-x[1]["wall_ns"])]
    return programs,images


def audit(path):
    meta=json.loads((path/"run.json").read_text())
    game=meta["game"]
    first,end={"toca2":(8700,9700),"toca3":(5500,6200)}[game]
    if (meta["variant"] not in ("vu-probe","vu-clock") or meta["observed"]["vu_worker"] or
            (meta["route"]["start"],meta["route"]["limit"])!=(first,end)):
        raise ValueError("wrong VU1 controls")
    for name in ("vu-programs.txt","vu-missing.bin","vu-cases.bin"):
        if file_hash(path/name)!=meta["vu_probe"][name]: raise ValueError("VU1 trace hash mismatch")
    log=(path/"runtime-waits.txt").read_text(errors="replace").splitlines()
    receipt,=[line for line in log if line.startswith("[vu-probe] ")]
    totals={k:int(v) for k,v in (kv.split("=") for kv in receipt.split()[1:])}
    lines=(path/"timing.log").read_text().splitlines()
    blocks={f:report(lines,f,f+100)["vu1_interpreted"] for f in range(first,end,100)}
    programs,images=inspect((path/"vu-programs.txt").read_text().splitlines(),(path/"vu-missing.bin").read_bytes(),blocks,game)
    compiled=sum(v["calls"] for v in programs if v["cause"]=="registered")
    if totals!=dict(first=first,end=end,compiled=compiled,misses=sum(blocks.values()),images=len(images),invalid=0):
        raise ValueError("VU1 receipt differs")
    registered={(int(p["key"],16),int(p["entry"],16)):int(bool(p["timed_p"])) for p in programs if p["cause"]=="registered"}
    with (path/"vu-cases.bin").open("rb") as cases:
        magic,size,n,unique,lo,hi,calls,zero=struct.unpack("<8I",cases.read(32))
        if (magic!=0x31435556 or size not in (17012,17024) or n!=min(2048,compiled) or
                (unique,lo,hi,calls,zero)!=(len(registered),first,end,compiled,0)):
            raise ValueError("inconsistent VUC1 header")
        observed=set()
        for i in range(n+unique):
            payload=cases.read(size)
            key,f,pc,top,itop,efu,regs=struct.unpack_from("<Q6I",payload)
            if (not first<=f<end or registered.get((key,pc))!=efu or len(payload)!=size or
                    regs+16416!=size):
                raise ValueError("unverified dispatch case")
            if i>=n: observed.add((key,pc))
        if observed!=registered.keys() or cases.read(1): raise ValueError("incomplete VU1 coverage")
    folder=path/"vu-missing"
    folder.mkdir(exist_ok=True)
    for name,code in images.items():
        file=folder/name
        if file.exists() and file.read_bytes()!=code: raise ValueError("different saved program")
        if not file.exists(): file.write_bytes(code)
    if {p.name for p in folder.iterdir()}!=images.keys(): raise ValueError("unexpected program in diagnostic directory")
    data=dict(totals=totals,blocks=blocks,programs=programs,apk=meta["apk"],
              images={name:file_hash(folder/name) for name in images})
    (path/"vu-report.json").write_text(json.dumps(data,indent=2)+"\n")
    print("Diagnostic VU1",totals,blocks)
    for p in programs:
        if p["cause"]!="registered" or p["efu"]: print(p)
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    for path in parser.parse_args().run: audit(path)
