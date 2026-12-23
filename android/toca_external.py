"""Compare delivered samples across timer periods, keeping external PCs separate from LR-4."""
import argparse
from collections import Counter
from pathlib import Path

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_series import load
from toca_hotspots import THREADS,WINDOWS,family
import toca_origins as origins
from toca_ram import CONFIG


def summary(rows):
    delivered=sum(r["count"] for r in rows)
    missed=sum(r["overruns"] for r in rows)
    categories=Counter()
    for r in rows:
        if sum(r["functions"].values())!=r["count"] or min(r["count"],r["overruns"])<0:
            raise ValueError("unaccounted CPU samples")
        for s,n in r["functions"].items(): categories[family(s)]+=n
    return dict(cpu_ms=sum(r["cpu_ms"] for r in rows),delivered=delivered,overruns=missed,
                delivery_pct=100*delivered/(delivered+missed) if delivered+missed else None,
                external=categories["external"],families=dict(categories.most_common()))


def attribution(rows):
    """Every external sample has one library and export label, including explicit unknowns."""
    libraries,exports,sites,requested=Counter(),Counter(),Counter(),Counter()
    known=origins.labels("libraries"),origins.labels("exports")
    for row in rows:
        count=0
        for library,symbol,site,tag,n in row["hits"]:
            if (library not in known[0] or symbol not in known[1] or library=="-" and symbol!="-" or
                    type(n)!=int or n<=0 or (site=="-")!=(tag in ("unknown","outside-text","not-call"))):
                raise ValueError("invalid outside-PC label or count")
            count+=n
            libraries[library]+=n
            exports[symbol]+=n
            sites[family(site) if site!="-" else "-"]+=n
            requested[tag]+=n
        if count!=row["external"]: raise ValueError("missing external hits")
    return dict(libraries=dict(libraries.most_common()),exports=dict(exports.most_common()),
                lr_families=dict(sites.most_common()),lr_requests=dict(requested.most_common()))


def windows(game,base,probe,details):
    first,last=WINDOWS[game][0]
    def keyed(rows):
        indexed={(r["thread"],r["first"]):r for r in rows}
        if len(indexed)!=len(rows) or set(indexed)!={(t,f) for t in THREADS for f in range(first,last,100)}:
            raise ValueError("missing, duplicated or foreign thread block")
        return indexed
    old,new,out=map(keyed,(base,probe,details))
    for k,row in new.items():
        if row["functions"].get("external",0)!=out[k]["external"]: raise ValueError("external block mismatch")
    intervals=list(WINDOWS[game])
    if game=="toca2": intervals.append((9400,9600))
    result=[]
    for a,b in intervals:
        for thread in THREADS:
            def select(blocks): return [blocks[thread,f] for f in range(a,b,100)]
            result.append(dict(thread=thread,first=a,end=b,baseline=summary(select(old)),
                               origins=summary(select(new)),outside=attribution(select(out))))
    return result


def run(folder):
    state=load(folder/"series.json")
    game=state["game"]
    _,stamp,sha,*_=CONFIG["dtm" if game=="toca2" else "osc"]
    reference=folder.parent/("toca-samples-20261223-"+stamp)
    original=reference/"samples-v1.json"
    prior=load(reference/"series.json")
    files={k:file_hash(folder/(k+"-v1.json")) for k in ("audit","samples","origins","hotspots","plt")}
    audit=load(folder/"audit-v1.json")
    diagnosis=audit["diagnostic"]
    current=load(folder/"samples-v1.json")
    extra=load(folder/"origins-v1.json")
    base=load(original)
    profile=audit["results"][-1]
    raw=folder.parent/profile["name"]/"runtime-waits.txt"
    if (state["complete"] is not True or prior["complete"] is not True or state["game"]!=prior["game"] or
            state["host"]!=prior["host"] or state["apk"]!=origins.APKS[game] or file_hash(original)!=sha or
            audit["series"]!=file_hash(folder/"series.json") or profile["phase"]!="profile" or
            profile["manifest"]!=current["profile"] or current["raw"]!=file_hash(raw) or
            diagnosis["module"]!=origins.MAPS[game] or current["module"]!=extra["module"] or
            current["module"]!=diagnosis["module"] or diagnosis["samples"]!=files["samples"] or
            diagnosis["origins"]!=files["origins"] or extra["samples"]!=files["samples"] or
            current["period_ns"]!=origins.PERIOD or "period_ns" in base or
            load(folder/"plt-v1.json")["sources"]!={k:files[k] for k in ("audit","samples","hotspots")}):
        raise ValueError("different timer experiment or workload")
    apk=folder.parent/"private-controls"/state["apk"][:12]/(game+"-ordered.apk")
    checked=origins.module(apk,state["apk"],diagnosis["module"])
    decoded=origins.outside(raw.read_text(errors="replace"),checked,*WINDOWS[game][0],current)
    if extra!=dict(samples=files["samples"],module=diagnosis["module"],**decoded):
        raise ValueError("changed external samples")
    report=windows(game,base["blocks"],current["blocks"],extra["blocks"])
    if (sum(r["origins"]["overruns"] for r in report[:2])!=diagnosis["overruns"] or
            any(r["origins"]["delivered"]!=diagnosis["counts"][r["thread"]] for r in report[:2])):
        raise ValueError("different thread sample totals")
    target=folder/"external-v1.json"
    save_audit(target,dict(diagnostic=True,game=game,baseline=sha,sources=files,windows=report,
                           period_ns=[2317000,origins.PERIOD]))
    print(target,file_hash(target))
    for row in report[:2]:
        print(row["thread"],[(row[k]["delivered"],row[k]["overruns"],row[k]["external"])
                             for k in ("baseline","origins")])
        for name,counts in row["outside"].items(): print(name,list(counts.items())[:8])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--series",type=Path,required=True)
    run(p.parse_args().series.resolve())
