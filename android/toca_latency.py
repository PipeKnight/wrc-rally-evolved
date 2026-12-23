"""Split SIO2-to-surface latency at the recorded producer and render boundaries."""
import argparse
from itertools import groupby
from pathlib import Path

from pilot_manifest import file_hash
from rig_report import quantile,records,save_audit
from sound_audit import surface
from sound_series import load
from toca_hotspots import WINDOWS,keyed
from toca_minute import HOST
from toca_pressure import interval
from toca_race_clock import minute_clock


JOURNALS={"rig-fields.txt","rig-polls.txt","timing.log","runtime-waits.txt",
          "launch.log","result.txt","toca-race-clock.txt"}


def split(rows,bounded,polls,first,last):
    """A poll in f feeds f+1. The producer stamp follows posting kPresent.

    The renderer may already have entered gs::present at that stamp. Keep
    the signed difference instead of counting this time on both threads.
    No part of the current surface call is in its own entry latency.
    """
    if first>=last or list(polls)!=list(range(first,last)): raise ValueError("unmatched SIO2 interval")
    result={}
    for f,t in polls.items():
        prev,row=rows[f],rows[f+1]
        end,begin,call=row[1],row[2],row[10]
        returned=bounded[f][3]
        if not (prev[1]<=t<end and t<=begin<=call and prev[10]<returned<=prev[3]<begin):
            raise ValueError(f"{f}: invalid producer or render order")
        # Partition only the part of the previous picture after the
        # producer stamp. The gaps are elapsed times, not CPU costs.
        a=max(end,prev[10])
        b=max(a,returned)
        c=max(b,prev[3])
        parts=dict(producer=end-t,prior_before=a-end,prior_call=b-a,prior_after=c-b,
                   render_gap=begin-c,prepare=call-begin)
        if sum(parts.values())!=call-t: raise ValueError("non-additive latency")
        result[f]=dict(delay=call-t,parts=parts,call_ns=bounded[f+1][3]-call)
    return result


