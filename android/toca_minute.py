"""Use the independent one-minute TOCA drive for SurfaceView, CPU and real audio trials."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

from android_rgb import compare_pngs
from armsx2_run import connection
from device_slot import phone
from motegi_device import foreground
from ordered_live import ROUTES,check_sensor,condition,condition_limits,condition_policy
from ordered_series import screen
from osc_increment import temporary_road
from pilot_manifest import build_inputs,file_hash
from rig_report import paired_noise,save_audit
from run_pilot import HERE,REPOS
from sound_audit import (GRID_APKS,PLACE_APKS,SPLIT_APKS,SAMPLE_APKS,SERIAL,SELECTOR,
                         TIMED,MINUTE_TAPES,PRESENT_ARMS,Sample)
from sound_profile import panel
from sound_series import archive,command,gates,inputs,load,trial
from timing_report import report
from toca_distance import digest,moving
from toca_grid import Grid,twenty
from toca_race_clock import minute_clock
from toca_resources import before_conditioning,guard
import toca_split
import toca_affinity
import toca_origins
import toca_samples
from verify_install import check


HOST={"toca2":("dtm","lanes-v2.json","5cb4f7a45d9c0afd92064363a5f370d507c868f94e90d44730706f2a6e9b30f9"),
      "toca3":("osc","audit.json","621619cfd74ff341840a209e7c61ae1881e27b62e23499a376e954fd33e61c57")}
PLAN=[("oracle",2),("verify",3),("profile",3)]+[("clean",3)]*3
# One pass per physical submit, excluding diagnostic readbacks. Reconstructed
# from all submit serials in the fixed tape by toca_demand.py.
PASSES={"toca2":[100]*30,
        "toca3":[200]*6+[127,156,156,100,136,142]+[100]*5+[187,192,100,100,129,200,100,100,100,151]+[200]*9}


def schedule(split,worker=False):
    if split and worker: raise ValueError("use a worker comparison or a qualified worker entry")
    return toca_split.PLAN if split else [(phase,cell,worker and phase!="oracle") for phase,cell in PLAN]


def threads(text,rows,first,last,sound,hz):
    """Keep actual core residency samples separate from policy-frequency observations."""
    data={}
    for (f,row),line in zip(rows.items(),text.splitlines(),strict=True):
        i,*values=map(int,line.split())
        if i!=f or len(values)!=10: raise ValueError("incomplete TOCA CPU fields")
        for j in (0,5):
            wall,cpu,core,mid,prime=values[j:j+5]
            if (wall<row[3 if j else 1] or cpu<=0 or core not in range(8) or
                    f<last and wall>=rows[f+1][2 if j else 1] or
                    data and cpu<=data[f-1][j+1] or
                    any(v!=-1 and (f%8 or v<=0) for v in (mid,prime))):
                raise ValueError(f"{f}: invalid CPU boundary")
        data[f]=values
    samples={s.index:s for s in (Sample(*map(int,line.split()[1:])) for line in sound.splitlines()[1:])
             if s.phase==1}
    out=[]
    for a in range(min(rows)+99,last,100):
        b=a+100
        block=dict(first=a,end=b,wall_ms=(rows[b][1]-rows[a][1])/1e8)
        for j,name in ((0,"main"),(5,"render")):
            def histogram(offset):
                return dict(sorted(Counter(str(data[f][j+offset]) for f in range(a+1,b+1)
                                           if data[f][j+offset]!=-1).items()))
            block[name]=dict(cpu_ms=(data[b][j+1]-data[a][j+1])/1e8,cores=histogram(2),
                             policy3=histogram(3),policy7=histogram(4))
        if a>=first: block["audio"]=panel(a,b,hz,rows,samples)
        out.append(block)
    return out


class Minute:
    def __init__(self,game,stage,grid=None):
        self.game=game
        self.grid=grid
        if grid:
            if grid.game!=game: raise ValueError("different long-grid game")
            folder,name,expected=grid.folder,"distance-v1.json",grid.receipt
            self.tape,sha=grid.tape,grid.sha
            checkpoint,first,last,hz=grid.checkpoint,grid.first,grid.last,grid.hz
        else:
            key,name,expected=HOST[game]
            folder=stage/"ordered-host"/f"{key}-distance-v1-60s"
            self.tape,sha=folder/"author/rig-recorded.txt",MINUTE_TAPES[game]
            checkpoint,first,_,hz=ROUTES[game]
            last=first+60*hz
        self.window=checkpoint,first,last,hz
        if file_hash(folder/name)!=expected or file_hash(self.tape)!=sha:
            raise ValueError("wrong host recording")
        source=load(folder/name)
        self.matched=source["matched"]
        if (source["game"]!=game or not source["moving"] or not moving(self.matched["motion"]) or
                self.matched["inputs"]!=sha or
                [self.matched[k] for k in ("first","end","hz","fields","sio2","race_frames")]!=
                [first,last,hz,last-checkpoint,last-checkpoint,(last-first)*(48000//hz)]):
            raise ValueError("unverified minute of motion")
        fixed=folder/"fixed"
        for file in ("rig-fields.txt","rig-polls.txt","spu2.txt","launch.json","host.log"):
            if file_hash(fixed/file)!=source["sources"]["fixed"][file]:
                raise ValueError("changed host replay: "+file)
        self.host={}
        for line in (fixed/"rig-fields.txt").read_text().splitlines():
            row=[float(x) if 6<=i<=9 else int(x) for i,x in enumerate(line.split())]
            self.host[row[0]]=row[4:10]
        if list(self.host)!=list(range(checkpoint+1,last+1)) or digest(list(self.host.values()))!=self.matched["guest"]:
            raise ValueError("changed recorded clocks, pose or delivery")
        if grid:
            self.passes=grid.passes(first,last)
        self.source=expected

    def verify(self,path,run,original,reference,phase,mode,shared,text):
        m,rows,pad,metrics=run
        game=self.game
        checkpoint,first,last,hz=self.window
        grid=self.grid
        route=dict(original["route"],limit=last)
        route["rig-input.txt"]=self.matched["inputs"]
        route_id=hashlib.sha256(json.dumps(route,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        if (m["route"]!=route or m["route_id"]!=route_id or m["scale"]!=1 or m["observed"]!=original["observed"]
                or m["inputs"]!=dict(original["inputs"],libpilot_sha256=m["inputs"]["libpilot_sha256"])
                or "recording_sha256" in m or list(rows)!=list(self.host) or
                (route!=grid.route if grid else not self.tape.read_bytes().startswith((reference/"rig-input.txt").read_bytes()))):
            raise ValueError("wrong minute producer")
        for f,r in rows.items():
            expected=self.host[f]
            if r[4]!=expected[0] or r[6:10]!=expected[2:] or mode and r[5]!=expected[1]:
                raise ValueError(f"{f}: minute pose, dispatch or guest clock mismatch")
        packets=[]
        for f,line in zip(range(checkpoint,last),(path/"rig-polls.txt").read_text().splitlines(),strict=True):
            index,t,packet=line.split()
            if (int(index)!=f or not packet.startswith("ff79") or
                    not (rows[f][1] if f>checkpoint else 0)<=int(t)<rows[f+1][1]):
                raise ValueError(f"{f}: incomplete minute SIO2")
            packets.append(packet)
        if digest(packets)!=self.matched["wire"]: raise ValueError("different minute inputs on the wire")
        coverage=m["ordered"]
        if mode and coverage!=dict(self.matched["coverage"],device=coverage["device"]):
            raise ValueError("different graphics work from host")
        if coverage["device"]!=shared.setdefault("limits",coverage["device"]):
            raise ValueError("changed GPU limits")
        out=dict(host=self.source,route=route_id,fields=last-first,wire=self.matched["wire"],
                 sources={p:file_hash(path/p) for p in ("rig-fields.txt","rig-polls.txt","timing.log","runtime-waits.txt")})
        if m["apk"] in TIMED:
            clock=(path/"toca-race-clock.txt").read_text()
            out["timer"]=grid.clock(clock,rows) if grid else minute_clock(game,clock,rows)
            out["sources"].update({p:file_hash(path/p) for p in ("launch.log","result.txt","toca-race-clock.txt")})
        if grid:
            for col,key in ((1,"max_field_ms"),(10,"max_present_gap_ms")):
                out[key]=max(rows[f][col]-rows[f-1][col] for f in range(first+1,last+1))/1e6
        shots=set()
        if phase in ("oracle","verify"):
            shots={*range(checkpoint+50,last,50),last-1}
            if last%500==0: shots.add(last)
            names={f"test-{n}.png" for n in shots}
            if {p.name for p in path.glob("*.png")}!=names: raise ValueError("incomplete minute pictures")
            extent=(511,511 if game=="toca2" else 447)
            if phase=="oracle":
                shared["oracle"]=path
                out["images"]={n:file_hash(path/n) for n in sorted(names)}
                if grid:
                    # Different laps, HUD and checkpoint. The new mode 0 pictures
                    # are the reference, not a match against the original route.
                    from osc_picture import phone_scanlines
                    for n in names: phone_scanlines(path/n,*extent)
                    return out
                prefix=[f"test-{n}.png" for n in range(checkpoint+50,ROUTES[game][2],50)]
                rgb=compare_pngs(reference,path,prefix,extent,subset=True)
            else:
                rgb=compare_pngs(shared["oracle"],path,names,extent)
            out["rgb"]=dict(reference=rgb["reference"],pictures=len(rgb["pictures"]),worst=rgb["worst_outside"])
        if mode:
            counts=report(text.splitlines(),first,last,blocks=True)["pass_blocks"]
            counts=[n-sum(f<shot<=f+100 for shot in shots) for f,n in zip(range(first,last,100),counts,strict=True)]
            expected=self.passes if grid else PASSES[game]
            total=sum(expected) if grid else last-first+coverage.get("ring",{}).get("cuts",0)-(300 if game=="toca3" else 0)
            if (counts!=expected or min(counts)<100 or sum(counts)!=total or
                    counts!=shared.setdefault("passes",counts)):
                raise ValueError(f"different minute compute-pass boundaries: {counts}")
            out["passes"]=counts
        if phase=="profile":
            out["threads"]=threads((path/"toca-cpu.txt").read_text(),rows,first,last,
                                   (path/"toca-sound.txt").read_text(),hz)
        return out


def entry(results,*,producer=None):
    if [(r["phase"],r["cell"]) for r in results]!=PLAN: raise ValueError("incomplete minute trials")
    if producer is not None and (producer not in SERIAL or any(
            r.get("worker") is not False or r.get(producer) is not (r["phase"]!="oracle") or
            set(r).intersection(SERIAL)!={producer} for r in results)):
        raise ValueError("wrong qualified serial entry arm")
    if results[0].get("worker",False) or len({r.get("worker",False) for r in results[1:]})!=1:
        raise ValueError("mixed minute entry producers")
    checks=[]
    for r in results[-3:]:
        race=r["audio"]["race"]
        timer=r["minute"].get("timer")
        if timer and timer["wall_ns"]!=race["wall_ns"]: raise ValueError("race and audio clocks differ")
        drift=timer["drift_pct"] if timer else None
        speed=r["metrics"]["speed_pct"]
        clean=(speed>=98 and drift is not None and drift<1 and race["accepted"]==race["frames"]==2880000 and
               race["active"]==race["calls"]==90000 and not (race["shorts"] or race["errors"] or race["xruns"])
               and r["profile"]["worst_ms"]<=100)
        checks.append(dict(name=r["name"],speed_pct=speed,drift_pct=drift,xruns=race["xruns"],passed=clean))
    return dict(checks=checks,passed=all(r["passed"] for r in checks))


def qualification(root,game,stage,source):
    """Rebuild the decision before using a worker in an entry series."""
    source=source.resolve()
    if source.parent!=root or not re.fullmatch(r"toca-split-\d{8}-\d{6}",source.name):
        raise ValueError("expected a local split comparison")
    state=load(source/"series.json")
    if (state["game"]!=game or state["apk"]!=SPLIT_APKS[game] or "entry" in state or
            not state["complete"] or not audit(source,stage)["promote"]):
        raise ValueError("worker has not passed the paired comparison")
    return dict(name=source.name,decision=file_hash(source/"worker-decision-v1.json"))


def serial_qualification(root,game,stage,source):
    """Rebuild a completed serial comparison before selecting any candidate for entry."""
    source=source.resolve()
    match=re.fullmatch(r"toca-([a-z0-9]+)-\d{8}-\d{6}",source.name)
    if source.parent!=root.resolve() or not match or game not in SERIAL.get(match[1],{}):
        raise ValueError("expected a local serial comparison")
    producer=match[1]
    state=load(source/"series.json")
    decision=source/(producer+"-decision-v1.json")
    if (state["game"]!=game or state["apk"]!=SERIAL[producer][game] or state["complete"] is not True or
            set(state).intersection(SERIAL)!={producer} or set(state).intersection(("entry","grid","qualification")) or
            not decision.is_file() or not (source/"audit-v1.json").is_file()):
        raise ValueError("unqualified serial comparison")
    original=file_hash(decision)
    result=audit(source,stage)
    if (result.get("promote") is not True or original!=file_hash(decision) or
            load(decision)!=dict(audit=file_hash(source/"audit-v1.json"),**result)):
        raise ValueError("serial producer has not passed the paired comparison")
    return dict(name=source.name,producer=producer,decision=original)


def grid_qualification(root,game,stage,source):
    source=source.resolve()
    if source.parent!=root or not re.fullmatch(r"toca-grid-\d{8}-\d{6}",source.name):
        raise ValueError("expected a local long-grid entry")
    state=load(source/"series.json")
    if (state["game"]!=game or state["apk"]!=GRID_APKS[game] or state.get("grid")!=60 or
            not state["complete"] or not audit(source,stage)["passed"]):
        raise ValueError("the long grid has not passed three minutes")
    return dict(name=source.name,audit=file_hash(source/"audit-v1.json"))


def grid_plan(grid):
    if grid.seconds not in (60,1200): raise ValueError("invalid grid duration")
    return [("endurance",3,False)] if grid.seconds==1200 else schedule(False)


def serial_proof(stage,minute,variant):
    if variant=="fixed":
        from toca_fixed_device import clearance
        return clearance(stage,minute)
    if variant=="bundle":
        from toca_bundle_device import clearance
        return clearance(stage,minute)
    if variant=="position":
        from toca_position_device import clearance
        return clearance(stage,minute)
    if variant=="normal":
        from toca_normal_device import clearance
        return clearance(stage,minute)
    if variant=="recip":
        from toca_recip_device import clearance
        return clearance(stage,minute)
    if variant=="ram":
        from toca_ram_device import clearance
        return clearance(stage,minute)
    if variant=="role":
        from toca_role_device import clearance
        return clearance(stage,minute)
    if variant=="hint":
        from toca_hint_device import clearance
        return clearance(stage,minute)
    if variant=="group":
        from toca_group_device import clearance
        return clearance(stage,minute)
    if variant=="box":
        from toca_box_device import clearance
        return clearance(stage,minute)
    if variant=="path1":
        from toca_scan import clearance
        return clearance(stage,minute)
    if variant in ("leaf","matrix","clip","esum"):
        from toca_leaf_device import clearance
        return clearance(stage,minute,matrix=variant=="matrix",clip=variant=="clip",esum=variant=="esum")
    if variant not in ("burst","stream","unpack"): raise ValueError("unrecognized serial comparison")
    return toca_split.unpack_clearance(stage,minute,stream=variant=="stream",burst=variant=="burst")


def trials(grid,split,worker,place,serial=False,*,samples=False,qualified=False):
    if qualified:
        if not serial or grid or split or worker or place or samples: raise ValueError("use a qualified serial entry")
        return [(p,c,False,None,p!="oracle") for p,c in PLAN]
    if samples:
        if grid or split or worker or place or serial: raise ValueError("use a dedicated serial sampling minute")
        return [(p,c,False,None,None) for p,c in PLAN[:3]]
    if grid and (split or worker): raise ValueError("grid recordings require serial geometry")
    if place or serial:
        if grid or split or worker or place and serial: raise ValueError("use one serial minute comparison")
        if place: return [(p,c,False,"7" if prime else "auto",None) for p,c,prime in toca_split.PLACE_PLAN]
        return [(p,c,False,None,fast) for p,c,fast in toca_split.PLACE_PLAN]
    plan=grid_plan(grid) if grid else schedule(split,worker)
    return [(p,c,w,None,None) for p,c,w in plan]


def audit(folder,stage,*,reject_noise=False):
    state=load(folder/"series.json")
    game=state["game"]
    root=folder.parent
    digest=state["apk"]
    apk=archive(root,game,digest,minute=True)
    if (digest in GRID_APKS.values())!=("grid" in state): raise ValueError("wrong grid APK")
    grid=Grid(game,stage,state["grid"]) if "grid" in state else None
    minute=Minute(game,stage,grid)
    protected=digest==SPLIT_APKS[game]
    probe=("origins" if digest==toca_origins.APKS[game] else "samples" if digest==SAMPLE_APKS[game] else None)
    samples=bool(probe)
    sampler=toca_origins if probe=="origins" else toca_samples
    if set(state).intersection(("samples","origins"))!=({probe} if samples else set()):
        raise ValueError("wrong sampling APK")
    place_v2=digest in toca_affinity.APKS.values()
    place=place_v2 or digest in PLACE_APKS.values()
    if place!=("placement" in state): raise ValueError("wrong placement APK")
    variant=next((k for k,builds in SERIAL.items() if game in builds and digest==builds[game]),None)
    if set(state).intersection(SERIAL)!=({variant} if variant else set()):
        raise ValueError("wrong serial producer APK")
    arm={variant:True} if variant else {probe:True} if samples else {}
    split=protected and "entry" not in state
    worker=state.get("entry")=="worker"
    qualified=bool(variant and "entry" in state)
    if grid:
        long=grid.seconds==1200
        prefix="toca-twenty" if long else "toca-grid"
        if (not re.fullmatch(prefix+r"-\d{8}-\d{6}",folder.name) or "geometry" in state or
                state.get("entry")!="serial" or long!=("qualification" in state) or
                long and state["qualification"]!=grid_qualification(root,game,stage,root/state["qualification"]["name"])):
            raise ValueError("unmatched endurance entry")
    elif samples:
        if (not re.fullmatch("toca-"+probe+r"-\d{8}-\d{6}",folder.name) or
                any(k in state for k in ("geometry","entry","qualification")) or
                state[probe]!=sampler.MAPS[game]):
            raise ValueError("different sampling plan or symbol map")
        checked=sampler.module(apk,digest,state[probe])
    elif variant:
        prefix="toca-entry-" if qualified else "toca-"
        if (not re.fullmatch(prefix+variant+r"-\d{8}-\d{6}",folder.name) or "geometry" in state or
                qualified!=("qualification" in state) or
                state[variant]!=serial_proof(stage,minute,variant)):
            raise ValueError("wrong serial comparison or host clearance")
        if qualified:
            proof=state["qualification"]
            if (state["entry"]!=variant or proof.get("producer")!=variant or
                    proof!=serial_qualification(root,game,stage,root/proof["name"])):
                raise ValueError("different serial entry decision")
    elif place:
        prefix="toca-place-v2" if place_v2 else "toca-place"
        if (not re.fullmatch(prefix+r"-\d{8}-\d{6}",folder.name) or state["placement"]!=["auto","7"]
                or any(k in state for k in ("geometry","entry","qualification"))):
            raise ValueError("wrong placement plan")
    elif protected:
        if (not re.fullmatch(("toca-split" if split else "toca-entry")+r"-\d{8}-\d{6}",folder.name)
                or not split and state["entry"] not in ("serial","worker")
                or worker!=("qualification" in state)):
            raise ValueError("wrong protected minute plan")
        if worker:
            proof=state["qualification"]
            if proof!=qualification(root,game,stage,root/proof["name"]):
                raise ValueError("changed worker decision")
    elif any(k in state for k in ("geometry","loss","entry","qualification")):
        raise ValueError("unexpected worker or loss instrumentation")
    plan=trials(grid,split,worker,place,bool(variant),samples=samples,qualified=qualified)
    if reject_noise:
        if (not (split or place or variant) or len(plan)!=17 or
                any(phase!="aa" for phase,*_ in plan[5:11]) or
                {p.name for p in folder.glob("trial-*")}!={f"trial-{i:02}.{ext}" for i in range(1,12)
                                                           for ext in ("condition","log")} or
                (folder/"audit-v1.json").exists() or any(folder.glob("*-decision-*.json"))):
            raise ValueError("not a comparison stopped at the A/A gate")
        plan=plan[:11]
    sensors={f"trial-{i:02}.condition" for i in range(1,len(plan)+1)}
    if protected or grid or place or variant or samples: sensors.add("loss.condition")
    if (state["complete"] is reject_noise or type(state["complete"])!=bool or
            state["host"]!=minute.source or len(state["runs"])!=len(plan)
            or len(set(state["runs"]))!=len(plan) or state["condition"]!=condition_policy(cool_retry=True)
            or {p.name for p in folder.glob("*.condition")}!=sensors):
        raise ValueError("incomplete or duplicated minute series")
    if "screen_origin" in state:
        prior=state["screen_origin"]
        if not split or (prior,state["screens"])!=toca_split.screen_origin(root,root/prior["name"],game):
            raise ValueError("wrong pre-launch graphics source")
    controls=gates(root,state)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    ready,maximum=condition_limits(state["condition"])
    shared={}
    if protected or grid or place or variant or samples:
        challenge_grid=Grid(game,stage,60) if grid else None
        challenge_controls=challenge_grid.controls(controls) if grid else controls
        if (protected and state["geometry"]!=toca_split.clearance(stage,minute) or
                state["loss"]!=toca_split.challenge(folder,game,challenge_controls,native,grid=challenge_grid,
                                                     place=place,**({"place_v2":True} if place_v2 else arm))
                or load(folder/"loss-v1.json")!=dict(apk=digest,screens=state["screens"],native=native,challenge=state["loss"])
                or state["loss"]["name"] in state["runs"]):
            raise ValueError("unverified split worker controls")
        shared["tokens"]={state["loss"]["token"]}
    if grid: controls=grid.controls(controls)
    results=[]
    for i,((phase,cell,worker,core,fast),name,sha) in enumerate(zip(plan,state["runs"],state["conditions"],strict=True),1):
        sample=folder/f"trial-{i:02}.condition"
        check_sensor(sample,ready)
        lines=sample.with_suffix(".log").read_text(errors="replace").splitlines()
        if (file_hash(sample)!=sha or not re.fullmatch(r"run-\d{8}-\d{6}",name)
                or lines.count(f"{game} {digest} {name}")!=1):
            raise ValueError("wrong minute run or preflight")
        result=trial(root/name,phase,cell,digest,native,controls,shared,maximum,minute=minute,
                     worker=worker,core=core,**({SELECTOR[variant]:fast} if variant else {}))
        if load(root/name/"minute-v1.json")!=result: raise ValueError("changed minute evidence")
        results.append(result)
    out=dict(series=file_hash(folder/"series.json"),results=results)
    if reject_noise:
        from toca_reject import noise
        return noise(folder,apk,game,out)
    comparison=split or place or bool(variant and not qualified)
    if comparison:
        decision=toca_split.decision(game,results,place=place,**arm)
        out["comparison"]=decision["timing"]
    elif samples:
        decision=out["diagnostic"]=sampler.diagnosis(folder,results,minute,checked)
    elif grid and grid.seconds==1200:
        decision=out["continuous"]=twenty(results[0])
    else: decision=out["entry"]=entry(results,producer=variant)
    save_audit(folder/"audit-v1.json",out)
    if comparison:
        name=("placement" if place else variant or "worker")+"-decision-v1.json"
        save_audit(folder/name,dict(audit=file_hash(folder/"audit-v1.json"),**decision))
    print(folder,decision,flush=True)
    return decision


@phone()
def series(args):
    game=args.game
    root=HERE.parents[1]/REPOS[game]/"local/android"
    grid=Grid(game,args.stage,1200 if args.twenty_from else 60) if args.grid or args.twenty_from else None
    variant=next((k for k in SERIAL if getattr(args,k)),None)
    qualified=serial_qualification(root,game,args.stage,args.serial_from) if args.serial_from else None
    if qualified: variant=qualified["producer"]
    probe="origins" if args.origins else "samples" if args.samples else None
    sampler=toca_origins if args.origins else toca_samples
    arm={variant:True} if variant else {probe:True} if probe else {}
    selector=SELECTOR.get(variant)
    builds=(GRID_APKS if grid else toca_affinity.APKS if args.place else toca_origins.APKS if args.origins else
            SAMPLE_APKS if args.samples else SERIAL.get(variant,SPLIT_APKS))
    args.archive=builds[game]
    apk=archive(root,game,args.archive,minute=True)
    minute=Minute(game,args.stage,grid)
    mode,reference,live,refs=inputs(root,game,args.archive)
    native=build_inputs(apk,game,args.stage,joint_vu=game=="toca3")
    if (native["staged_archives_sha256"]!=live["inputs"]["staged_archives_sha256"] or
            minute.matched["coverage"]["counters"]["mode"]!=mode):
        raise ValueError("different minute guest or renderer")
    proof=qualification(root,game,args.stage,args.worker_from) if args.worker_from else None
    grid_proof=grid_qualification(root,game,args.stage,args.twenty_from) if args.twenty_from else None
    producer=serial_proof(args.stage,minute,variant) if variant else None
    if probe: sampler.module(apk,args.archive,sampler.MAPS[game])
    adb=connection(args)
    foreground(adb)
    prefix=("toca-twenty" if grid_proof else "toca-grid" if grid else "toca-place-v2" if args.place else
            "toca-entry-"+variant if qualified else
            "toca-"+(variant or probe) if variant or probe else "toca-split" if args.split else "toca-entry")
    folder=root/time.strftime(prefix+"-%Y%m%d-%H%M%S")
    folder.mkdir()
    print(folder,flush=True)
    policy=condition_policy(cool_retry=True)
    ready,maximum=condition_limits(policy)
    state=dict(game=game,apk=args.archive,host=minute.source,screens=[],condition=policy,conditions=[],runs=[],complete=False)
    if grid: state["grid"]=grid.seconds
    elif args.place: state["placement"]=["auto","7"]
    elif variant: state[variant]=producer
    elif probe: state[probe]=sampler.MAPS[game]
    else: state["geometry"]=toca_split.clearance(args.stage,minute)
    if not args.split and not args.place and not variant and not probe: state["entry"]="worker" if proof else "serial"
    if proof: state["qualification"]=proof
    if qualified: state.update(entry=variant,qualification=qualified)
    if grid_proof: state["qualification"]=grid_proof
    def save():
        (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    def verify(ref):
        before_conditioning()
        path=screen(adb,ref,PRESENT_ARMS[game],False,archive=args.archive,verify_only=True,cool_retry=True)
        state["screens"].append(path.name)
        save()
    if args.after_graphics:
        state["screen_origin"],state["screens"]=toca_split.screen_origin(root,args.after_graphics,game)
        save()
    else:
        if game=="toca3":
            with temporary_road(adb,*refs): verify(refs[0])
        else: verify(refs[0])
        verify(refs[-1])
    controls=gates(root,state)
    challenge_grid=Grid(game,args.stage,60) if grid else None
    challenge_controls=challenge_grid.controls(controls) if grid else controls
    if grid: controls=grid.controls(controls)
    shared={}
    try:
        before_conditioning()
        foreground(adb)
        if "Success" not in adb("install","-r",apk): raise RuntimeError("minute install failed")
        log=folder/"loss.log"
        condition(adb,log.with_suffix(".condition"),ready)
        cmd=command(args,reference,0,"oracle",2)
        cmd[cmd.index("--inputs")+1]=str(challenge_grid.tape if grid else minute.tape)
        cmd+=["--toca-endurance","60"] if grid else ["--toca-minute"]
        if args.place: cmd+=["--toca-core","auto"]
        if variant: cmd+=["--toca-"+selector,"0"]
        with log.open("x") as stream:
            subprocess.run([*cmd,"--toca-lost"],stdout=stream,stderr=subprocess.STDOUT,check=True)
        state["loss"]=toca_split.challenge(folder,game,challenge_controls,native["libpilot_sha256"],
                                           grid=challenge_grid,place=args.place,**({"place_v2":True} if args.place else arm))
        save_audit(folder/"loss-v1.json",dict(apk=args.archive,screens=state["screens"],
                   native=native["libpilot_sha256"],challenge=state["loss"]))
        shared["tokens"]={state["loss"]["token"]}
        save()
        print(state["loss"]["name"],"injected loss drained",flush=True)
        aa=[]
        plan=trials(grid,args.split,bool(proof),args.place,bool(variant),samples=bool(probe),qualified=bool(qualified))
        for i,(phase,cell,worker,core,fast) in enumerate(plan,1):
            before_conditioning()
            log=folder/f"trial-{i:02}.log"
            state["conditions"].append(condition(adb,log.with_suffix(".condition"),ready))
            save()
            guard()
            cmd=command(args,reference,0 if phase=="oracle" else mode,phase,cell)
            cmd[cmd.index("--inputs")+1]=str(minute.tape)
            if worker: cmd.append("--geometry")
            if core: cmd+=["--toca-core",core]
            if fast is not None: cmd+=["--toca-"+selector,str(int(fast))]
            cmd+=["--toca-endurance",str(grid.seconds)] if grid else ["--toca-minute"]
            with log.open("x") as stream:
                subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT,check=True)
            name,=re.findall(r"^"+game+" "+args.archive+r" (run-\d{8}-\d{6})$",log.read_text(errors="replace"),re.M)
            state["runs"].append(name)
            save()
            result=trial(root/name,phase,cell,args.archive,native["libpilot_sha256"],controls,shared,maximum,
                         minute=minute,worker=worker,core=core,**({selector:fast} if selector else {}))
            save_audit(root/name/"minute-v1.json",result)
            print(name,phase,result["metrics"]["speed_pct"],result.get("audio",{}).get("race",{}).get("xruns"),flush=True)
            if phase=="aa":
                aa.append(result["metrics"]["wall_ms"])
                if len(aa)==6 and paired_noise(aa,True)>=5: raise ValueError("unstable serial VIF1 control")
    finally:
        check(adb,game,True)
    state["complete"]=True
    save()
    audit(folder,args.stage)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--game",choices=HOST)
    group.add_argument("--audit",type=Path)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--split",action="store_true",help="Run matched serial/worker tests with a surface loss challenge")
    mode.add_argument("--place",action="store_true",help="Compare serial scheduling with EE on core 7")
    mode.add_argument("--unpack",action="store_true",help="Compare stock and specialized serial VIF1 writes")
    mode.add_argument("--stream",action="store_true",help="Compare stock and fused serial VIF1 processing")
    mode.add_argument("--burst",action="store_true",help="Compare stock and the serial VIF1 length and launch paths")
    mode.add_argument("--bundle",action="store_true",help="Compare verified adjacent VIF1 sequences with stock")
    mode.add_argument("--leaf",action="store_true",help="Compare stock and shadow-verified VU1 packet code")
    mode.add_argument("--matrix",action="store_true",help="Compare stock and the bounded VU1 position schedule")
    mode.add_argument("--clip",action="store_true",help="Compare stock and the multi-kick VU1 clipping loops")
    mode.add_argument("--box",action="store_true",help="Compare stock and World Tour VU0 corners")
    mode.add_argument("--esum",action="store_true",help="Compare stock and World Tour VU1 timed sums")
    mode.add_argument("--recip",action="store_true",help="Compare guarded VF00.w divisions in sampled VU1 programs")
    mode.add_argument("--normal",action="store_true",help="Compare integer cleanup in sampled VU1 programs")
    mode.add_argument("--position",action="store_true",help="Compare full-lane affine positions in sampled VU1 programs")
    mode.add_argument("--fixed",action="store_true",help="Compare the two sampled VU1 fixed-point output formats")
    mode.add_argument("--path1",action="store_true",help="Compare the stock scanner and complete silent PATH1 packets")
    mode.add_argument("--group",action="store_true",help="Compare immediate and grouped serial GIF publication")
    mode.add_argument("--hint",action="store_true",help="Compare the same EE producer with and without Android performance hints")
    mode.add_argument("--role",action="store_true",help="Compare stock and serial VIF1 and render-ring role checks")
    mode.add_argument("--ram",action="store_true",help="Compare direct RAM in the sampled generated EE units")
    mode.add_argument("--samples",action="store_true",help="Sample the two serial CPU clocks on the protected profile only")
    mode.add_argument("--origins",action="store_true",help="Classify external PCs and local return sites on a dedicated profile")
    mode.add_argument("--worker-from",type=Path,help="Use a promoted split comparison for a worker entry")
    mode.add_argument("--serial-from",type=Path,help="Recheck a promoted serial comparison, then run three clean minutes")
    mode.add_argument("--grid",action="store_true",help="Qualify the long grid with three clean minutes")
    mode.add_argument("--twenty-from",type=Path,help="Recheck a passing grid entry, then run one continuous 20-minute race")
    p.add_argument("--after-graphics",type=Path,help="Recheck the pre-launch TOCA 3 split controls")
    p.add_argument("--reject",choices=("native","activity","profile","focus","range","timeout","affinity","noise","runner","memory"),help="Reconstruct an interrupted minute control")
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--adb",default="adb")
    p.add_argument("--port",default="5038")
    args=p.parse_args()
    if args.after_graphics and (args.game!="toca3" or not args.split):
        p.error("only the unstarted TOCA 3 split has reusable graphics evidence")
    if args.place and args.game not in toca_affinity.APKS:
        p.error("use the pinned TOCA 2 placement build")
    if args.box and args.game!="toca3":
        p.error("the VU0 corner comparison requires TOCA 3 World Tour")
    if args.esum and args.game!="toca3":
        p.error("the timed ESUM comparison requires TOCA 3 World Tour")
    if args.audit and (args.split or args.worker_from or args.serial_from or args.grid or args.twenty_from or args.place or args.samples or args.origins or
                       any(getattr(args,k) for k in SERIAL)):
        p.error("the audit derives its plan from the series")
    if args.reject:
        from toca_reject import reject
        if not args.audit: p.error("--reject requires --audit")
        if args.reject=="noise": audit(args.audit.resolve(),args.stage,reject_noise=True)
        else: reject(args.audit.resolve(),args.stage,args.reject,Minute(load(args.audit/"series.json")["game"],args.stage))
    elif args.audit: audit(args.audit.resolve(),args.stage)
    else: series(args)
