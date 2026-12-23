"""Reconstruct the Motegi presentation chain without treating a queue callback as display time."""
import argparse
from bisect import bisect_right
from collections import namedtuple
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import mean,median

from android_rgb import compare_pngs
from motegi_device import CEILINGS,LAYER,SURFACES,aliases,check_preflight,protocol
from ordered_series import settings
from pilot_manifest import build_inputs,file_hash,observed
from rig_report import check_pad,match_images,quantile,records
from run_pilot import ROUTES
from timing_report import report


START,END=6300,7000
PICTURES=range(START+1,END+1)
Frame=namedtuple("Frame","f before queued back pending done cap drain drained acquire acquired prepare "
                 "submit submitted present returned complete fence finished signature width height format scale "
                 "status handoff commands draws t0 t1 t2 t3")
Audio=namedtuple("Audio","calls frames accepted shorts errors ns written played xruns state status position timestamp before after")
CASES=((1,2),(0,2),(0,1),(1,1),(2,1),(3,1),(3,2),(2,2))
REFERENCE="run-20261221-020320"


def load(path):
    return json.loads(path.read_text())


def sequence(background=False):
    # The picture comparison is independent of the instrumented and clean schedules.
    for mode in (1,0) if background else (1,0,2,3): yield "verify",mode,2
    for phase in ("profile","clean"):
        for order in (CASES,CASES[::-1],CASES[4:]+CASES[:4]):
            for mode,depth in order:
                if not background or mode<2: yield phase,mode,depth


def journal(text,mode,depth,detail,rows):
    frames={}
    sound=[]
    anchors=[]
    previous=previous_tick=0
    for line in text.splitlines():
        kind,*parts=line.split()
        nums=list(map(int,parts))
        if kind=="F":
            r=Frame(*nums)
            f=r.f
            edge=f in (START,END)
            if f!=START+len(frames) or f>END or sound: raise ValueError("repeated or missing picture")
            host=rows[f]
            if (r.cap!=(0 if edge else depth) or not 0<=r.done<=min(r.pending,r.cap) or
                not 0<=r.pending<=depth+1 or not 0<r.before<=r.queued<=r.back<=host[1] or
                not previous<=host[2]<=r.drain<=r.drained<=r.acquire<=r.acquired<=r.prepare<=r.submit
                <=r.submitted<=host[3] or r.before>host[2] or (r.width,r.height,r.scale)!=(640,480,1) or
                not r.format or not r.signature or not 0<r.draws<r.commands):
                raise ValueError(f"{f}: broken Motegi queue or render timestamps")
            if mode:
                if not (r.status in (1,2) and r.handoff==1 and
                        r.submitted<=r.present==host[10]<=r.returned<=host[3]):
                    raise ValueError(f"{f}: surface failure {r.status} / {r.handoff}")
            elif any((r.status,r.handoff,r.present,r.returned,host[10])):
                raise ValueError(f"{f}: offscreen picture reached a surface")
            if edge:
                if not host[3]<=r.fence<=r.finished<=r.back: raise ValueError("missing boundary wait")
            elif r.fence or r.finished:
                raise ValueError(f"{f}: blocking poll inside the measurement")
            if detail:
                if (not previous_tick<=r.t0<r.t1<=r.t2<r.t3 or not r.t0 or
                        r.complete<r.submitted or (edge and r.complete>r.finished)):
                    raise ValueError(f"{f}: invalid timestamps or callback")
                previous_tick=r.t3
            elif any((r.t0,r.t1,r.t2,r.t3,r.complete)):
                raise ValueError("unexpected full-rate timestamp probe")
            frames[f]=r
            previous=host[3]
        elif kind=="A":
            if nums[0]!=len(sound): raise ValueError("duplicate audio record")
            sound.append(Audio(*nums[1:]))
        elif kind=="C":
            i,a,b,t0,t1=nums
            if (not detail or i!=len(anchors)//5 or i!=len(sound)-1 or not 0<a<b or not 0<t0<=t1 or
                anchors and (a<anchors[-1][1] or t0<anchors[-1][3])):
                raise ValueError("invalid calibration")
            anchors.append((a,b,t0,t1))
        else: raise ValueError("unknown Motegi record")
    if len(frames)!=END-START+1 or len(sound)!=2 or len(anchors)!=10*int(detail):
        raise ValueError("incomplete Motegi receipt")
    if detail and not (frames[START].finished<=anchors[0][0]<anchors[4][1]<=frames[START].back and
                       frames[START].t3<=anchors[0][2]<=anchors[4][3]<=frames[START+1].t0 and
                       frames[END].finished<=anchors[5][0] and frames[END].t3<=anchors[5][2]):
        raise ValueError("calibration inside the race")
    return frames,sound,anchors


