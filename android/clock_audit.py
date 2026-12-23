"""Reconcile cold World Tour runs without inferring RTC reads from boot time."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from pilot_manifest import file_hash
from rig_report import records
from timing_report import report
from vu_report import audit


def rtc_events(stats,epoch,exact):
    controls=[s for s in stats.splitlines() if s.startswith("[vu-clock]")]
    if controls!=[f"[vu-clock] epoch={epoch} exact={exact}"]:
        raise ValueError("unexpected clock/download setting")
    events=[]
    for line in stats.splitlines():
        if not line.startswith("[vu-rtc]"): continue
        match=re.fullmatch(r"\[vu-rtc\] field=(\d+) cycles=(\d+) returned=(\d+)",line)
        if not match: raise ValueError("invalid clock observation")
        f,c,v=map(int,match.groups())
        if (f>6200 or v!=epoch+c//294912000 or
                (events and (f<events[-1][0] or c<events[-1][1]))):
            raise ValueError("wrong or reordered RTC response")
        events.append([f,c,v])
    return events


def read(path):
    m,rows,_,_=records(path)
    if m["game"]!="toca3" or list(rows)!=list(range(1,6201)) or m["observed"]["state"] not in (None,"saved frame 5100"):
        raise ValueError("expected cold World Tour boot")
    wire=[(int(f),raw) for f,_,raw in map(str.split,(path/"rig-polls.txt").read_text().splitlines())]
    log=(path/"runtime-waits.txt").read_text(errors="replace")
    primitives,=map(int,re.findall(r"^\[gs\] (\d+) primitives drawn,",log,re.M))
    lines=(path/"timing.log").read_text().splitlines()
    blocks=[report(lines,f,f+100)["vu1_interpreted"] for f in range(5500,6200,100)]
    result=dict(name=path.name,apk=m["apk"],primitives=primitives,blocks=blocks,misses=sum(blocks))
    if m["variant"]=="vu-clock":
        args=m["command"]
        epoch,exact=(int(args[args.index(key)+1]) for key in ("vuClock","vuExact"))
        if epoch!=m["route"]["rtc"] or exact not in (0,1):
            raise ValueError("unexpected RTC options")
        events=rtc_events(log,epoch,exact)
        if not events or events!=m["rtc_reads"]: raise ValueError("missing or different RTC telemetry")
        downloads=Counter(re.findall(r"^\[gs\] download (.*?) \(frame \d+\)$",log,re.M))
        result.update(epoch=epoch,exact=exact,events=events,downloads=dict(downloads))
    if "vu_probe" in m:
        data=audit(path)
        fallback,=[v for v in data["programs"] if v["cause"]!="registered"]
        counts=Counter()
        for line in (path/"vu-programs.txt").read_text().splitlines():
            f,pc,key,miss,chain,*rest=map(int,line.split())
            if miss: counts[f]+=rest[4]
        if (fallback["key"]!="3AEB87CCF81C9054" or fallback["entry"]!="2888" or
                fallback["chained"]!=result["misses"] or fallback["efu"] or sum(counts.values())!=result["misses"]):
            raise ValueError("different interpreter cause")
        result.update(compiled=data["totals"]["compiled"],fallback=[fallback],images=data["images"],
                      miss_fields=dict(sorted(counts.items())),corpus=m["vu_probe"]["vu-cases.bin"])
    shots={f.name:file_hash(f) for f in path.glob("test-*.png")}
    return m,rows,wire,result,shots


def delta(a,b):
    ma,ra,wa,sa,ia=a
    mb,rb,wb,sb,ib=b
    for k in ("steps","start","limit","hz"):
        if ma["route"][k]!=mb["route"][k]: raise ValueError("different route")
    if (wa!=wb or len(wa)!=6126 or ma["inputs"]["staged_archives_sha256"]!=mb["inputs"]["staged_archives_sha256"]
            or dict(ma["observed"],state=None)!=dict(mb["observed"],state=None)):
        raise ValueError("different controller, program or device")
    cycles=[f for f in ra if ra[f][4]!=rb[f][4]]
    common=sorted(ia.keys() & ib.keys())
    d=dict(reference=sa["name"],cycle_deltas=len(cycles),first_cycle_delta=next(iter(cycles),None),
           primitive_delta=sb["primitives"]-sa["primitives"],
           block_deltas=[y-x for x,y in zip(sa["blocks"],sb["blocks"],strict=True)],
           common_images=len(common),changed_images=[n for n in common if ia[n]!=ib[n]])
    if all(any(rows[5100][6:10]) for rows in (ra,rb)):
        poses=[f for f in range(5100,6201) if ra[f][6:10]!=rb[f][6:10]]
        d.update(pose_deltas=len(poses),first_pose_delta=next(iter(poses),None))
    if "vu_probe" in ma and "vu_probe" in mb:
        d["same_corpus"]=ma["vu_probe"]["vu-cases.bin"]==mb["vu_probe"]["vu-cases.bin"]
        x,y=sa["miss_fields"],sb["miss_fields"]
        changed=sorted(f for f in x.keys()|y.keys() if x.get(f)!=y.get(f))
        d.update(changed_miss_fields=len(changed),first_changed_miss=next(iter(changed),None))
    return d


def compare(original,fixed,paths):
    a,b=read(original),read(fixed)
    if (a[0]["variant"]!="gs-stream" or a[3]["misses"]!=945 or b[0]["variant"]!="vu-probe"
            or b[3]["misses"]!=912 or b[0]["route"]["rtc"]!=1700000000):
        raise ValueError("expected original and repeated cold controls")
    result=dict(original=a[3],fixed=b[3],controls=delta(a,b),runs=[])
    runs=[read(p) for p in paths]
    if any(v[0]["variant"]!="vu-clock" for v in runs) or len({v[0]["apk"] for v in runs})!=1:
        raise ValueError("expected one clock-probe APK")
    keys={(v[3]["epoch"],v[3]["exact"]) for v in runs}
    if len(keys)!=4 or len({k[0] for k in keys})!=2:
        raise ValueError("incomplete RTC by download-policy matrix")
    result["observed_rtc"]=all(v[3]["events"] for v in runs)
    for i,v in enumerate(runs):
        if v[3]["images"]!=b[3]["images"]: raise ValueError("changed unregistered program")
        row=dict(v[3],original=delta(a,v),fixed=delta(b,v))
        row["single_switch"]=[delta(u,v) for u in runs[:i]
                              if any(u[3][k]==v[3][k] for k in ("epoch","exact"))]
        result["runs"].append(row)
        print(row["name"],row["epoch"],row["exact"],len(row["events"]),row["blocks"],
              row["original"]["cycle_deltas"],row["fixed"]["cycle_deltas"],row["single_switch"])
    print("Nonempty RTC observations in every arm:",result["observed_rtc"])
    (paths[-1]/"clock-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original",type=Path)
    parser.add_argument("fixed",type=Path)
    parser.add_argument("runs",type=Path,nargs=4)
    args=parser.parse_args()
    compare(args.original,args.fixed,args.runs)
