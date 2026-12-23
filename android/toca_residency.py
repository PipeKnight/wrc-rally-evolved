"""Reconcile the two hint journals with screenshot fields and the moving audio window."""
import argparse
from collections import Counter
from itertools import groupby
from pathlib import Path

from pilot_manifest import file_hash
from rig_report import quantile,records,save_audit
from sound_audit import HINT_APKS,Sample
from sound_series import load
from toca_hint import WINDOW,receipt
from toca_pressure import xruns
from toca_split import PLACE_PLAN


PROOFS={
    "toca2":("audit-v1.json","55d9696d8e4890b11d0306473d0d334ec7e033b5f628390808bf1569efa38ae2"),
    "toca3":("rejected-memory-v1.json","6f42037f35962f7d4e7e08a8000e9c64f205551e3e98c080c2bc8d078e30a272"),
}


def partition(work,shots,first,last):
    """Classify end-of-work samples. A sample is not residence for the entire field."""
    if (not work or list(work)!=list(range(min(work),last+1)) or not min(work)<=first<last or
            not shots<=work.keys() or any(ns<=0 or call<0 or core not in range(8)
                                          for ns,call,core in work.values())):
        raise ValueError("invalid work or capture interval")
    def totals(fields):
        elapsed=[work[f][0] for f in fields]
        return dict(n=len(fields),work_ns=sum(elapsed),p95_ns=quantile(elapsed,.95) if elapsed else None,
                    call_ns=sum(work[f][1] for f in fields),
                    cores=dict(sorted(Counter(str(work[f][2]) for f in fields).items())))
    def little(f): return work[f][2]<3
    changes=[]
    for f in range(min(work)+1,last+1):
        if little(f)==little(f-1): continue
        ns,call,core=work[f]
        changes.append(dict(field=f,previous=work[f-1][2],core=core,work_ns=ns,call_ns=call,
                            capture_lags=[lag for lag in (0,1,2) if f-lag in shots]))
    moving=range(first+1,last+1)
    segments=[]
    for small,indices in groupby(moving,little):
        fields=list(indices)
        segments.append(dict(start_exclusive=fields[0]-1,end_inclusive=fields[-1],little=small,**totals(fields)))
    # Count each field once, even at the last two adjacent captures.
    near=[f for f in moving if f-1 in shots or f-2 in shots]
    away=[f for f in moving if f-1 not in shots and f-2 not in shots]
    return dict(captures=len(shots),transitions=changes,segments=segments,moving=totals(moving),
                after_capture=totals(near),other=totals(away))


def analyze(path,game,result,plan):
    checkpoint,first,last,_=WINDOW[game]
    phase,cell,enabled=plan
    meta,rows,_,_=records(path,require_mobile=cell==3)
    data=load(path/"sound-display.json")
    files={"run.json":result["manifest"],"sound-display.json":meta["sound"]["display_sha256"],
           **result["minute"]["sources"]}
    if cell==3: files["toca-sound.txt"]=meta["sound"]["sha256"]
    if (meta["apk"]!=HINT_APKS[game] or meta["game"]!=game or result["name"]!=path.name or
            (result["phase"],result["cell"],result["hint"])!=plan or result!=load(path/"minute-v1.json") or
            any(file_hash(path/k)!=h for k,h in files.items())):
        raise ValueError("unmatched hint journals")
    raw=(path/"runtime-waits.txt").read_text(errors="replace")
    timing=(path/"timing.log").read_text()
    session=receipt(raw,game,enabled,rows,(path/"rig-polls.txt").read_text(),timing,data["pid"])
    if session!=result["session"] or session["preferred_ns"]!=16666666*enabled:
        raise ValueError("changed session or preferred rate")
    shots=set()
    if phase in ("oracle","verify"):
        shots={*range(checkpoint+50,last,50),last-1}
        if last%500==0: shots.add(last)
    if {p.name for p in path.glob("*.png")}!={f"test-{n}.png" for n in shots}:
        raise ValueError("different screenshot jobs")
    work={}
    for line in raw.splitlines():
        if line.startswith("[hint-work]"):
            field,_,duration,before,after,core=map(int,line.split()[1:])
            work[field]=(duration,after-before,core)
    detail=partition(work,shots,first,last)
    for k in ("work_ns","call_ns"):
        if detail["moving"][k]!=sum(b[k] for b in session["blocks"]):
            raise ValueError("different moving work")
    audio=None
    if cell==3:
        race=result["audio"]["race"]
        log=(path/"toca-sound.txt").read_text().splitlines()[1:]
        samples={s.index:s for s in (Sample(*map(int,l.split()[1:])) for l in log) if s.phase==1}
        markers=xruns(timing.splitlines(),data["pid"],first,last,samples)
        if (markers[last]-markers[first]!=race["xruns"] or race["shorts"] or race["errors"] or
                not race["active"]==race["calls"]==90000 or
                not race["frames"]==race["accepted"]==race["written"]==2880000):
            raise ValueError("different race audio")
        audio={k:race[k] for k in ("active","accepted","written","xruns")}
    return dict(name=path.name,phase=phase,enabled=enabled,pid=data["pid"],audio=audio,
                receipt=file_hash(path/"minute-v1.json"),speed_pct=result["metrics"]["speed_pct"],
                cpu_ms={k:result["profile"][k+"_cpu_ms"] for k in ("main","render","process")},
                **{k:v for k,v in session.items() if k!="blocks"},**detail)


def run(folder,stage):
    state=load(folder/"series.json")
    game=state["game"]
    name,digest=PROOFS[game]
    proof=folder/name
    audit=load(proof)
    complete=game=="toca2"
    if (file_hash(proof)!=digest or audit["series"]!=file_hash(folder/"series.json") or
            state["complete"] is not complete or state["apk"]!=HINT_APKS[game] or
            not complete and (audit["accepted"] is not False or (folder/"audit-v1.json").exists())):
        raise ValueError("different hint baseline or verdict")
    trials=[]
    for n,r,plan in zip(state["runs"],audit["results"],PLACE_PLAN[:17 if complete else 9],strict=True):
        trials.append(analyze(folder.parent/n,game,r,plan))
    target=folder/"residency-v1.json"
    save_audit(target,dict(diagnostic=True,complete=complete,game=game,source=digest,trials=trials))
    print(target,file_hash(target))
    for t in trials:
        m=t["moving"]
        print(t["name"],t["phase"],int(t["enabled"]),len(t["transitions"]),m["cores"],
              round(m["work_ns"]/m["n"]/1e6,3),round(m["call_ns"]/m["n"]/1e3,3))
    if not complete:
        from toca_minute import Minute
        from toca_pressure import measure,workload
        from toca_supply import profile
        minute=Minute(game,stage)
        census,log=workload(stage,minute)
        timed=[r for r in audit["results"] if r["phase"] in ("profile","aa")]
        rows=[measure(folder.parent/r["name"],r,minute,log) for r in timed]
        supply=[profile(folder.parent/r["name"],game,r,t) for r,t in zip(timed,rows,strict=True)
                if r["phase"]=="profile"]
        target=folder/"memory-diagnostic-v1.json"
        save_audit(target,dict(diagnostic=True,rejection=digest,workload=census,trials=rows,supply=supply))
        print(target,file_hash(target))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--series",type=Path,nargs="+",required=True)
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    for folder in args.series: run(folder.resolve(),args.stage)
