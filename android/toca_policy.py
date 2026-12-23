"""Match the same eight fields across stock profiles at different sampled policy3 clocks."""
import argparse
from collections import Counter
from pathlib import Path
from statistics import mean,median

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_audit import Sample
from sound_series import load
from toca_backlog import partition
from toca_hotspots import WINDOWS
from toca_latency import evidence,observe,summarize
from toca_supply import profile


# Frozen before any live cleanup decision. These are control profiles, including
# the verified prefixes of three interrupted series, never clean paired runs.
SOURCES={
    "toca2":{
        "entry-20261223-011249":"467730d71c836820b503ca653285d03fd2777c64ef69a92805c60c026de64a42",
        "group-20261223-060831":"1de0adf5d2cc02aab8f99369f5ceb09001fa0ce8d0263b2acfedeaf4cae0a2be",
        "hint-20261223-063633":"1ca4f87df464749da9e6ec41b73a30ac379ddef550fcf62623b182fc74382246",
        "leaf-20261223-043026":"e7fc1c0a28d66fd70e2f58048bcddeccbb935cea5c22773edad868634bab20ab",
        "stream-20261223-030751":"06eeb76d02c24820d6c782dd1b2c67e3c85d25620496cea79e6ef1f7347c21e3"},
    "toca3":{
        "entry-20261223-024219":"1d012a88eecb9d7d784988752d710a23be7aced0a387e4ba3caff3d668d65ddf",
        "hint-20261223-072016":"9b49077fe45d5145a2cdee08ce16290da8d1b2533eb87ba00b0f58f4906782b0",
        "leaf-20261223-045942":"ed3152189afc6ca454a34ee80c338d1299f454c5599f8b27d3779a680e741f50"}}
LOW,HIGH=1286400,1920000


class OutsidePolicy(ValueError):
    """A valid profile may include cores which do not run at the sampled policy3 clock."""


