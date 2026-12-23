"""Summarize paced 100-field blocks. GPU timestamps cover sampled compute passes only."""
import argparse
import json
from pathlib import Path
import re
from statistics import mean

def report(lines, start, end, *, blocks=False):
    lines=list(lines)
    rows=[]
    pids=set()
    if start%100 or end%100 or end<=start:
        raise ValueError("use ordered, aligned field boundaries")
    for line in lines:
        match=re.search(r"\s(\d+)\s+\d+\s+I\s+PS2Pilot\s*: timing (.+)",line)
        if not match: continue
        row={k:float(v) for k,v in (item.split("=") for item in match[2].split())}
        if start<row["field"]<=end:
            rows.append(row)
            pids.add(match[1])
    if len(pids)!=1 or [r["field"] for r in rows]!=list(range(start+100,end+1,100)):
        raise ValueError("missing, duplicated or mixed timing blocks")
    if any(r["fast"] or r["wall_ms"]<=0 for r in rows): raise ValueError("unpaced or invalid interval")
    worker={}
    for line in lines:
        match=re.search(r"\s(\d+)\s+\d+\s+I\s+PS2Pilot\s*: render (.+)",line)
        if not match or match[1] not in pids: continue
        row={k:float(v) for k,v in (item.split("=") for item in match[2].split())}
        if row["field"] in worker and start<row["field"]<=end:
            raise ValueError("duplicate render timing block")
        worker[row["field"]]=row
    if worker:
        for row in rows:
            if row["field"] not in worker: raise ValueError("missing render timing block")
            row.update(worker[row["field"]])
    # Older builds saved unscaled Vulkan ticks. Do not silently call these nanoseconds.
    ticks={float(m[2]) for line in lines if (m:=re.search(r"\s(\d+)\s+\d+\s+I\s+PS2Pilot\s*: gpu_tick_ns=([\d.eE+-]+)",line)) and m[1] in pids}
    tick=next(iter(ticks)) if len(ticks)==1 else None
    valid=[r for r in rows if tick and tick>0 and r["samples"]>0 and r["timestamps"] and r["gpu_sample_ms"]>0]
    count=int(sum(r["samples"] for r in valid))
    def avg(key): return round(mean(r[key] for r in rows),3)
    result=dict(first=start,last=end,fields_per_s=round(1000/avg("wall_ms"),2),
                wall_ms=avg("wall_ms"),main_cpu_ms=avg("main_cpu_ms"),process_cpu_ms=avg("process_cpu_ms"),
                other_cpu_ms=avg("other_cpu_ms"),render_cpu_ms=avg("render_cpu_ms") if worker else None,worst_block_p95_ms=max(r["p95_ms"] for r in rows),
                worst_ms=max(r["max_ms"] for r in rows),vu1_interpreted=int(sum(r["vu1i_delta"] for r in rows)),
                gpu_tick_ns=tick,gpu_timestamp_supported=all(bool(r["timestamps"]) for r in rows),
                compute_passes=int(sum(r["passes"] for r in rows)),sampled_passes=count,
                gpu_sample_ms_per_pass=round(sum(r["gpu_sample_ms"]*r["samples"] for r in valid)/count,4) if count else None)
    if blocks:
        if any(not r["passes"].is_integer() or r["passes"]<0 for r in rows):
            raise ValueError("invalid compute pass count")
        result["pass_blocks"]=[int(r["passes"]) for r in rows]
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("first",type=int)
    parser.add_argument("last",type=int)
    args=parser.parse_args()
    print(json.dumps(report(args.log.read_text(encoding="utf-8-sig").splitlines(),args.first,args.last)))