def summarize(samples,start,end):
    if end<=start or (end-start)%20 or any(f not in samples for f in range(start,end)):
        raise ValueError("need a complete window and a whole five-percent tail")
    ordered=[samples[f] for f in range(start,end)]
    tail=sorted(ordered,key=lambda r:-r["delay"])[:len(ordered)//20]
    def totals(group):
        return dict(n=len(group),delay_ns=sum(s["delay"] for s in group),
                    parts_ns={k:sum(s["parts"][k] for s in group) for k in group[0]["parts"]})
    streaks=[]
    for overlaps,indices in groupby(range(start,end),lambda i:samples[i]["parts"]["prior_call"]>0):
        if overlaps:
            fields=list(indices)
            streaks.append((len(fields),fields[0]))
    longest,at=max(streaks,key=lambda pair:pair[0],default=(0,None))
    return dict(first=start,end=end,p95_ms=quantile([s["delay"] for s in ordered],.95)/1e6,
                call_p95_ms=quantile([s["call_ns"] for s in ordered],.95)/1e6,
                early=sum(s["parts"]["render_gap"]<0 for s in ordered),
                pending=sum(n for n,_ in streaks),longest_pending=longest,
                pending_start=at,all=totals(ordered),slowest=totals(tail))


def check_pressure(rows,bounded,samples,blocks,first,last):
    # Pressure ends at the enclosing GS return, while the call ends a
    # little earlier. An outstanding post-call tail is not a pending call.
    indexed=keyed(blocks,first,last)
    for a in range(first,last,100):
        block=indexed[a]
        check=interval(rows,bounded,a,a+100)
        pending=sum(samples[f]["parts"]["prior_call"]>0 for f in range(a,a+100))
        tails=sum(bounded[f][3]<=rows[f+1][1]<rows[f][3] for f in range(a,a+100))
        if any(block[k]!=v for k,v in check.items()) or pending+tails!=block["previous_pending"]:
            raise ValueError(f"{a}: changed render interval or pending count")


def sources(path,meta,result,trial):
    journals=result["minute"]["sources"]
    if set(journals)!=JOURNALS: raise ValueError("different minute source list")
    files={"run.json":result["manifest"],"minute-v1.json":trial["receipt"],
           "rig-surface.txt":result["surface"]["sha256"],"sound-display.json":meta["sound"]["display_sha256"],
           "toca-sound.txt":meta["sound"]["sha256"],**journals}
    if result["phase"]=="profile": files["toca-cpu.txt"]=meta["sound"]["cpu_sha256"]
    if meta["sound"]["surface_sha256"]!=files["rig-surface.txt"] or any(file_hash(path/k)!=h for k,h in files.items()):
        raise ValueError("changed minute source")
    return files


def observe(path,state,result,trial):
    game=state["game"]
    meta,rows,_,metrics=records(path)
    first,last=WINDOWS[game][0]
    files=sources(path,meta,result,trial)
    if (result["name"]!=trial["name"] or result["name"]!=path.name or
            result["phase"]!=trial["phase"] or result["cell"]!=3 or
            result!=load(path/"minute-v1.json") or meta["game"]!=game or meta["apk"]!=state["apk"] or
            meta["surface"]!="SurfaceView" or result["minute"]["host"]!=state["host"] or
            (meta["route"]["start"],meta["route"]["limit"])!=(first,last) or
            metrics["polls"]!=metrics["poll_fields"] or metrics["polls"]!=last-first or
            trial["timer"]!=result["minute"]["timer"] or trial["queue"]["xruns"]!=result["audio"]["race"]["xruns"] or
            minute_clock(game,(path/"toca-race-clock.txt").read_text(),rows)!=trial["timer"]):
        raise ValueError("changed route, minute or journals")
    bounded=surface((path/"rig-surface.txt").read_text(),rows)
    polls={int(i):int(t) for i,t,_ in map(str.split,(path/"rig-polls.txt").read_text().splitlines())
           if first<=int(i)<last}
    samples=split(rows,bounded,polls,first,last)
    check_pressure(rows,bounded,samples,trial["blocks"],first,last)
    return files,rows,bounded,polls,samples


def measure(path,state,result,trial):
    game=state["game"]
    _,_,bounded,_,samples=observe(path,state,result,trial)
    windows=list(WINDOWS[game])
    if game=="toca2": windows.append((9400,9600))
    reports=[summarize(samples,a,b) for a,b in windows]
    if (len(bounded)!=result["surface"]["calls"] or
            reports[0]["p95_ms"]!=result["metrics"]["sio2_to_surface_call_p95_ms"]):
        raise ValueError("different surface latency or pending count")
    return dict(name=path.name,phase=result["phase"],receipt=trial["receipt"],
                xruns=trial["queue"]["xruns"],windows=reports)


def evidence(folder):
    state=load(folder/"series.json")
    if "grid" in state or state["host"]!=HOST[state["game"]][2]:
        raise ValueError("need a short steering control")
    if state["complete"] is True:
        proof,pressure,ref="audit","pressure","audit"
    else:
        refusal,=folder.glob("rejected-*-v1.json")
        reason=refusal.name.split("-")[1]
        if reason not in ("noise","runner","memory") or (folder/"audit-v1.json").exists():
            raise ValueError("unsupported diagnostic")
        proof,pressure,ref="rejected-"+reason,reason+"-diagnostic","rejection"
    source=folder/(proof+"-v1.json")
    path=folder/(pressure+"-v1.json")
    audit,data=load(source),load(path)
    if (state["complete"] is True and (data["apk"]!=state["apk"] or data["host"]!=state["host"]) or
            state["complete"] is not True and (state["complete"] is not False or audit["accepted"] is not False or
                data["diagnostic"] is not True or audit["game"]!=state["game"] or audit["apk"]!=state["apk"]) or
            data[ref]!=file_hash(source) or audit["series"]!=file_hash(folder/"series.json") or
            state["runs"]!=[r["name"] for r in audit["results"]] or
            len(set(state["runs"]))!=len(state["runs"]) or not data["trials"]):
        raise ValueError("missing or different pressure evidence")
    results=[r for r in audit["results"] if r["phase"] not in ("oracle","verify")]
    return state,{source.name:file_hash(source),path.name:file_hash(path)},list(zip(results,data["trials"],strict=True))


def run(folder):
    state,hashes,pairs=evidence(folder)
    trials=[measure(folder.parent/r["name"],state,r,t) for r,t in pairs]
    target=folder/"latency-v1.json"
    save_audit(target,dict(diagnostic=True,game=state["game"],complete=state["complete"],
                           sources=hashes,trials=trials))
    print(target,file_hash(target))
    for t in trials:
        w=t["windows"][0]
        print(t["name"],t["phase"],round(w["p95_ms"],3),w["pending"],w["longest_pending"],t["xruns"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series",type=Path,nargs="+",required=True)
    for folder in parser.parse_args().series: run(folder.resolve())
