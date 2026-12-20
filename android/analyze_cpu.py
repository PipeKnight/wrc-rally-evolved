"""Aggregate offsets from a private pilot against its matching, local symbol table."""
from pathlib import Path
import sys
import re
import collections
import bisect

def aggregate(samples, table):
    locations=[]
    names=[]
    for line in table:
        cols=line.split()
        if len(cols)<4 or cols[2] not in ("t","T","w","W"): continue
        if not int(cols[1],16): continue
        locations.append(int(cols[0],16))
        names.append((int(cols[1],16),cols[3]))
    if not locations or locations!=sorted(locations): raise ValueError("unsorted or missing symbols")
    counts=[collections.Counter(),collections.Counter()]
    for m in re.finditer(r"^\[sample-([01])\]((?: [0-9a-f]+)+)\s*$",samples,flags=re.M):
        for addr in m[2].split():
            pc=int(addr,16)
            i=bisect.bisect_right(locations,pc)-1
            label="external" if not pc else "unknown"
            if i>=0 and pc-locations[i]<names[i][0]: label=names[i][1]
            counts[int(m[1])][label]+=1
    return counts

if __name__=="__main__":
    with open(sys.argv[2],errors="replace") as f:
        counters=aggregate(Path(sys.argv[1]).read_text(errors="replace"),f)
    for name,c in zip(("main","render"),counters):
        total=sum(c.values())
        if not total: raise ValueError("no samples")
        print(name,total)
        for k,n in c.most_common(24):
            print("%5.2f"%(n*100/total), k[:90])
