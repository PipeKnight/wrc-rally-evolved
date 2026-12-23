"""Reconcile per-program CPU and elapsed times from four independent VU1 tables."""
import argparse
import json
from pathlib import Path
from statistics import median

from pilot_manifest import file_hash
from rig_report import paired_noise,save_audit
import toca_dispatch as dispatch
import toca_vu_cost_arm as arm


NAMES=("stock",*arm.ARMS)
ROUNDS=48
PROOFS={"dtm":"6bebde074f3d3efa0bf033b4d391cf2d3087a32ac3f7a340c468230886852ea3",
        "osc":"d17a69b4d7145d92f9c0e10d0da0e9958101991f933762d8d377173646453f11"}


def summary(rows):
    if [r["arm"] for r in rows]!=[NAMES[i] for i in dispatch.ORDER]:
        raise ValueError("different order")
    out={}
    for metric in ("cpu_ns","wall_ns"):
        prices=[r[metric]/r["calls"] for r in rows]
        groups=[{rows[j]["arm"]:prices[j] for j in range(i,i+4)} for i in range(10,len(rows),4)]
        gains={k:[100*(g["stock"]/g[k]-1) for g in groups] for k in NAMES[1:]}
        out[metric]=dict(noise_pct=paired_noise(prices[4:10],True),
            ns_per_call={k:median(g[k] for g in groups) for k in NAMES},paired_gain_pct=gains,
            median_gain_pct={k:median(v) for k,v in gains.items()})
    return out


def results(key,text,expected):
    lines=iter(text.splitlines())
    for t,count,ident in zip(expected,arm.CASES[key],arm.recip.device.recip.PROGRAMS[key],strict=True):
        if (t["key"]!=ident or t["count"]!=count or
                next(lines,"")!=f'verified {ident} {count} {t["kicks"]} {t["multiple"]}'):
            raise ValueError("different per-program differential")
    by_key={t["key"]:[] for t in expected}
    totals=[]
    for i,cell in enumerate(dispatch.ORDER):
        row=dict(arm=NAMES[cell],calls=0,kicks=0,cpu_ns=0,wall_ns=0)
        for t in expected:
            tag,trial,which,ident,*rest=next(lines,"").split()
            calls,kicks,cpu,wall=map(int,rest)
            if ((tag,int(trial),int(which),ident,calls,kicks)!=
                    ("cost",i,cell,t["key"],t["count"]*ROUNDS,t["kicks"]*ROUNDS) or min(cpu,wall)<=0):
                raise ValueError("wrong order, program or dispatch workload")
            item=dict(calls=calls,kicks=kicks,cpu_ns=cpu,wall_ns=wall)
            for name,v in item.items(): row[name]+=v
            by_key[ident].append(dict(arm=row["arm"],**item))
        tag,*values=next(lines,"").split()
        trial,which,core,before,after=map(int,values)
        if ((tag,trial,which,core)!=("clock",i,cell,4) or min(before,after)<=0 or
                max(before,after)>2592000):
            raise ValueError("wrong core, order or clock")
        totals.append(dict(row,start_khz=before,end_khz=after))
    if list(lines)!=arm.reports(key,1+ROUNDS*9):
        raise ValueError("wrong visits or reciprocal fallback")
    return dict(core=4,rounds=ROUNDS,batch=8,differential=expected,totals=totals,summary=summary(totals),
                programs={k:dict(rows=v,summary=summary(v)) for k,v in by_key.items()})


def check(stage,key):
    root=stage/"ordered-host"/f"{key}-vu-cost-arm-v1"
    path=root/"audit-v1.json"
    if file_hash(path)!=PROOFS[key]: raise ValueError("wrong cost executable proof")
    meta=json.loads(path.read_bytes())
    objects,sources=arm.sources(stage,key)
    exe=root/"dispatch"
    if (any(meta[k]!=v for k,v in sources.items()) or file_hash(exe)!=meta["dispatch"] or
            arm.linked(exe.read_bytes(),stage,key,objects)!=meta["linked"]):
        raise ValueError("different program, table, driver or reference")
    return exe,meta


def inputs(stage,key):
    exe,meta=check(stage,key)
    base,_,cases,source=arm.normal.device.leaf.inputs(stage,key)
    tests={n:m.device.audit(stage,key) for n,(_,m,_) in arm.ARMS.items()}
    if any(t["object"]!=meta["arms"][n]["object"] for n,t in tests.items()):
        raise ValueError("wrong device differential")
    files={"dispatch":meta["dispatch"],cases.name:source["corpus"]}
    return (base.parent/("vu-cost-arm-"+PROOFS[key][:12]),exe,cases,
            dict(build=PROOFS[key],files=files,manifest=source["manifest"],tests=tests,expected=meta["portable"]))


def audit(stage,key):
    folder,_,cases,proof=inputs(stage,key)
    verified=dispatch.custody(folder,cases,proof)
    data=results(key,(folder/"trial.txt").read_text(),proof["expected"])
    target=folder/"audit-v1.json"
    save_audit(target,dict(verified,**data))
    print(target,file_hash(target),flush=True)
    for label,info in [("all",data),*data["programs"].items()]:
        for clock,record in info["summary"].items():
            print(label,clock,record["noise_pct"],record["median_gain_pct"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys",nargs="+",choices=arm.CASES)
    p.add_argument("--stage",type=Path,required=True)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--check",action="store_true")
    mode.add_argument("--audit",action="store_true")
    p.add_argument("--port",default="5038")
    p.add_argument("--adb",default="adb")
    args=p.parse_args()
    if args.check:
        for key in args.keys: print(key,check(args.stage,key)[1]["dispatch"])
    elif args.audit:
        for key in args.keys: audit(args.stage,key)
    else:
        dispatch.replay(args,prepare=inputs,verify=audit)
