"""Join measured stock CPU intervals to exact VIF1, VU1, queue and physical raster work."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_series import load
from toca_bundle import PATTERNS
from toca_cores import POLICY,METRICS,WORK
from toca_demand import demand,totals
from toca_frontend import RECEIPTS
from toca_minute import Minute
from toca_patterns import field,coverage
from toca_policy import HIGH
from toca_role_device import HOST


def verify(stage,minute):
    root=stage/"ordered-host"
    key,role,*_=HOST[minute.game]
    folder=root/f"{key}-patterns-v1-60s"
    base=root/f"{key}-frontend-v1-60s/audit-v1.json"
    traffic=root/f"{key}-role-v2-60s/audit-v1.json"
    report=folder/"audit-v1.json"
    if (file_hash(report)!=PATTERNS[key] or file_hash(base)!=RECEIPTS[key] or file_hash(traffic)!=role):
        raise ValueError("unmatched command or DMA evidence")
    data=load(report)
    control=load(base)
    text=(folder/"patterns.txt").read_text()
    launch=load(folder/"launch.json")
    if (data["census"]!=RECEIPTS[key] or data["game"]!=minute.game or launch["minute"]!=minute.source or
            launch["inputs"][f"{key}-patterns-v1"]!=file_hash(root/f"{key}-patterns-v1") or
            any(launch[n]!=file_hash(Path(__file__).with_name("toca_patterns."+ext))
                for n,ext in (("generator","py"),("helper","hpp"))) or
            any(file_hash(folder/n)!=h for n,h in data["sources"].items()) or
            any(data["sources"][n]!=control["sources"][n] for n in
                ("geometry.txt","frontend.txt","rig-gif.bin","spu2.txt"))):
        raise ValueError("changed stock workload")
    checks=coverage((folder/"host.log").read_text(errors="replace"),control["blocks"],text)
    if (json.loads(json.dumps(checks))!=data["fast"] or any(
            x["first"]!=y["first"] or x["commands"]+x["payload"]!=y["words"]
            for x,y in zip(checks["blocks"],load(traffic)["fast"]["blocks"],strict=True))):
        raise ValueError("different command or DMA word counts")
    fields,proof=demand(stage,minute)
    seen=(l for l in text.splitlines() if l.startswith("F "))
    front=(l for l in (folder/"frontend.txt").read_text().splitlines() if l.startswith("F "))
    for (f,work),line,record in zip(fields.items(),seen,front,strict=True):
        stats,programs=field(line,f)
        i,starts,kicks=map(int,record.split()[1:])
        if i!=f+1 or kicks!=work["path1"] or not 0<starts<=sum(programs.values()):
            raise ValueError("wrong PATH1 or VU1 field")
        work.update(stats)
        work.update(starts=starts,dispatches=sum(programs.values()))
        work.update({"vu/"+k:n for k,n in programs.items()})
    for block in proof["blocks"]:
        a=block["first"]
        counts=totals(fields,a,a+100)
        if any(counts[k]!=v for k,v in block.items() if k!="first"):
            raise ValueError("different physical or dispatch counts")
    return fields,dict(patterns=PATTERNS[key],role=role,frontend=RECEIPTS[key],raster=proof["raster"])


def join(fields,profiles,hz):
    result=[]
    for rows in zip(*(p["slices"] for p in profiles),strict=True):
        a,b=rows[0]["first"],rows[0]["end"]
        if any((r["first"],r["end"])!=(a,b) for r in rows): raise ValueError("shifted workloads")
        measured={p["name"]:{k:r[k] for k in METRICS} for r,p in zip(rows,profiles) if r["khz"]==HIGH}
        if not measured: continue
        if a%8 or b-a!=8 or any(r["observed"]!=[HIGH]*4 for r in rows if r["khz"]==HIGH):
            raise ValueError("mixed frequencies or partial work")
        costs={k:median(r[k] for r in measured.values()) for k in METRICS}
        work=totals(fields,a,b)
        result.append(dict(first=a,end=b,runs=measured,median=costs,over=costs["main_ns"]*hz>8*10**9,
                           work={k:v for k,v in work.items() if k.startswith("vu/") or k in
                                 (*WORK,"commands","payload","starts","dispatches","unpacks","paired","paired_v4")}))
    return result


def summarize(rows,window,hz):
    a,b=window["first"],window["end"]
    chosen=[r for r in rows if a<=r["first"]<r["end"]<=b]
    raw=Counter()
    for row in chosen:
        for sample in row["runs"].values():
            raw.update({k:v for k,v in sample.items() if k!="pending"})
            raw.update(main_over=sample["main_ns"]*hz>8*10**9,render_over=sample["render_ns"]*hz>8*10**9)
    if dict(raw)!=window["high"]: raise ValueError("different policy3 cohort")
    def price(items):
        work=Counter()
        for r in items: work.update(r["work"])
        return dict(ranges=len(items),work=dict(work),**{k:sum(r["median"][k] for r in items) for k in METRICS})
    return dict(first=a,end=b,all=price(chosen),over=price([r for r in chosen if r["over"]]),
                within=price([r for r in chosen if not r["over"]]))


def run(stage,game):
    from run_pilot import HERE,REPOS
    root=HERE.parents[1]/REPOS[game]/"local/android"
    source=root/"stock-policy3-20261223-v1.json"
    if file_hash(source)!=POLICY[game]: raise ValueError("different CPU interval source")
    policy=load(source)
    minute=Minute(game,stage)
    hz=minute.window[3]
    if policy["identity"]["host"]!=minute.source or policy["identity"]["hz"]!=hz:
        raise ValueError("different guest drive")
    fields,inputs=verify(stage,minute)
    rows=join(fields,policy["profiles"],hz)
    windows=[summarize(rows,w,hz) for w in policy["windows"]]
    target=root/"stock-work-20261223-v1.json"
    save_audit(target,dict(diagnostic=True,game=game,host=minute.source,policy=POLICY[game],sources=inputs,
                           khz=HIGH,windows=windows,intervals=rows))
    print(target,file_hash(target))
    for w in windows:
        for kind in (("all","over","within") if w is windows[0] else ("all",)):
            r=w[kind]
            count=r["ranges"]*8
            if not count: continue
            print(w["first"],w["end"],kind,r["ranges"],w["over"]["ranges"],round(r["main_ns"]/count/1e6,3),
                  {k:round(r["work"][k]/count) for k in ("starts","unpacks","paired_v4","path1","prims")},
                  [(k[:7],round(v/count)) for k,v in Counter({
                      k:v for k,v in r["work"].items() if k.startswith("vu/")}).most_common(3)])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("games",nargs="+",choices=POLICY)
    args=p.parse_args()
    for game in args.games: run(args.stage,game)
