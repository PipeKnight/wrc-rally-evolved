"""Identify the Vulkan batches worth optimizing from calibrated, serialized mobile probes."""
from pathlib import Path
import re
from collections import Counter
import sys
from pass_report import summarize

def groups(lines):
    lines=list(lines)
    base=summarize(lines)
    totals=Counter()
    prims=Counter()
    for line in lines:
        fields=line.split()
        if not fields or fields[2]!="raster": continue
        if len(fields)!=14: raise ValueError("unrecognized raster record")
        n,tiles,entries,snap,first,formats,flags,textured=map(int,fields[6:])
        if not (0<=textured<=n): raise ValueError("invalid number of textured shapes")
        category="snapshot" if snap else "scene" if n>=256 and tiles>=512 else "other"
        key=(category,first & 255,formats & 255,(formats >> 16)&255,flags)
        totals[key]+=int(fields[3])
        prims[key]+=n
    return base,[(key,round(ns/8e6,4),round(prims[key]/8,1)) for key,ns in totals.most_common()]

if __name__=="__main__":
    path=Path(sys.argv[1])
    log=path.with_name("timing.log").read_text()
    if not any(float(x)>0 for x in re.findall(r"gpu_tick_ns=([0-9.eE+-]+)",log)):
        raise ValueError("uncalibrated GPU timestamps")
    base,rows=groups(path.read_text().splitlines())
    print(base)
    print("class first-kind fb z first-flags ms/field shapes/field")
    for key,ms,n in rows[:15]:
        print(*key,ms,n)
