"""Summarize one local single-producer probe without copying raw player data."""
import argparse
import json
from pathlib import Path
import re

def analyze(log):
    entries=[]
    totals=[]
    for line in log.splitlines():
        if line.startswith("[arch-vu] "):
            match=re.fullmatch(r"\[arch-vu\] key=([0-9A-F]{16}) pc=([0-9A-F]{4}) calls=(\d+) cpu_ns=(\d+) kick_qwords=(\d+) kicks=(\d+)",line)
            if not match:
                raise ValueError("invalid entry")
            key,pc,calls,cpu,qwords,kicks=match.groups()
            entries.append(dict(key=key,pc=pc,calls=int(calls),cpu_ns=int(cpu),kick_bytes=16*int(qwords),kicks=int(kicks)))
        elif line.startswith("[arch-summary] "):
            totals.append({k:int(v) for k,v in (s.split("=") for s in line.split()[1:])})
    if len(totals)!=1:
        raise ValueError("one summary required")
    total=totals[0]
    n=total["end"]-total["start"]
    if n<=0 or n!=total["fields"] or len(entries)!=total["programs"] or not entries:
        raise ValueError("partial capture")
    if len(set((p["key"],p["pc"]) for p in entries))!=len(entries):
        raise ValueError("duplicate program entry")
    if not (0<=total["reused"]<=total["unique"]<=total["bulk"]<=total["unpack"] and
            total["reused"]<=total["repeated"]<=total["bulk"]):
        raise ValueError("invalid byte counts")
    def pct(a,b):
        return round(a*100/b,2) if b else None
    cpu=sum(p["cpu_ns"] for p in entries)
    out=sum(p["kick_bytes"] for p in entries)
    for p in entries:
        p["cpu_pct"]=pct(p["cpu_ns"],cpu)
        p["output_pct"]=pct(p["kick_bytes"],out)
    return dict(**total,
                repeated_bulk_pct=pct(total["repeated"],total["bulk"]),
                reused_unique_pct=pct(total["reused"],total["unique"]),
                repeat_of_all_pct=pct(total["repeated"],total["unpack"]),
                attributed_cpu_ms_per_field=round(cpu/n/1e6,3),
                output_kib_per_field=round(out/n/1024,2),
                entries=sorted(entries,key=lambda x:-x["cpu_ns"]))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    args=parser.parse_args()
    print(json.dumps(analyze(args.log.read_text(errors="replace")),indent=2))