def audio(mode,sound):
    if mode!=3:
        if any(any(a) for a in sound): raise ValueError("unexpected AAudio output")
        return None
    a,b=sound
    delta=Audio(*(v-u for u,v in zip(a,b,strict=True)))
    if (a.state!=4 or b.state!=4 or min(a[:10])<0 or min(delta[:10])<0 or not delta.calls or not delta.played or
            delta.accepted!=delta.written or not 0<a.before<=a.after<b.before<=b.after or
            any(x.status>0 or not x.status and (x.position<0 or x.timestamp<=0) for x in sound) or
            not 0<delta.accepted<=delta.frames or delta.shorts+delta.errors>delta.calls or
            (not delta.shorts and not delta.errors and delta.accepted!=delta.frames)):
        raise ValueError(f"unverified AAudio frames: {sound}")
    result=dict(zip(Audio._fields[:9],delta[:9],strict=True))
    result["timestamp_status"]=[a.status,b.status]
    if not a.status and not b.status:
        if delta.position<=0 or delta.timestamp<=0: raise ValueError("non-advancing AAudio presentation clock")
        result.update(timestamp_frames=delta.position,timestamp_ms=delta.timestamp/1e6,
                      timestamp_frames_per_s=delta.position*1e9/delta.timestamp)
    result.update(frames_per_field=delta.accepted/(END-START),write_ms=delta.ns/(END-START)/1e6)
    return result


def gpu(frames,anchors,tick):
    """Bound a common clock offset with measured intervals, including one tick of quantization."""
    if not math.isfinite(tick) or tick<=0: raise ValueError("uncalibrated GPU")
    spans=[frames[f] for f in PICTURES]
    lower=max([a-t0*tick-tick for a,b,t0,t1 in anchors]+[r.submit-r.t0*tick-tick for r in spans])
    upper=min([b-t1*tick+tick for a,b,t0,t1 in anchors]+[r.complete-r.t3*tick+tick for r in spans])
    result=dict(compute_ms=mean(r.t1-r.t0 for r in spans)*tick/1e6,
                blit_ms=mean(r.t3-r.t2 for r in spans)*tick/1e6,
                between_ms=mean(r.t2-r.t1 for r in spans)*tick/1e6,
                notification_ms=mean(r.complete-r.submitted for r in spans)/1e6,
                continuous_offset=lower<=upper)
    if lower>upper: return result
    result["offset_ns"]=[lower,upper]
    # Overlap with earlier, not current, work. Keep both guaranteed and
    # possible overlap, and never charge this time a second time to a field.
    for key in ("acquire","post","submit","present"):
        low=high=0
        contributors={}
        for row in spans:
            a,b={"acquire":(row.acquire,row.acquired),"post":(row.queued,row.back),
                 "submit":(row.submit,row.submitted),"present":(row.present,row.returned)}[key]
            if not a: continue
            # Only include compute and the blit themselves, not gaps between commands.
            for f in range(row.f-1,START,-1):
                previous=frames[f]
                if previous.t3*tick+upper<=a: break
                for kind,t0,t1 in (("compute",previous.t0,previous.t1),("blit",previous.t2,previous.t3)):
                    guaranteed=max(0,min(b,t1*tick+lower)-max(a,t0*tick+upper))
                    possible=max(0,min(b,t1*tick+upper)-max(a,t0*tick+lower))
                    low+=guaranteed
                    high+=possible
                    if guaranteed:
                        k=(f,kind)
                        contributors[k]=contributors.get(k,0)+guaranteed
        top=sorted(contributors,key=contributors.get,reverse=True)[:5]
        result[key+"_previous_gpu_ms"]=[v/len(spans)/1e6 for v in (low,high)]
        result[key+"_sources"]=[dict(picture=f,kind=k,ms=contributors[f,k]/1e6,
                                     signature=frames[f].signature) for f,k in top]
    return result


