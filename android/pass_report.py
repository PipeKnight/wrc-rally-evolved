"""Report synchronous Vulkan microprofile totals, never use these windows for live FPS."""
from pathlib import Path
import sys
from collections import Counter

def summarize(lines):
    ns=Counter()
    frames=set()
    zeros=0
    for line in lines:
        cols=line.split()
        if not cols: continue
        if len(cols)<6: raise ValueError("truncated GPU trace")
        field,idx,stage,time=cols[:4]
        elapsed=int(time)
        if elapsed<0: raise ValueError("negative time")
        if not elapsed: zeros+=1
        ns[stage]+=elapsed
        frames.add(int(field))
    if not sum(ns.values()) or len(frames)!=8 or max(frames)-min(frames)!=7:
        raise ValueError("need a complete eight-field capture with timestamps")
    return dict(first=min(frames),last=max(frames),zero_times=zeros,
                measured_ms_per_field=round(sum(ns.values())/len(frames)/1e6,3),
                stage_ms_per_field={name:round(t/len(frames)/1e6,4) for name,t in ns.most_common()})

if __name__=="__main__":
    path=Path(sys.argv[1])
    import re
    if not any(float(x)>0 for x in re.findall(r"gpu_tick_ns=([0-9.eE+-]+)",path.with_name("timing.log").read_text())):
        raise ValueError("uncalibrated GPU timestamps, repeat with an updated pilot")
    print(summarize(path.read_text().splitlines()))
