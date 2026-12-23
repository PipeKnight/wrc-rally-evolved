"""Reconcile a detailed foreground TOCA trial, including the layer alias and SPU2 stalls."""
import argparse
from bisect import bisect_right
from pathlib import Path
from statistics import median

from audio_budget import RATE,supply
from ordered_live import ROUTES,check_sensor,condition_limits
from pilot_manifest import build_inputs,file_hash
from rig_report import quantile,records,save_audit
from sound_audit import Sample,delta,surface


def stats(ns):
    return dict(median_ms=median(ns)/1e6,p95_ms=quantile(ns,.95)/1e6,max_ms=max(ns)/1e6)


def trace(histories,rows,polls,edges):
    """Reconcile pending fences by their desired timestamp, never by row number."""
    fields=list(polls)
    if (len(fields)<2 or fields!=list(range(fields[0],fields[-1]+1)) or
            any(f+1 not in rows for f in fields) or list(edges)!=sorted(set(edges)) or not set(edges)<=polls.keys()):
        raise ValueError("incomplete or unordered surface input")
    starts=[rows[f+1][10] for f in polls]
    if (any(b<=a for a,b in zip(polls.values(),list(polls.values())[1:])) or
            any(not 0<polls[f]<=starts[i]<=rows[f+1][3] or i and rows[f][3]>=starts[i]
                for i,f in enumerate(fields))):
        raise ValueError("ambiguous surface bounds")
    pending=(1<<63)-1
    by_field={}
    previous=set()
    overlaps=[]
    resolved=set()
    refresh=set()
    full_previous=set()
    for i,lines in enumerate(histories):
        if not lines: raise ValueError("missing layer history")
        refresh.add(int(lines[0]))
        history=set()
        full=set()
        for line in lines[1:]:
            if not line.strip(): continue
            desired,actual,ready=map(int,line.split())
            if not (desired or actual or ready): continue
            if desired<=0 or desired in full: raise ValueError("invalid or duplicate layer timestamp")
            full.add(desired)
            if not starts[0]<=desired<=rows[fields[-1]+1][3]: continue
            f=fields[bisect_right(starts,desired)-1]
            if desired>rows[f+1][3] or not 0<ready<=actual<=pending or desired>actual:
                raise ValueError("unassociated or invalid compositor record")
            history.add(desired)
            if f in by_field:
                old=by_field[f]
                if old[0]!=desired or any(a!=pending and a!=b for a,b in zip(old[1:],(actual,ready))):
                    raise ValueError("conflicting fences for one present")
                if old[1]==pending and actual!=pending: resolved.add(f)
            by_field[f]=(desired,actual,ready)
        if not full or i and not full&full_previous: raise ValueError("missing or disjoint layer history")
        full_previous=full
        if i and previous and history:
            if not history&previous: raise ValueError("discontinuous layer snapshots")
            overlaps.append(len(history&previous))
        previous=history
    if (len(refresh)!=1 or min(refresh)<=0 or set(by_field)!=set(fields) or
            any(max(v)>=pending for v in by_field.values())):
        raise ValueError("incomplete compositor timestamps")
    actual=[by_field[f][1] for f in fields]
    gaps=[b-a for a,b in zip(actual,actual[1:])]
    if min(gaps)<=0: raise ValueError("repeated or reversed presentation")
    delay={f:by_field[f][1]-polls[f] for f in fields}
    return dict(matched=len(fields),resolved=len(resolved),refresh_ns=refresh.pop(),overlaps=overlaps,
                call_to_desired=stats([by_field[f][0]-t for f,t in zip(fields,starts)]),
                desired_to_actual=stats([a-d for d,a,r in by_field.values()]),
                ready_to_actual=stats([a-r for d,a,r in by_field.values()]),
                cadence=stats(gaps),over_100ms=sum(d>100000000 for d in gaps),
                poll_to_actual=stats(list(delay.values())),steering_changes=len(edges),
                changed_poll_to_actual=stats([delay[f] for f in edges]) if edges else None)