def display(marks,frames,polls):
    """A desired time joins a present only if it lies inside that unique host call."""
    if [v[0] for v in marks]!=[*range(6200,7001,100),7001]:
        return dict(verified=False,reason="incomplete layer snapshots")
    edges=(6551,6563,6601,6613)
    if all(len(data)==1 for _,data in marks):
        return layer_history(marks,frames,polls,LAYER,PICTURES,edges)
    if any(frames[f].handoff!=1 for f in PICTURES):
        return dict(verified=False,reason="incomplete Motegi handoff")
    return alias_history(marks,frames,polls,LAYER,PICTURES,edges,exact=True)


def alias_history(marks,frames,polls,component,pictures,edges,*,exact):
    """Keep the original wrapper and both Android 15 aliases; require just one full join."""
    common=set.intersection(*(set(data) for _,data in marks))
    wrappers=[s for s in common if component in s and len(aliases(s))==3]
    if len(wrappers)!=1 or set(aliases(wrappers[0]))!=common or any(set(d)!=common for _,d in marks):
        return dict(verified=False,reason="ambiguous or changing SurfaceView name")
    histories={}
    for name in sorted(common):
        data=[[f,{name:d[name]}] for f,d in marks]
        item=layer_history(data,frames,polls,component,pictures,edges)
        item["complete_join"]=item.pop("verified")
        item["history_rows"]=[max(0,len(d[name])-1) for _,d in data]
        histories[name]=item
    if not exact:
        return dict(verified=False,reason="outer presentation bounds only",histories=histories)
    names=[name for name,h in histories.items() if h["complete_join"]]
    if len(names)!=1 or histories[names[0]]["history_rows"]!=[127]*len(marks):
        return dict(verified=False,reason="incomplete or ambiguous presentation history",histories=histories)
    name,=names
    from sound_profile import trace
    rows={f:[f,0,0,frames[f].returned,*([0]*6),frames[f].present] for f in pictures}
    details=trace([data[name] for _,data in marks],rows,polls,edges)
    if details["matched"]!=len(pictures) or details["poll_to_actual"]["p95_ms"]!=histories[name]["sio2_to_next_present_p95_ms"]:
        raise ValueError("unmatched compositor and input clocks")
    return dict(verified=True,layer=name,displayed=len(pictures),histories=histories,trace=details)


def layer_history(marks,frames,polls,component,pictures,edges):
    layers=set.intersection(*(set(data) for _,data in marks))
    if len(layers)!=1:
        return dict(verified=False,reason="missing or ambiguous Motegi layer")
    layer,=layers
    if component not in layer or "SurfaceView" not in layer: raise ValueError("unrelated layer")
    present=[frames[f].present for f in pictures]
    matched={}
    preceding=None
    intervals=set()
    for _,data in marks:
        lines=data[layer]
        if not lines or not lines[0].isdigit() or not int(lines[0]):
            return dict(verified=False,reason="no layer refresh period")
        intervals.add(int(lines[0]))
        history=set()
        for line in lines[1:]:
            if not line.strip(): continue
            desired,actual,ready=map(int,line.split())
            if min(desired,actual,ready)<=0 or max(desired,actual,ready)>=2**63-1: continue
            history.add((desired,actual,ready))
            i=bisect_right(present,desired)-1
            if i<0: continue
            f=pictures[i]
            if desired>frames[f].returned: continue
            if ready>actual or desired>actual or matched.setdefault(f,actual)!=actual:
                return dict(verified=False,reason="conflicting SurfaceFlinger times")
        if not history or preceding is not None and not history.intersection(preceding):
            return dict(verified=False,reason="missing or discontinuous layer history")
        preceding=history
    ticks=[matched[f] for f in sorted(matched)]
    if not ticks or any(t<=s for s,t in zip(ticks,ticks[1:])):
        return dict(verified=False,reason="no unique presentation clock")
    delay=[(matched[f+1]-t)/1e6 for f,t in polls.items() if f+1 in matched]
    steer=[(matched[f+1]-polls[f])/1e6 for f in edges if f+1 in matched]
    if not delay or min(delay)<0: raise ValueError("invalid SIO2 to display ordering")
    return dict(verified=len(matched)==len(pictures),layer=layer,displayed=len(matched),
                unmatched=[f for f in pictures if f not in matched],refresh_ns=sorted(intervals),
                sio2_to_next_present_p95_ms=quantile(delay,.95),steer_edges_ms=steer)


