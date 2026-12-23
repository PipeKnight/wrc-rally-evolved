"""Join verified foreground timings and AAudio counters to the fixed Linux VIF1 census."""
import argparse
from collections import Counter
from pathlib import Path
import re
from statistics import median

from pilot_manifest import file_hash
from rig_report import records,save_audit
from sound_audit import Sample,surface
from sound_profile import depth,panel,stats
from sound_series import load
from timing_report import report
from toca_frontend import RECEIPTS
from toca_minute import HOST,Minute,audit
from toca_split import clearance


def xruns(lines,pid,first,last,samples):
    """Keep the pre-race delta at the opening boundary out of race totals."""
    parent,=[tuple(map(int,m.groups())) for line in lines if
             (m:=re.search(r"\s(\d+)\s+(\d+) I PS2Pilot: Vulkan render worker online$",line))]
    if parent[0]!=pid or pid==parent[1] or first not in samples or last not in samples:
        raise ValueError("missing producer or audio boundaries")
    events=[]
    for line in lines:
        if "PS2Pilot: sound field=" not in line: continue
        m=re.search(r"\s(\d+)\s+(\d+) I PS2Pilot: sound field=(\d+) xruns=(\d+) delta=(-?\d+)$",line)
        if not m or (int(m[1]),int(m[2]))!=parent: raise ValueError("unassociated sound marker")
        if int(m[3])>=first: events.append(tuple(map(int,m.groups()[1:])))
    if ([e[1] for e in events]!=list(range(first,last+1,100)) or
            any(n<0 for _,_,n,_ in events) or
            any(b[2]-a[2]!=b[3] or b[3]<0 for a,b in zip(events,events[1:]))):
        raise ValueError("inconsistent race xrun markers")
    markers={f:n for _,f,n,_ in events}
    if any(markers[f]!=samples[f].xruns for f in (first,last)):
        raise ValueError("different race xrun boundaries")
    if len(samples)>2:
        # toca_sound::field samples first. The same producer queries the
        # asynchronous endpoint again after logging the profile, before
        # it can advance to the next field. Check both cumulative series.
        if (list(samples)!=list(range(first,last+1)) or
                any(samples[f].xruns>samples[f+1].xruns for f in range(first,last)) or
                any(not samples[f].xruns<=n<=samples[f+1].xruns for f,n in markers.items() if f<last)):
            raise ValueError("unbracketed audio counter")
    return markers


def workload(stage,minute):
    key=HOST[minute.game][0]
    root=stage/"ordered-host"/f"{key}-frontend-v1-60s"
    proof=root/"audit-v1.json"
    if file_hash(proof)!=RECEIPTS[key]: raise ValueError("unverified VIF1 census")
    source=load(proof)
    if (source["geometry"]!=clearance(stage,minute) or source["game"]!=minute.game or
            any(file_hash(root/k)!=sha for k,sha in source["sources"].items())):
        raise ValueError("different render packets or decoded shapes")
    queue={}
    for line in (root/"geometry.txt").read_text().splitlines()[:-2]:
        f,_,n,_,_,size,_=line.split()
        queue[int(f)]=(int(n),int(size))
    blocks=[]
    for b in source["blocks"]:
        a=b["first"]
        calls=Counter()
        for name,(n,k,q) in b["programs"].items(): calls[name.split("/")[0]]+=n
        path1,size=map(sum,zip(*(queue[f] for f in range(a+1,a+101))))
        if path1!=sum(v[1] for v in b["programs"].values()): raise ValueError("changed PATH1 boundary")
        blocks.append(dict(first=a,path1=path1,queue_bytes=size,dispatches=sum(calls.values()),
                           programs=dict(calls.most_common()),unpacks=sum(v[0] for v in b["unpack"].values())))
    if [b["first"] for b in blocks]!=list(range(minute.window[0],minute.window[2],100)):
        raise ValueError("incomplete VIF1 blocks")
    return dict(census=RECEIPTS[key],blocks=blocks), (root/"host.log").read_text()


def interval(rows,bounded,a,b):
    fields=range(a+1,b+1)
    return dict(first=a,end=b,wall_ms=(rows[b][1]-rows[a][1])/((b-a)*1000000),
                mobile=rows[b][5]-rows[a][5],
                render_return_ms=median(rows[f][3]-rows[f][1] for f in fields)/1e6,
                previous_pending=sum(rows[f-1][3]>rows[f][1] for f in fields),
                surface_call=stats([bounded[f][3]-rows[f][10] for f in fields]))


