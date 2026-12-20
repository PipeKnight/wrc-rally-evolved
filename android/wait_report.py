"""Aggregate paced, fully contained GS wait windows by guest fields."""
from pathlib import Path
import re
import sys

def summarize(lines, start, end):
    prev=None
    totals={}
    fields=0
    windows=0
    for line in lines:
        if not line.startswith("[wait-stats] f"): continue
        row=re.match(r"\[wait-stats\] f(\d+) .*?refreshes.*?, ([\d.]+) ms/frame; emulation thread waits ([\d.]+) ms/frame \(present ([\d.]+) in [\d.]+ waits, download ([\d.]+) in ([\d.]+), .*?ring-full ([\d.]+)\)",line)
        if not row:
            prev=None
            continue
        stop=int(row[1])
        if prev is not None and stop<=prev: raise ValueError("out of order or mixed sessions")
        if prev is not None and prev>=start and stop<=end:
            weight=stop-prev
            fields+=weight
            windows+=1
            for key,raw in zip(("wall_ms","wait_ms","present_wait_ms","download_wait_ms","download_waits","ring_ms"),row.groups()[1:]):
                totals[key]=totals.get(key,0)+weight*float(raw)
        prev=stop
    if not fields: raise ValueError("no complete wait windows")
    return dict(fields=fields,windows=windows,**{k:round(v/fields,3) for k,v in totals.items()})

if __name__=="__main__":
    print(summarize(Path(sys.argv[1]).read_text(errors="replace").splitlines(),int(sys.argv[2]),int(sys.argv[3])))