def panel(a,b,hz,rows,samples):
    info=delta(samples[a],samples[b])
    seq=[samples[f] for f in range(a+1,b+1)]
    worst=max(seq,key=lambda s:s.longest_gap)
    elapsed=rows[b][1]-rows[a][1]
    if info["frames"]!=(b-a)*(RATE//hz): raise ValueError("wrong number of SPU2 frames")
    return dict(first=a,end=b,field_ms=elapsed/(b-a)/1e6,
                deficit_ms=elapsed/1e6-info["accepted"]*1000/RATE,
                xrun_fields=[s.index-1 for s in seq if s.xruns>samples[s.index-1].xruns],
                max_gap_ms=worst.longest_gap/1e6,gap_after=worst.index-1,**info)


def audit(folder):
    # This is a standalone diagnostic. The surrounding clean series can
    # still fail its own noise, power or completeness gate.
    from sound_series import PLAN,archive,gates,load,trial
    state=load(folder/"series.json")
    game=state["game"]
    apk=archive(folder.parent,game,state["apk"])
    controls=gates(folder.parent,state)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    shared={}
    ready,maximum=condition_limits(state.get("condition"))
    evidence={}
    for i,(phase,cell) in enumerate(PLAN[:3],1):
        path=folder.parent/state["runs"][i-1]
        sample=folder/f"trial-{i:02}.condition"
        check_sensor(sample,ready)
        if file_hash(sample)!=state["conditions"][i-1]: raise ValueError("changed preflight")
        result=trial(path,phase,cell,state["apk"],native,controls,shared,maximum)
        if result!=load(path/"sound-audit.json"): raise ValueError("profile failed independent replay")
        evidence[path.name]=dict(sensor=file_hash(sample),trial=file_hash(path/"sound-audit.json"))
    _,first,last,hz=ROUTES[game]
    m,rows,pad,_=records(path)
    sound=result["audio"]
    race=sound["race"]
    text=(path/"toca-sound.txt").read_text()
    journal=[Sample(*map(int,l.split()[1:])) for l in text.splitlines()[1:]]
    samples={r.index:r for r in journal if r.phase==1}
    budget=supply(rows,first,last,hz)
    if (race["guest_drought"]!=budget["actual"] or race["normalized"]!=budget["normalized"] or
            race["frames"]!=budget["guest_frames"] or race["wall_ns"]!=budget["wall_ns"]):
        raise ValueError("different field or audio clocks")
    boundaries=([first,8800,9369,9417,9547,9585,last] if game=="toca2" else list(range(first,last+1,100)))
    windows=[panel(a,b,hz,rows,samples) for a,b in zip(boundaries,boundaries[1:])]
    if any(sum(w[k] for w in windows)!=race[k] for k in delta(samples[first],samples[last])):
        raise ValueError("unaccounted sound interval")
    polls={int(f):int(t) for f,t,_ in map(str.split,(path/"rig-polls.txt").read_text().splitlines())
           if first<=int(f)<last}
    edges=[f for (_,a),(f,b) in zip(pad,pad[1:]) if bytes.fromhex(a)[7]!=bytes.fromhex(b)[7]]
    layer=result["display"].get("histories",{})
    names=[k for k,v in layer.items() if v["complete_join"]]
    display=dict(verified=False,reason="no single complete SurfaceFlinger alias")
    exact="surface" in result
    if len(names)==1 and (not exact or result["display"]["verified"]):
        name,=names
        marks=load(path/"sound-display.json")["marks"]
        if exact:
            rows=surface((path/"rig-surface.txt").read_text(),rows)
        details=trace([d[name] for _,d in marks],rows,polls,edges)
        if details["poll_to_actual"]["p95_ms"]!=layer[name]["sio2_to_next_present_p95_ms"]:
            raise ValueError("different presentation delay")
        display=(dict(verified=True,layer=name,**details) if exact else
                 dict(verified=False,reason="outer GS return bound, no present result",layer=name,**details))
    sources={k:file_hash(path/k) for k in ("run.json","rig-fields.txt","rig-polls.txt","toca-sound.txt","sound-display.json")}
    if exact: sources["rig-surface.txt"]=file_hash(path/"rig-surface.txt")
    out=dict(game=game,run=path.name,route=m["route_id"],evidence=evidence,sources=sources,
             startup=dict(status=journal[0].status,state=journal[0].state,xruns=samples[first].xruns-journal[0].xruns),
             budget=budget,windows=windows,display=display,endpoint=sound)
    receipt=path/("sound-profile-v2.json" if exact else "sound-profile-v1.json")
    save_audit(receipt,out)
    print(path.name,file_hash(receipt),display,flush=True)
    for w in windows: print(w["first"],w["end"],w["field_ms"],w["deficit_ms"],w["xruns"],w["max_gap_ms"])
    return out


def depth(group,*,detailed):
    """Observed AAudio boundary depths. Two clean samples cannot give an in-race minimum."""
    levels=[s.written-s.read for s in group]
    if not levels or min(levels)<0: raise ValueError("inconsistent AAudio queue")
    result=dict(start_frames=levels[0],end_frames=levels[-1],samples=len(group),xruns=group[-1].xruns-group[0].xruns)
    if detailed:
        if any(a.phase!=b.phase or b.index!=a.index+1 or b.xruns<a.xruns for a,b in zip(group,group[1:])):
            raise ValueError("incomplete queue journal")
        events=[dict(after=a.index,xruns=b.xruns-a.xruns,queued_before=a.written-a.read,
                     queued_after=b.written-b.read) for a,b in zip(group,group[1:]) if b.xruns>a.xruns]
        result.update(min_frames=min(levels),max_frames=max(levels),empty_samples=levels.count(0),
                      min_at=group[levels.index(min(levels))].index,max_at=group[levels.index(max(levels))].index,
                      events=events)
    return result


def queues(folder):
    """Bind the profile attribution to the three clean audio processes on this build."""
    from sound_series import audit as series_audit
    series=series_audit(folder)
    profile=audit(folder)
    output=dict(series=file_hash(folder/"series.json"),audit=file_hash(folder/"audit.json"),paired=[])
    for r in series["results"]:
        if r["cell"]!=3 or r["phase"] not in ("profile","paired"): continue
        path=folder.parent/r["name"]
        journal=path/"toca-sound.txt"
        samples=[Sample(*map(int,l.split()[1:])) for l in journal.read_text().splitlines()[1:]]
        game=[s for s in samples if s.phase==1]
        detail=r["phase"]=="profile"
        race=r["audio"]["race"]
        data=dict(name=path.name,journal=file_hash(journal),startup=depth([samples[0],game[0]],detailed=False),
                  race=depth(game,detailed=detail),accepted_per_s=race["accepted_per_s"],
                  longest_gap_ms=race["longest_gap_ms"],drought=race["guest_drought"])
        if data["race"]["xruns"]!=race["xruns"]: raise ValueError("different race xrun count")
        if detail:
            if profile["run"]!=r["name"]: raise ValueError("different sound profile")
            output["profile"]=data
            data["windows"]=[]
            for w in profile["windows"]:
                info=depth([s for s in game if w["first"]<=s.index<=w["end"]],detailed=True)
                if info["xruns"]!=w["xruns"] or [e["after"] for e in info["events"]]!=w["xrun_fields"]:
                    raise ValueError("unmatched xrun interval")
                data["windows"].append(dict(first=w["first"],end=w["end"],**info))
            for phase,name in enumerate(("continuous","pause","recovery"),2):
                data[name]=depth([s for s in samples if s.phase==phase],detailed=True)
                if data[name]["xruns"]!=r["audio"][name]["xruns"]: raise ValueError("changed challenge")
        else:
            output["paired"].append(data)
    if len(output["paired"])!=3: raise ValueError("missing clean audio runs")
    save_audit(folder/"sound-queues-v1.json",output)
    return output


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--queues",action="store_true",help="Recheck the complete matched audio series")
    args=parser.parse_args()
    (queues if args.queues else audit)(args.folder.resolve())