def slices(first,last,cpu,rows,audio,latency):
    """Keep both partial edges. Four endpoint observations are not continuous residency."""
    bounds=sorted({first,last,*range((first+7)//8*8,last,8)})
    result=[]
    for a,b in zip(bounds,bounds[1:]):
        tags=[cpu[f][i] for f in (a,b) for i in (3,8)]
        cores=[cpu[f][i] for f in range(a,b+1) for i in (2,7)]
        if any(c not in range(3,7) for c in cores):
            raise OutsidePolicy(f"outside policy3 at [{a},{b}): {sorted(set(cores))}")
        known=b-a==8 and len(set(tags))==1 and tags[0]>0
        x=audio[b]-audio[a]
        main=cpu[b][1]-cpu[a][1]
        render=cpu[b][6]-cpu[a][6]
        wall=rows[b][1]-rows[a][1]
        if x<0 or min(main,render,wall)<=0: raise ValueError("non-monotone clock")
        result.append(dict(first=a,end=b,khz=tags[0] if known else None,observed=tags,
            main_ns=main,render_ns=render,wall_ns=wall,xruns=x,
            pending=sum(latency[f]["parts"]["prior_call"]>0 for f in range(a,b))))
    return result


def control(game,folder,digest):
    path=folder/"backlog-v1.json"
    if file_hash(path)!=digest: raise ValueError("different request audit")
    backlog=load(path)
    state,hashes,pairs=evidence(folder)
    label=folder.name.split("-")[1]
    r,t=next(pair for pair in pairs if pair[0]["phase"]=="profile")
    p=folder.parent/r["name"]
    if (game!=state["game"] or r["worker"] is not False or
            (state.get("entry")!="serial" if label=="entry" else r[label] is not False) or
            backlog["sources"]!={**hashes,"latency-v1.json":file_hash(folder/"latency-v1.json")}):
        raise ValueError("wrong producer or field proof")
    first,last=WINDOWS[game][0]
    files,rows,_,_,latency=observe(p,state,r,t)
    drive=profile(p,game,r,t)
    cpu={f:v for f,*v in (map(int,l.split()) for l in (p/"toca-cpu.txt").read_text().splitlines())}
    journal=(p/"toca-sound.txt").read_text().splitlines()[1:]
    audio={s.index:s.xruns for s in (Sample(*map(int,l.split()[1:])) for l in journal) if s.phase==1}
    full=partition(latency,rows,cpu,audio,summarize(latency,first,last),drive["hz"])
    data=slices(first,last,cpu,rows,audio,latency)
    old=backlog["profiles"][0]
    if (old["name"]!=p.name or files!=old["sources"] or full!=old["windows"][0] or
            sum(x["xruns"] for x in data)!=drive["xruns"] or
            sum(x["pending"] for x in data)!=full["pending"]["fields"] or
            any(sum(x[k+"_ns"] for x in data)!=v["ns"] for k,v in drive["clocks"].items())):
        raise ValueError("unaccounted CPU, wall, requests or audio")
    identity=dict(device=r["device"],hz=drive["hz"],**{k:r["minute"][k] for k in ("wire","route","host","passes")})
    return identity,dict(name=p.name,source=digest,slices=data)


def window(profiles,hz,first,end):
    # Give a field range one vote, regardless of how many profiles landed at
    # either endpoint. Exclude boundaries crossing the requested window.
    matches=[]
    totals=Counter()
    high=Counter()
    for group in zip(*(p["slices"] for p in profiles),strict=True):
        a,b=group[0]["first"],group[0]["end"]
        if any((row["first"],row["end"])!=(a,b) for row in group):
            raise ValueError("different sample boundaries")
        if a<first or b>end or b-a!=8: continue
        totals["ranges"]+=1
        sides={}
        for label,khz in (("low",LOW),("high",HIGH)):
            rows=[row for row in group if row["khz"]==khz]
            totals[label]+=len(rows)
            if not rows: continue
            sides[label]={k:median(r[k] for r in rows) for k in ("main_ns","render_ns","wall_ns","xruns","pending")}
            if label=="high":
                for r in rows:
                    high["xruns"]+=r["xruns"]
                    high["main_over"]+=r["main_ns"]*hz>8*10**9
                    high["render_over"]+=r["render_ns"]*hz>8*10**9
                    high["main_ns"]+=r["main_ns"]
                    high["render_ns"]+=r["render_ns"]
                    high["wall_ns"]+=r["wall_ns"]
        if len(sides)==2: matches.append(dict(first=a,**sides))
    summary={}
    if matches:
        for k in ("main","render","wall"):
            field=k+"_ns"
            ratio=[m["low"][field]/m["high"][field] for m in matches]
            summary[k]=dict(low_ms=mean(m["low"][field] for m in matches)/8e6,
                            high_ms=mean(m["high"][field] for m in matches)/8e6,
                            median_ratio=median(ratio),higher_at_low=sum(v>1 for v in ratio))
    return dict(first=first,end=end,samples=dict(totals),high=dict(high),matched=matches,summary=summary)


def run(game):
    from run_pilot import HERE,REPOS
    root=HERE.parents[1]/REPOS[game]/"local/android"
    profiles=[]
    for name,digest in SOURCES[game].items():
        check,report=control(game,root/("toca-"+name),digest)
        if profiles and identity!=check: raise ValueError("different drive or device")
        identity=check
        profiles.append(report)
    intervals=[*WINDOWS[game],(9400,9600) if game=="toca2" else (6100,7800)]
    windows=[window(profiles,identity["hz"],a,b) for a,b in intervals]
    target=root/"stock-policy3-20261223-v1.json"
    save_audit(target,dict(diagnostic=True,game=game,identity=identity,profiles=profiles,
                           low_khz=LOW,high_khz=HIGH,windows=windows))
    print(target,file_hash(target))
    for w in windows:
        print(w["first"],w["end"],w["samples"],len(w["matched"]),w["summary"].get("main"),w["high"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("games",nargs="+",choices=SOURCES)
    for game in p.parse_args().games: run(game)