def measure(path,result,minute,host_log):
    _,first,last,hz=minute.window
    meta,rows,_,metrics=records(path)
    raw=(path/"runtime-waits.txt").read_text(errors="replace")
    def commands(log): return [s for s in log.splitlines() if s.startswith("[vif1] ")]
    if len(commands(host_log))!=2 or commands(raw)!=commands(host_log):
        raise ValueError("phone and host VIF1 totals differ")
    bounded=surface((path/"rig-surface.txt").read_text(),rows)
    device=load(path/"sound-display.json")
    lines=(path/"timing.log").read_text().splitlines()
    detailed=result["phase"]=="profile"
    samples={s.index:s for s in (Sample(*map(int,l.split()[1:])) for l in
             (path/"toca-sound.txt").read_text().splitlines()[1:]) if s.phase==1}
    markers=xruns(lines,device["pid"],first,last,samples)
    if len(samples)!=(last-first+1 if detailed else 2):
        raise ValueError("wrong race sampling coverage")
    race=result["audio"]["race"]
    levels=depth(list(samples.values()),detailed=detailed)
    if levels["xruns"]!=race["xruns"] or markers[last]-markers[first]!=race["xruns"]:
        raise ValueError("different endpoint and logcat xrun totals")
    blocks=[]
    threads={b["first"]:b for b in result["minute"].get("threads",[])}
    for a in range(min(rows)+99,last,100):
        b=a+100
        profile=report(lines,a,b)
        block=interval(rows,bounded,a,b)
        if a>=first:
            block["xruns"]=samples[b].xruns-samples[a].xruns if detailed else markers[b]-markers[a]
            if profile["compute_passes"]!=result["minute"]["passes"][(a-first)//100]:
                raise ValueError(f"{a}: changed compute workload")
        if detailed:
            t=threads[a]
            block["threads"]={k:t[k] for k in ("main","render")}
            if a>=first:
                audio=t["audio"]
                if audio["xruns"]!=block["xruns"]: raise ValueError(f"{a}: inconsistent profile xruns")
                block.update(write_ms=audio["ns"]/1e8,max_gap_ms=audio["max_gap_ms"])
        block["timing"]=profile
        blocks.append(block)
    a=metrics["worst100_start"]
    if not first<=a<=last-100: raise ValueError("worst window outside measured drive")
    worst=interval(rows,bounded,a,a+100)
    if worst["wall_ms"]!=metrics["worst100_ms"]: raise ValueError("mismatched worst window")
    output=dict(name=path.name,phase=result["phase"],receipt=file_hash(path/"minute-v1.json"),
                native=meta["inputs"]["libpilot_sha256"],timer=result["minute"]["timer"],
                queue=levels,worst=worst,blocks=blocks,drain_host_ns=device["drain_host_ns"])
    if detailed:
        offsets=[dict(field=f,journal=samples[f].xruns,logcat=n,next_field=samples[f+1].xruns)
                 for f,n in markers.items() if n!=samples[f].xruns]
        if offsets: output["later_xrun_reads"]=offsets
        cpu={f:row for f,*row in (map(int,s.split()) for s in (path/"toca-cpu.txt").read_text().splitlines())}
        output["display"]=result["display"]
        windows=[(first,last),(a,a+100)]
        if minute.game=="toca2": windows.extend([(8700,8867),(9369,9417),(9547,9585),(10800,11300)])
        if minute.game=="toca3": windows.extend([(5500,5900),(6100,6300),(7500,7800)])
        output["windows"]=[]
        for start,end in windows:
            w=interval(rows,bounded,start,end)
            for j,name in ((0,"main"),(5,"render")):
                def counts(idx):
                    return dict(sorted(Counter(str(cpu[f][j+idx]) for f in range(start+1,end+1)
                                               if cpu[f][j+idx]!=-1).items()))
                w[name]=dict(cpu_ms=(cpu[end][j+1]-cpu[start][j+1])/1e6/(end-start),cores=counts(2),
                             changes=sum(cpu[f][j+2]!=cpu[f-1][j+2] for f in range(start+1,end+1)),
                             policy3=counts(3),policy7=counts(4))
            w["audio"]=panel(start,end,hz,rows,samples)
            output["windows"].append(w)
    return output


def run(folder,stage,*,noise=False):
    state=load(folder/"series.json")
    if "grid" in state or "loss" not in state: raise ValueError("use a protected short-grid minute")
    audit(folder,stage,reject_noise=noise)
    minute=Minute(state["game"],stage)
    workload_data,host_log=workload(stage,minute)
    source=folder/("rejected-noise-v1.json" if noise else "audit-v1.json")
    trials=[]
    supply=[]
    for r in load(source)["results"]:
        if r["phase"] in ("oracle","verify"): continue
        trial=measure(folder.parent/r["name"],r,minute,host_log)
        trials.append(trial)
        if noise and r["phase"]=="profile":
            from toca_supply import profile
            supply.append(profile(folder.parent/r["name"],minute.game,r,trial))
        print(r["name"],trial["worst"]["first"],trial["worst"]["wall_ms"],trial["queue"]["xruns"])
    if noise:
        if len(supply)!=2 or [t["phase"] for t in trials]!=["profile"]*2+["aa"]*6:
            raise ValueError("incomplete pre-pair diagnostics")
        target=folder/"noise-diagnostic-v1.json"
        save_audit(target,dict(diagnostic=True,rejection=file_hash(source),workload=workload_data,
                               trials=trials,supply=supply))
    else:
        target=folder/"pressure-v1.json"
        save_audit(target,dict(audit=file_hash(source),apk=state["apk"],host=minute.source,
                               workload=workload_data,trials=trials))
    print(target,file_hash(target))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--noise",action="store_true",help="Diagnose a rejected A/A series without creating a timing verdict")
    args=p.parse_args()
    run(args.folder.resolve(),args.stage,noise=args.noise)
