"""Compare stock producer samples by core group, clock and identical guest workload."""
import argparse
from collections import Counter
from pathlib import Path
from statistics import mean,median

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_series import load
from toca_demand import demand,totals
from toca_minute import Minute
from toca_policy import SOURCES,LOW,HIGH


POLICY={"toca2":"166c39ae38dd3b084943c4d49b81d15cff68c38781634db2c734a7775d4fcf76",
        "toca3":"0be1515b075dd4e9f376440e4960745d4eae6940b07945e54387cbd951de8434"}
METRICS=("main_ns","render_ns","wall_ns","xruns","pending")
WORK=("path1","queue_bytes","prims","entries","mobile","passes")


def samples(cpu,row):
    a,b=row["first"],row["end"]
    freq=[cpu[f][i] for f in (a,b) for i in (3,8)]
    speeds=[cpu[f][2] for f in range(a,b+1)]
    if (freq!=row["observed"] or any(c not in range(3,7) for c in speeds) or
            cpu[b][1]-cpu[a][1]!=row["main_ns"] or cpu[b][6]-cpu[a][6]!=row["render_ns"]):
        raise ValueError("unmatched policy observations")
    if row["khz"] is not None and (freq!=[row["khz"]]*4 or a%8 or b!=a+8):
        raise ValueError("mixed or partial clock interval")
    # Include the starting boundary. A change within one group still excludes
    # the range from the same-core comparison.
    return speeds[0] if len(set(speeds))==1 else None


def compare(groups,fields,first,end,kind):
    """Give each guest range a single vote, taking the median on each side first."""
    matches=[]
    counts=Counter()
    for group in groups:
        a,b=group[0]["first"],group[0]["end"]
        if any((r["first"],r["end"])!=(a,b) for r in group): raise ValueError("mixed ranges")
        if a<first or b>end or b!=a+8: continue
        if kind=="core":
            sides=[[r for r in group if r["khz"]==HIGH and r["core"] in cores]
                   for cores in ((3,4),(5,6))]
        elif kind=="frequency":
            sides=[[r for r in group if r["khz"]==khz] for khz in (LOW,HIGH)]
        else: raise ValueError("invalid cohort")
        counts.update(ranges=1,left=len(sides[0]),right=len(sides[1]))
        if not all(sides): continue
        work=totals(fields,a,b)
        def summarize(rows):
            return dict(runs=[r["name"] for r in rows],**{k:median(r[k] for r in rows) for k in METRICS})
        matches.append(dict(first=a,work={k:work[k] for k in WORK},
                            left=summarize(sides[0]),right=summarize(sides[1])))
    metrics={}
    if matches:
        for k in METRICS:
            divisor=8e6 if k.endswith("_ns") else 1
            left,right=([r[arm][k] for r in matches] for arm in ("left","right"))
            metrics[k.replace("_ns","_ms")]=dict(left=mean(left)/divisor,right=mean(right)/divisor,
                median_delta=median(a-b for a,b in zip(left,right))/divisor,
                left_above=sum(a>b for a,b in zip(left,right)),right_above=sum(a<b for a,b in zip(left,right)))
    return dict(first=first,end=end,samples=dict(counts),pairs=len(matches),metrics=metrics,
                work={k:sum(r["work"][k] for r in matches) for k in WORK},matches=matches)


def run(stage,game):
    from run_pilot import HERE,REPOS
    root=HERE.parents[1]/REPOS[game]/"local/android"
    proof=root/"stock-policy3-20261223-v1.json"
    if file_hash(proof)!=POLICY[game]: raise ValueError("different stock observations")
    data=load(proof)
    minute=Minute(game,stage)
    _,first,last,hz=minute.window
    fields,census=demand(stage,minute)
    if (census["host"]!=data["identity"]["host"] or data["identity"]["hz"]!=hz or
            (data["low_khz"],data["high_khz"])!=(LOW,HIGH)):
        raise ValueError("different guest clock or drive")
    inputs={}
    groups=[]
    for (name,digest),p in zip(SOURCES[game].items(),data["profiles"],strict=True):
        folder=root/("toca-"+name)
        source=folder/"backlog-v1.json"
        backlog=load(source)["profiles"][0]
        path=root/p["name"]
        cpu=path/"toca-cpu.txt"
        if (p["source"]!=digest or file_hash(source)!=digest or backlog["name"]!=path.name or
                file_hash(cpu)!=backlog["sources"][cpu.name] or
                file_hash(path/"rig-fields.txt")!=backlog["sources"]["rig-fields.txt"]):
            raise ValueError("different stock profile")
        inputs[path.name]=file_hash(cpu)
        readings={f:v for f,*v in (map(int,l.split()) for l in cpu.read_text().splitlines())}
        mobile={int(v[0]):int(v[5]) for v in map(str.split,(path/"rig-fields.txt").read_text().splitlines())}
        rows=[]
        cursor=first
        for r in p["slices"]:
            a,b=r["first"],r["end"]
            if a!=cursor or b<=a or mobile[b]-mobile[a]!=totals(fields,a,b)["mobile"]:
                raise ValueError("different interval or batch workload")
            rows.append(dict(r,core=samples(readings,r),name=path.name))
            cursor=b
        if cursor!=last: raise ValueError("missing final interval")
        groups.append(rows)
    ranges=list(zip(*groups,strict=True))
    windows=[]
    for w in data["windows"]:
        a,b=w["first"],w["end"]
        clock=compare(ranges,fields,a,b,"frequency")
        core=compare(ranges,fields,a,b,"core")
        if ([dict(first=r["first"],low={k:r["left"][k] for k in METRICS},
                  high={k:r["right"][k] for k in METRICS}) for r in clock["matches"]]!=w["matched"] or
                any(clock["metrics"][m+"_ms"][s]!=values[f+"_ms"] for m,values in w["summary"].items()
                    for s,f in (("left","low"),("right","high")))):
            raise ValueError("different matched frequency cohort")
        windows.append(dict(first=a,end=b,core=core,frequency=clock))
    target=root/"stock-cores-20261223-v1.json"
    save_audit(target,dict(diagnostic=True,game=game,policy=file_hash(proof),cpu=inputs,
        census={k:census[k] for k in ("host","raster","frontend","race")},core_groups=[[3,4],[5,6]],
        khz=[LOW,HIGH],windows=windows))
    print(target,file_hash(target))
    for w in windows:
        for key in ("core","frequency"):
            r=w[key]
            if not r["pairs"]: continue
            print(r["first"],r["end"],key,r["pairs"],round(r["work"]["path1"]/(8*r["pairs"]),1),
                  {m:(round(v["left"],4),round(v["right"],4),v["left_above"])
                   for m,v in r["metrics"].items()})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("games",nargs="+",choices=POLICY)
    args=p.parse_args()
    for game in args.games: run(args.stage,game)
