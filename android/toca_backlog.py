"""Audit TOCA layer clocks and correlate outstanding surface calls with field CPU and audio."""
import argparse
from bisect import bisect_right
from pathlib import Path

from motegi_device import aliases
from pilot_manifest import file_hash
from rig_report import save_audit
from sound_audit import Sample
from sound_series import display,load
from toca_hotspots import WINDOWS
from toca_latency import evidence,observe,summarize
from toca_supply import profile


PENDING=(1<<63)-1


def history(marks,game,bounded,first,last):
    """Account for each observed row, including disjoint snapshots and pending ready fences.

    A desired timestamp inside a unique WGPU call identifies only a request.
    Never substitute its timestamp, or its ready fence, for a display time.
    """
    if [f for f,_ in marks]!=[*range(first-100,last+1,100),last+1]:
        raise ValueError("wrong layer snapshot coverage")
    base=f"SurfaceView[org.pipeknight.{game}.pilot/org.pipeknight.mobile.Motegi](BLAST)"
    wrapper,=[name for name in marks[0][1] if len(aliases(name))==3]
    _,layer,plain=aliases(wrapper)
    if plain!=base: raise ValueError("unrelated SurfaceView")
    fields=list(bounded)
    starts=[r[10] for r in bounded.values()]
    if (fields!=list(range(fields[0],last+1)) or fields[0]>first or
            any(bounded[a][3]>=bounded[b][10] for a,b in zip(fields,fields[1:]))):
        raise ValueError("ambiguous request bounds")
    observed={}
    by_field={}
    previous=set()
    overlaps=[]
    refresh=set()
    pending=0
    for f,data in marks:
        if (set(data)!={wrapper,layer,plain} or len(data[layer])!=128 or
                data[wrapper]!=data[layer][:1] or data[plain]!=data[wrapper]):
            raise ValueError("different layer aliases or history lengths")
        refresh.add(int(data[layer][0]))
        current=set()
        prev=0
        for line in data[layer][1:]:
            desired,actual,ready=map(int,line.split())
            if not (prev<desired<PENDING and 0<actual<=PENDING and desired<=ready<=PENDING):
                raise ValueError("invalid or duplicate request clock")
            prev=desired
            current.add(desired)
            pending+=ready==PENDING
            old=observed.get(desired,(PENDING,PENDING))
            if any(a!=PENDING and a!=b for a,b in zip(old,(actual,ready))):
                raise ValueError("changed resolved layer fence")
            observed[desired]=actual,ready
            i=bisect_right(starts,desired)-1
            if i<0 or desired>bounded[fields[i]][3] or by_field.setdefault(fields[i],desired)!=desired:
                raise ValueError("request outside a unique WGPU call")
        if previous: overlaps.append(len(current&previous))
        previous=current
    if len(refresh)!=1 or min(refresh)<=0: raise ValueError("changed layer refresh")
    actuals={a for a,r in observed.values() if a!=PENDING}
    ready={r for a,r in observed.values() if r!=PENDING}
    missing=[f for f in range(first+1,last+1) if f not in by_field]
    return dict(layer=layer,refresh_ns=refresh.pop(),snapshots=len(marks),rows=127*len(marks),
                overlaps=overlaps,unique_requests=len(observed),first_request_ns=min(observed),
                last_request_ns=max(observed),race_requests=last-first-len(missing),missing_pictures=missing,
                ready_pending_rows=pending,ready_unresolved=sum(r==PENDING for a,r in observed.values()),
                unique_ready=len(ready),unique_actual=len(actuals),
                actual_unresolved=sum(a==PENDING for a,r in observed.values()),
                actual_before_request=sum(a<d for d,(a,r) in observed.items()),
                actual_before_ready=sum(a<r<PENDING for a,r in observed.values()),
                fixed_actual_ns=next(iter(actuals)) if len(actuals)==1 else None)


