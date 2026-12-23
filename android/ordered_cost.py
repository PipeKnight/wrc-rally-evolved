"""Join native coverage estimates to serialized GPU timestamps in issue order."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
import re
import subprocess

from gs_series import ordered_receipt, receipt
from pass_report import summarize
from pilot_manifest import file_hash


def correlate(lines,rows,tick_ns):
    profile=summarize(lines)
    if (profile["first"],profile["last"])!=(8700,8707) or not math.isfinite(tick_ns) or tick_ns<=0:
        raise ValueError("wrong GSTrace window")
    draws=[]
    prev=(8699,-1)
    for line in lines:
        p=line.split()
        if len(p)<6 or p[2] not in ("upload","copy_read","copy_write","load_clut","display","raster","resolve","snapshot","decode"):
            raise ValueError("invalid dispatch")
        field,index,ns,x,y,*desc=map(int,p[:2]+p[3:])
        if (field,index) not in ((prev[0]+1,0),(prev[0],prev[1]+1)) or index>=2048 or min(x,y)<0:
            raise ValueError("missing or reordered dispatch")
        prev=(field,index)
        if abs(round(ns/tick_ns)*tick_ns-ns)>.501:
            raise ValueError("command time is not a calibrated GPU timestamp")
        if p[2]=="raster":
            draws.append([field,index,ns,x,y,*desc])
    profile.update(tick_ns=tick_ns,dispatches=len(lines))
    groups=defaultdict(Counter)
    commands=[]
    for draw,row in zip(draws,rows,strict=True):
        field,index,ns,x,y,prims,tiles,entries,snap,first,formats,flags,textured=draw
        if ([field,index,prims,tiles,entries,snap,first,formats,flags,textured]!=
                [row[k] for k in ("field","index","prims","tiles","entries","snapshot","first","formats","flags","tex_prims")]
                or x!=min(1024,tiles) or y!=(tiles+1023)//1024 or not 0<=textured<=prims):
            raise ValueError("batch descriptor mismatch")
        shape="mixed" if row["sprites"] and row["triangles"] else "tri" if row["triangles"] else "sprite"
        path="mobile" if row["mobile"] else "generic"
        label=f"{path}-{shape}-{'mip' if row['mip'] else 'base'}-{'snapshot' if snap else 'direct'}"
        row.update(ns=ns)
        commands.append(dict(group=label,**row))
        for group in (groups[label],groups["all"]):
            group["commands"]+=1
            group.update({k:v for k,v in row.items() if k not in ("field","index","mobile","mip","longest","first","formats","flags")})
            group["longest"]=max(group["longest"],row["longest"])
    if not commands or {r["field"] for r in commands}!=set(range(8700,8708)):
        raise ValueError("missing raster groups")
    for group in groups.values():
        group["ms_per_field"]=round(group["ns"]/8e6,5)
        if group["entries"]:
            group["coverage_percent"]=round(100*group["hits"]/(group["entries"]*64),3)
    return dict(profile=profile,groups=groups,commands=commands)


def report(path,program):
    m=json.loads((path/"run.json").read_text())
    log=(path/"gs-replay.txt").read_text(errors="replace")
    mode=m["ordered"]["counters"]["mode"]
    ref=path.parent/m["reference"]
    meta=json.loads((ref/"run.json").read_text())
    tick,=re.findall(r"^\[ordered-profile\] first=8700 end=8708 tick=([\d.eE+-]+)$",log,re.M)
    if (receipt(log,"verify")!=m["summary"] or m["ordered"]!=ordered_receipt(log,mode)
            or receipt((ref/"runtime-waits.txt").read_text(errors="replace"),"record")!=m["summary"]
            or m["stream"]!=meta["stream"] or m["observed"]["driver"]!=meta["observed"]["driver"]
            or m["profile"]["tick_ns"]!=float(tick) or m["game"]!="toca2" or m.get("timing")):
        raise ValueError("unverified profile")
    trace=path/"ordered-passes.txt"
    records=path/"ordered-passes.txt.bin"
    for p in (trace,records):
        if file_hash(p)!=m["profile"][p.name]: raise ValueError("profile hash mismatch")
    result=subprocess.check_output([program,records],text=True)
    rows=[{k:int(v) for k,v in r.items()} for r in csv.DictReader(result.splitlines(),delimiter=" ")]
    data=correlate(trace.read_text().splitlines(),rows,float(tick))
    data.update(apk=m["apk"],mode=mode,reference=m["reference"])
    (path/"ordered-cost.json").write_text(json.dumps(data,indent=2)+"\n")
    print(path.name,mode,data["profile"])
    for label,g in sorted(data["groups"].items(),key=lambda x:-x[1]["ns"]):
        print(label,{k:g[k] for k in ("ms_per_field","commands","prims","tiles","entries","hits","box_only","rounds","longest")})
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program",type=Path)
    parser.add_argument("profiles",type=Path,nargs="+")
    args=parser.parse_args()
    for p in args.profiles: report(p,args.program.resolve())