def trial(path,phase,mode,depth,apk,native,reference,base,*,background=False):
    if background and mode>=2: raise ValueError("SurfaceView needs a foreground activity")
    m,rows,pad,metrics=records(path)
    stats=(path/"runtime-waits.txt").read_text(errors="replace")
    timing=(path/"timing.log").read_text()
    raw=path/"motegi.txt"
    events=path/"motegi-display.json"
    cfg=m["motegi"]
    verify=phase=="verify"
    detail=phase=="profile"
    cmd=m["command"]
    if (cmd[:4]!=["shell","am","instrument","-w"] or cmd[-1]!="org.pipeknight.rre.pilot/org.pipeknight.mobile.Probe"
            or (len(cmd)-5)%3 or set(cmd[4:-1:3])!={"-e"} or len(set(cmd[5:-1:3]))!=(len(cmd)-5)//3):
        raise ValueError("invalid instrument command")
    args=dict(zip(cmd[5:-1:3],cmd[6:-1:3],strict=True))
    token=args.pop("motegiLaunch",None)
    if token is not None and (background or not re.fullmatch("[0-9a-f]{24}",token)):
        raise ValueError("wrong Motegi activity launch id")
    if bool(token)!=base.setdefault("shell_launch",bool(token)):
        raise ValueError("mixed Motegi launch protocols")
    pins=dict(limit=END,fastUntil=5500,motegi=mode,flight=depth,motegiDetail=int(detail),motegiBackground=int(background),
              worker=1,native32=1,rig=1,waits=int(verify),clean=int(not verify),drive=0,rigState=0,geometry=0,
              submit=0,raster=0,point=0,quad=0,trace=0,record=0,sample=0,bench=0,dtm=0,strips=-1,tile=0)
    steps=",".join(str(v) for row in ROUTES["rre"]["steps"] for v in row)
    if (args!=dict({k:str(v) for k,v in pins.items()},pad=steps) or
            cfg!=dict(mode=mode,depth=depth,detail=detail,background=background,sha256=file_hash(raw),display_sha256=file_hash(events)) or
            m["variant"]!="motegi" or m["apk"]!=apk or m["surface"]!=SURFACES[mode] or m["audio"]!=(mode==3) or
            m["inputs"]!=dict(reference["inputs"],libpilot_sha256=native) or
            any(m[k]!=reference[k] for k in ("game","route","route_id","scale")) or
            m["observed"]!=observed(timing,stats) or any(m["observed"][k]!=v for k,v in reference["observed"].items()
                                                     if k!="present") or not m["observed"]["present"] or
            ("[wait-stats]" in stats)!=verify):
        raise ValueError("wrong Motegi build, settings, route or driver")
    entry,=[s for s in stats.splitlines() if s.startswith("[motegi] ")]
    tags=dict(v.split("=") for v in entry.split()[1:])
    tick=float(tags.pop("tick"))
    if {k:int(v) for k,v in tags.items()}!=dict(mode=mode,depth=depth,detail=int(detail),first=START,last=END,invalid=0):
        raise ValueError("unmatched Motegi host receipt")
    data=load(events)
    if token:
        seen=base.setdefault("launch_ids",set())
        if (token in seen or data["requested_pid"]!=data["pid"] or
                set(data["activity"])!={"Motegi created","Motegi surface 640x480 true","Motegi focus true"}):
            raise ValueError("missing or reused Motegi activity")
        seen.add(token)
    launch="background" if background else "foreground"
    receipt=(path/"result.txt").read_text().splitlines()
    release=[v for v in receipt if v.startswith("INSTRUMENTATION_RESULT: motegiRelease=")]
    if bool(release)!=base.setdefault("held",bool(release)) or ("release" in data)!=bool(release):
        raise ValueError("mixed or incomplete Motegi snapshot protocol")
    if release and (not token or release!=[f"INSTRUMENTATION_RESULT: motegiRelease={token}"] or
                    data["release"]!=dict(token=token,after=m["after"])):
        raise ValueError("unverified Motegi foreground snapshot")
    if (data["errors"] or data["launch"]!=launch or f"INSTRUMENTATION_RESULT: pid={data['pid']}" not in receipt or
            f"INSTRUMENTATION_RESULT: launch={launch}" not in receipt or "INSTRUMENTATION_RESULT: acquireErrors=0" not in receipt
            or not background and any(data["snapshots"][k]["wakefulness"]!="Awake" for k in ("before","after"))):
        raise ValueError("incomplete or inactive Motegi activity")
    controls=settings([data["snapshots"],m])
    if controls!=base.setdefault("controls",controls): raise ValueError("device controls changed")
    preflight=path/"preflight.txt"
    if preflight.exists()!=base.setdefault("preflight",preflight.exists()) or preflight.exists()!=("motegi_preflight" in m):
        raise ValueError("mixed or missing Motegi preflight")
    if preflight.exists():
        if (background or file_hash(preflight)!=m["motegi_preflight"] or
                (controls["policy3_max_khz"],controls["policy7_max_khz"])!=CEILINGS):
            raise ValueError("unmatched Motegi launch controls")
        check_preflight(preflight.read_text())
    frames,sound,anchors=journal(raw.read_text(),mode,depth,detail,rows)
    if mode==3 and not (rows[START][1]<=sound[0].before<=sound[0].after<rows[START+1][1] and
                         rows[END][1]<=sound[1].before):
        raise ValueError("audio sampled outside the two boundaries")
    profile=report(timing.splitlines(),START,END)
    if (not profile["gpu_timestamp_supported"] or not math.isclose(tick,profile["gpu_tick_ns"],rel_tol=1e-7)
            or not verify and profile["compute_passes"]!=len(PICTURES)
            or abs(profile["wall_ms"]-metrics["wall_ms"])>.02):
        raise ValueError("different field or pass boundaries")
    if len(pad)!=len(PICTURES) or [f for f,_ in pad]!=list(range(START,END)):
        raise ValueError("incomplete Motegi polls")
    for f,hexdata in pad:
        lx=168 if 6551<=f<6563 else 88 if 6601<=f<6613 else 128
        check_pad(bytes.fromhex(hexdata),(0,lx,128,255 if f<=6550 else 0,0))
    polls={int(f):int(t) for f,t,v in map(str.split,(path/"rig-polls.txt").read_text().splitlines())
           if START<=int(f)<END}
    work=[(r.f,r.format,r.commands,r.draws,r.signature) for r in frames.values()]
    for key,value in (("pad",pad),("cycles",[r[4] for r in rows.values()]),("display_work",work),
                      ("batches",metrics["mobile_batches"])):
        if value!=base.setdefault(key,value): raise ValueError("different Motegi "+key)
    shots={p.name for p in path.glob("test-*.png")}
    if verify:
        # The steering tape changes after 6500; use the first steered run for 6999.
        common=("test-6000.png","test-6500.png")
        if shots!={*common,"test-6999.png"}: raise ValueError("incomplete Motegi images")
        compare_pngs(path.parent/REFERENCE,path,common,(512,448),subset=True)
        prior=base.setdefault("picture_source",path)
        if path!=prior: compare_pngs(prior,path,shots,(512,448))
    elif shots: raise ValueError("readback in timing run")
    spans=[frames[f] for f in PICTURES]
    images=list(map(int,(path/"rig-images.txt").read_text().splitlines()))
    if mode==1:
        fifo=match_images(rows,images)
        metrics["steer_buffer_ms"]=[(fifo[f+1]-polls[f])/1e6 for f in (6551,6563,6601,6613)]
    elif images: raise ValueError("unexpected ImageReader output")
    else:
        metrics.pop("acquisition_error",None)
    metrics.update(main_cpu_ms=profile["main_cpu_ms"],render_cpu_ms=profile["render_cpu_ms"],
                   drain_ms=mean(r.drained-r.drain for r in spans)/1e6,
                   acquire_ms=mean(r.acquired-r.acquire for r in spans)/1e6 if mode else None,
                   submit_ms=mean(r.submitted-r.submit for r in spans)/1e6,
                   present_ms=mean(r.returned-r.present for r in spans)/1e6 if mode else None,
                   queue_limit_ms=mean(r.back-r.queued for r in spans)/1e6,
                   waited=sum(r.pending>r.cap for r in spans),
                   boundary_gpu_wait_ms=(frames[END].finished-frames[END].fence)/1e6,
                   suboptimal=sum(r.status==2 for r in spans),
                   sio2_to_submit_p95_ms=quantile([(r.submitted-polls[r.f-1])/1e6 for r in spans],.95))
    result=dict(name=path.name,mode=mode,depth=depth,phase=phase,launch=launch,metrics=metrics,audio=audio(mode,sound),
                presentation=m["observed"]["present"],controls=controls,
                work_sha256=hashlib.sha256(json.dumps(work).encode()).hexdigest())
    if detail:
        result["gpu"]=gpu(frames,anchors,tick)
        if mode>=2: result["display"]=display(data["marks"],frames,polls)
    return result


def audit(folder):
    state=load(folder/"series.json")
    root=folder.parent
    digest=state["apk"]
    binary=root/"private-controls"/digest[:12]/"rre-motegi.apk"
    if not binary.exists(): binary=root/binary.name
    if file_hash(binary)!=digest: raise ValueError("different Motegi APK")
    native=build_inputs(binary,"rre",None)["libpilot_sha256"]
    runs=state["runs"]
    background=state["background"]
    if (not state["complete"] or len(set(runs))!=len(runs) or state["reference"]!=REFERENCE or
            not isinstance(background,bool) or background!=folder.name.startswith("motegi-background-")):
        raise ValueError("missing, duplicate or mixed Motegi processes")
    base=protocol(binary,background)
    reference=load(root/REFERENCE/"run.json")
    results=[trial(root/name,*cell,digest,native,reference,base,background=background)
             for name,cell in zip(runs,sequence(background),strict=True)]
    cells={}
    for mode,depth in CASES:
        if background and mode>=2: continue
        rows=[r for r in results if (r["mode"],r["depth"])==(mode,depth)]
        clean=[r["metrics"] for r in rows if r["phase"]=="clean"]
        probes=[r for r in rows if r["phase"]=="profile"]
        values={k:median(r[k] for r in clean) for k in ("wall_ms","main_cpu_ms","render_cpu_ms","queue_limit_ms",
                "drain_ms","submit_ms","acquire_ms","present_ms","sio2_to_submit_p95_ms") if clean[0][k] is not None}
        values["compute_ms"]=median(r["gpu"]["compute_ms"] for r in probes)
        values["blit_ms"]=median(r["gpu"]["blit_ms"] for r in probes)
        values["aligned"]=all(r["gpu"]["continuous_offset"] for r in probes)
        if mode>=2: values["display_verified"]=all(r["display"]["verified"] for r in probes)
        cells[f"{mode}/{depth}"]=values
    out=dict(apk=digest,background=background,results=results,cells=cells)
    saved=folder/"audit.json"
    if saved.exists():
        if load(saved)!=out: raise ValueError("Motegi audit changed")
    else:
        saved.write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps(cells,indent=2))
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    audit(p.parse_args().folder.resolve())