def partition(samples,rows,cpu,audio,window,hz):
    """Attribute interval f..f+1 once, by whether call f has returned at stamp f+1."""
    first,last=window["first"],window["end"]
    groups={"pending":[],"returned":[]}
    for f in range(first,last):
        groups["pending" if samples[f]["parts"]["prior_call"]>0 else "returned"].append(f)
    if len(groups["pending"])!=window["pending"]: raise ValueError("different pending coverage")
    def totals(fields):
        main=[cpu[f+1][1]-cpu[f][1] for f in fields]
        render=[cpu[f+1][6]-cpu[f][6] for f in fields]
        wall=[rows[f+1][1]-rows[f][1] for f in fields]
        xruns=[audio[f+1]-audio[f] for f in fields]
        if any(n<0 for n in xruns) or any(t<=0 for seq in (main,render,wall) for t in seq):
            raise ValueError("non-monotone field clock or audio counter")
        return dict(fields=len(fields),main_ns=sum(main),render_ns=sum(render),wall_ns=sum(wall),
                    main_over=sum(t*hz>10**9 for t in main),render_over=sum(t*hz>10**9 for t in render),
                    xruns=sum(xruns),xrun_intervals=sum(n>0 for n in xruns),
                    prior_call_ns=sum(samples[f]["parts"]["prior_call"] for f in fields),
                    latency_ns=sum(samples[f]["delay"] for f in fields))
    out={k:totals(v) for k,v in groups.items()}
    if (sum(v["xruns"] for v in out.values())!=audio[last]-audio[first] or
            sum(v["latency_ns"] for v in out.values())!=window["all"]["delay_ns"]):
        raise ValueError("unaccounted input latency or audio")
    start,n=window["pending_start"],window["longest_pending"]
    longest=None
    if n:
        longest=totals(range(start,start+n))
        longest.update(first=start,end=start+n)
    return dict(first=first,end=last,**out,longest=longest)


def analyze(path,state,result,trial,latency):
    game=state["game"]
    first,last=WINDOWS[game][0]
    files,rows,bounded,polls,samples=observe(path,state,result,trial)
    drive=profile(path,game,result,trial)
    data=load(path/"sound-display.json")
    windows=list(WINDOWS[game])
    if game=="toca2": windows.append((9400,9600))
    expected=[summarize(samples,a,b) for a,b in windows]
    if (latency!=dict(name=path.name,phase="profile",receipt=trial["receipt"],xruns=drive["xruns"],windows=expected)
            or data["errors"] or data["launch"]!="foreground" or data["pid"]!=data["requested_pid"] or
            result["display"]!=trial["display"]):
        raise ValueError("different profile, layer launch or latency")
    pad=[(int(f),bytes.fromhex(p)[7]) for f,t,p in map(str.split,(path/"rig-polls.txt").read_text().splitlines())
         if first<=int(f)<last]
    edges=[f for (_,x),(f,y) in zip(pad,pad[1:]) if x!=y]
    joined=display(game,data["marks"],bounded,polls,first,last,exact=True,edges=edges)
    if not edges or joined!=result["display"]: raise ValueError("different display evidence")
    layer=history(data["marks"],game,bounded,first,last)
    if joined["verified"] and (layer["actual_before_request"] or layer["actual_before_ready"] or
                               layer["missing_pictures"] or layer["fixed_actual_ns"] is not None):
        raise ValueError("inconsistent compositor decision")
    cpu={f:v for f,*v in (map(int,l.split()) for l in (path/"toca-cpu.txt").read_text().splitlines())}
    journal=(path/"toca-sound.txt").read_text().splitlines()[1:]
    audio={s.index:s.xruns for s in (Sample(*map(int,l.split()[1:])) for l in journal) if s.phase==1}
    if game=="toca3": expected.append(summarize(samples,6100,7800))
    blocks=[partition(samples,rows,cpu,audio,w,drive["hz"]) for w in expected]
    for key in ("main","render","wall"):
        if sum(blocks[0][k][key+"_ns"] for k in ("pending","returned"))!=drive["clocks"][key]["ns"]:
            raise ValueError("incomplete CPU or wall interval")
    return dict(name=path.name,sources=files,display_verified=joined["verified"],layer=layer,windows=blocks)


def run(folder):
    state,hashes,pairs=evidence(folder)
    path=folder/"latency-v1.json"
    latency=load(path)
    if (latency["game"]!=state["game"] or latency["complete"] is not state["complete"] or
            latency["diagnostic"] is not True or latency["sources"]!=hashes):
        raise ValueError("unmatched latency evidence")
    profiles=[]
    for (r,t),w in zip(pairs,latency["trials"],strict=True):
        if (r["name"],r["phase"])!=(w["name"],w["phase"]): raise ValueError("different trial order")
        if r["phase"]=="profile":
            profiles.append(analyze(folder.parent/r["name"],state,r,t,w))
    if not profiles: raise ValueError("no field-level profiles")
    target=folder/"backlog-v1.json"
    save_audit(target,dict(diagnostic=True,game=state["game"],complete=state["complete"],
                           sources={**hashes,path.name:file_hash(path)},profiles=profiles))
    print(target,file_hash(target))
    for p in profiles:
        w=p["windows"][0]
        layer=p["layer"]
        print(p["name"],layer["layer"].split("#")[-1],layer["fixed_actual_ns"],layer["race_requests"],
              [(w[k]["fields"],w[k]["xruns"]) for k in ("pending","returned")])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series",type=Path,nargs="+",required=True)
    for root in parser.parse_args().series: run(root.resolve())
