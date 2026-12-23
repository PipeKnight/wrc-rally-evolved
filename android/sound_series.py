"""Foreground TOCA steering: equal-work controls, SPU2 endpoint challenge and clean audio cost."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time
from types import SimpleNamespace

from armsx2_run import connection
from device_slot import phone
from gs_screen_audit import audit as screen_audit
from gs_series import ordered_receipt
from motegi_audit import alias_history,load
from motegi_device import ACTIVITY,check_preflight,foreground,launch_history,launch_lines,protocol
from ordered_live import (MAX_START_DECI_C,ROUTES,check_sensor,check_operating_range,condition,condition_limits,condition_policy,
                          feedback_coverage,steering_reference,tour_steering,verify_gate,verify_reference)
from ordered_series import ORDER,differences,driver_info,screen,settings
from osc_audit import audit as graphics
from osc_increment import temporary_road
from pilot_manifest import build_inputs,file_hash,observed
from rig_report import paired_noise,quantile,records,save_audit
from run_pilot import HERE,REPOS
from sound_audit import (GRID_APKS,TIMED,SPLIT_APKS,SAMPLE_APKS,PLACE_APKS,UNPACK_APKS,STREAM_APKS,LEAF_APKS,MATRIX_APKS,
                         BURST_APKS,CLIP_APKS,PATH1_APKS,SERIAL,FOREGROUND,LEGACY_APKS,
                         PRESENT_APKS,PRESENT_ARMS,check_vif1,endpoint,minute_apk,surface)
import toca_unpack
import toca_affinity
import toca_origins
from timing_report import report
from verify_install import check


# The live profile control pins the exact renderer command and path coverage.
CONTROLS={"toca2":(26,"021837","101242",["034607"]),
          "toca3":(15,"063549","102742",["063753","064220"])}
OPTIMIZED={"toca2":(43,"021837","144946",["034607","142300"]),
           "toca3":(47,"063549","141032",["063753","064220"])}
PLAN=[("verify",2),("verify",3),("profile",3)]+[("aa",2)]*6+[("paired",2+i) for i in ORDER]
DTM_SCREENS=("toca-sound-20261221-203211","313c9ce869850a97c5871eca89f6a0a11cfb288935e10b69dfb5a8cad624e941",
             ["ec159170b56f50c5b01626ade346ea3caf4f9c9af831d51fefc85e25aac98421",
              "1e212ff0b6b317fba1b6d38d24d1607153864a9780a89dd9fc193500ef5ccaca"])


def archive(root,game,digest,*,minute=False):
    if game not in CONTROLS or not (minute_apk(game,digest) if minute else digest in (PRESENT_APKS[game],LEGACY_APKS[game])):
        raise ValueError("invalid TOCA sound archive")
    apk=root/"private-controls"/digest[:12]/f"{game}-ordered.apk"
    driver=(22,True) if digest in FOREGROUND else (6,False)
    if file_hash(apk)!=digest or driver_info(apk)!=driver or not all(protocol(apk,False).values()):
        raise ValueError("wrong TOCA foreground archive")
    return apk


def inputs(root,game,digest):
    mode,steer,live,streams=(OPTIMIZED if digest in FOREGROUND else CONTROLS)[game]
    def run(stamp): return root/("run-20261221-"+stamp)
    return mode,run(steer),load(run(live)/"run.json"),list(map(run,streams))


def prior_graphics(root,source,game,digest):
    """Reuse only the two verified GS streams before the interrupted foreground launch."""
    name,series,hashes=DTM_SCREENS
    if (game!="toca2" or digest!=PRESENT_APKS[game] or source.resolve()!=root/name or
            file_hash(source/"series.json")!=series):
        raise ValueError("unmatched sound graphics source")
    prior=load(source/"series.json")
    if (prior["complete"] or prior["runs"] or prior["conditions"] or prior["game"]!=game or
            prior["apk"]!=digest or [file_hash(root/f/"series.json") for f in prior["screens"]]!=hashes):
        raise ValueError("changed sound graphics source")
    return dict(name=name,series=series,hashes=hashes),prior["screens"]


def gates(root,state):
    game=state["game"]
    if "graphics_source" in state:
        source=state["graphics_source"]
        if (source,state["screens"])!=prior_graphics(root,root/source["name"],game,state["apk"]):
            raise ValueError("unmatched reused sound screens")
    mode,reference,live,refs=inputs(root,game,state["apk"])
    arms=PRESENT_ARMS[game] if state["apk"] in FOREGROUND else [mode]
    folders=[]
    for ref,folder in zip(refs,state["screens"],strict=True):
        screen_path=root/folder
        if screen_path.resolve().parent!=root: raise ValueError("unrelated graphics evidence")
        raw=load(screen_path/"series.json")
        if (raw["reference"]!=ref.name or raw["apk"]!=state["apk"] or not raw.get("verify_only")
                or minute_apk(game,state["apk"]) and raw.get("cool_retry") is not True
                or list(map(int,raw["micro"]))!=[0,4,*arms]):
            raise ValueError("unmatched TOCA graphics controls")
        checked=screen_audit(screen_path)
        turn=mode==43 and ref==refs[-1]
        if mode==43: feedback_coverage(checked["coverage"][mode],"turn" if turn else "original")
        record=verify_gate(root,screen_path,state["apk"],mode,game,
                           road_marking=game=="toca3" and ref!=refs[-1],turn=turn)
        folders.append(screen_path)
    if game=="toca3": graphics(root/"run-20261221-063235",*folders,mode)
    return mode,reference,live,steering_reference(reference,game,record)


def display(game,marks,rows,polls,first,last,*,exact=False,edges=()):
    if [f for f,_ in marks]!=[*range(first-100,last+1,100),last+1]:
        return dict(verified=False,reason="incomplete layer snapshots")
    component=f"org.pipeknight.{game}.pilot/org.pipeknight.mobile.Motegi"
    pictures=range(first+1,last+1)
    # For legacy APKs row[3] is only the enclosing GS return bound.
    frames={f:SimpleNamespace(present=rows[f][10],returned=rows[f][3]) for f in pictures}
    return alias_history(marks,frames,polls,component,pictures,edges,exact=exact)


def check_output(sound,detail,endings,last_sample,shared):
    # The profile adds a field journal and a post-race challenge on the
    # same endpoint. Its detail flag is a capture setting, not a stream setting.
    config=sound["config"].copy()
    if (config.pop("detail")!=int(detail) or len(endings)!=1 or
            int(endings[0][1])!=int(last_sample[13]) or int(endings[0][0])<int(last_sample[15]) or
            config!=shared.setdefault("endpoint",config)):
        raise ValueError("different output device or final AAudio counters")


class MissingSurfaceEvent(ValueError):
    """The native surface alone does not establish a complete Activity launch."""


def check_activity(path,data,cell,*,callbacks=None):
    pid=data["pid"]
    token=data["release"]["token"]
    ready=f"Motegi ready {cell} 2 foreground"
    log=(path/"launch.log").read_text(errors="replace")
    observers=[line for line in log.splitlines() if "PS2Pilot: observer-" in line]
    if observers or "observer" in data:
        if (observers!=[data.get("observer")] or log.splitlines()[0]!=observers[0] or
                not re.search(r"\s\d+\s+\d+\s+I\s+PS2Pilot\s*: observer-"+re.escape(token)+r"$",observers[0])):
            raise ValueError("unmatched launch observer")
    events=[label for _,label in launch_lines(log,pid)]
    start="Motegi waiting "+token
    drained="Motegi drained "+token
    if not events or events[0]!=start or events[-2:]!=[ready,drained]:
        raise ValueError("unmatched Activity launch or release")
    if "waiting_replay" in data or "waiting_echo" in data:
        if (callbacks is None or data.get("waiting_replay")!=next(launch_lines(log,pid))[0] or
                "waiting_echo" in data and data["waiting_echo"] is not True):
            raise ValueError("unmatched waiting replay")
    seen=events[1:-2]
    source=data.get("activity_source")
    if callbacks is not None:
        # The in-process callback trace must be complete, even when logcat
        # retained only a subsequence. Reject extra or contradictory events.
        key="INSTRUMENTATION_RESULT: tocaCallbacks="
        traces=[s.removeprefix(key) for s in (path/"result.txt").read_text().splitlines() if s.startswith(key)]
        if len(traces)!=1: raise ValueError(f"{path.name}: expected one tocaCallbacks trace, got {len(traces)}")
        header,*entries=traces[0].split("|")
        previous=0
        for expected,record in zip(ACTIVITY,entries,strict=True):
            stamp,label=record.split(":",1)
            if not previous<int(stamp)<callbacks or "Motegi "+label!=expected:
                raise ValueError("different Activity callback or timestamp")
            previous=int(stamp)
        if ("observer" not in data or header!=f"{pid}:{token}" or source is not None or "replay" in data or
                seen!=data.get("activity",[]) or seen!=[v for v in ACTIVITY if v in seen]):
            raise ValueError("unmatched Activity callback trace")
        return
    if source=="logcat-replay":
        seen=launch_history("\n".join(data["replay"]),pid,token,ready,seen)
    elif source is not None or "replay" in data:
        raise ValueError("unexpected Activity event source")
    if seen!=data["activity"]: raise ValueError("different Activity journal")
    if seen==[ACTIVITY[0],ACTIVITY[2]]: raise MissingSurfaceEvent("missing Activity surface event")
    if seen!=list(ACTIVITY): raise ValueError("incomplete or duplicated Activity events")


def trial_command(live,last,mode,verify,cell,detail,token,*,worker=False,core=None,unpack=None,leaf=None,path1=None,
                  group=None,hint=None,role=None,ram=None,bundle=None):
    expected=live["command"].copy()
    if worker: expected[expected.index("geometry")+1]="1"
    expected[expected.index("limit")+1]=str(last)
    expected[expected.index("ordered")+1]=str(mode)
    expected[expected.index("clean")+1]=str(int(not verify))
    expected[expected.index("waits")+1]=str(int(verify))
    anchor=expected.index("ordered")+2
    expected[anchor:anchor]=["-e","tocaSound",str(cell),"-e","soundDetail",str(int(detail)),"-e","motegiLaunch",token]
    arms=[(label,flag) for label,flag in (("tocaUnpack",unpack),("tocaLeaf",leaf),("tocaPath1",path1),
                                          ("tocaGroup",group),("tocaHint",hint),("tocaRole",role),
                                          ("tocaRam",ram),("tocaBundle",bundle)) if flag is not None]
    if arms:
        game=live["game"]
        label,fast=arms[0]
        if (type(fast)!=bool or len(arms)!=1 or worker or core is not None or
                game not in PRESENT_ARMS or
                (mode,cell) not in ((0,2),(PRESENT_ARMS[game][1],3)) or not mode and (fast or not verify or detail)):
            raise ValueError("unmatched serial producer arm")
        i=expected.index("motegiLaunch")+2
        expected[i:i]=["-e",label,str(int(fast))]
    if core is not None:
        if (worker or core not in ("auto","7") or live["game"] not in PLACE_APKS or
                (mode,cell) not in ((0,2),(43,3)) or not mode and (core!="auto" or not verify)):
            raise ValueError("unmatched serial producer placement")
        i=expected.index("motegiLaunch")+2
        expected[i:i]=["-e","tocaCore",core]
    return expected


def placement(raw,core,window,shared,threads):
    """Verify all producer boundaries, including the lead-in, before pricing a placement."""
    checkpoint,first,last,_=window
    line,=[s for s in raw.splitlines() if s.startswith("[toca-place]")]
    tag,start,end,prime,allowed,cores=line.split()
    mask=int(allowed)
    if (tag!="[toca-place]" or (int(start),int(end))!=(checkpoint+1,last) or
            core not in ("auto","7") or prime!=str(int(core=="7")) or
            not 128<mask<=255 or len(cores)!=last-checkpoint or not re.fullmatch("[0-7]+",cores) or
            any(not mask&(1<<int(c)) for c in set(cores)) or core=="7" and set(cores)!={"7"} or
            mask!=shared.setdefault("producer_mask",mask)):
        raise ValueError("missing or different producer affinity")
    # A default thread can migrate between the profile sample and sched_getcpu.
    for block in threads:
        counts=block["main"]["cores"]
        if (any(not mask&(1<<int(c)) for c in counts) or core=="7" and counts!={"7":100}):
            raise ValueError("contradictory CPU placement samples")
    race=cores[first-checkpoint:]
    return dict(mask=mask,lead_in=dict(Counter(cores[:first-checkpoint])),race=dict(Counter(race)),
                changes=sum(a!=b for a,b in zip(race,race[1:])))


def aborted_profile(path,digest,native,controls,shared,maximum):
    """Prove an interrupted renderer from a matching process, thread and exit record."""
    mode,reference,live,base=controls
    game=live["game"]
    m=load(path/"run.json")
    data=load(path/"sound-display.json")
    pid=data["pid"]
    token=m["command"][m["command"].index("motegiLaunch")+1]
    check_preflight((path/"preflight.txt").read_text())
    cfg=dict(mode=3,detail=True,preflight=file_hash(path/"preflight.txt"),
             display_sha256=file_hash(path/"sound-display.json"))
    power=dict(before=m["before"],after=data["snapshots"]["before"])
    check_operating_range(power,maximum)
    if (m["game"]!=game or m["apk"]!=digest or m["variant"]!="ordered" or m["surface"]!="SurfaceView" or
            m["route_id"]!=base[0]["route_id"] or m["route"]!=base[0]["route"] or not m["audio"] or
            m["inputs"]!=dict(base[0]["inputs"],libpilot_sha256=native) or m["sound"]!=cfg or
            file_hash(path/"rig-input.txt")!=file_hash(reference/"rig-input.txt") or
            m["command"]!=trial_command(live,ROUTES[game][2],mode,False,3,True,token) or
            not re.fullmatch("[0-9a-f]{24}",token) or token in shared["tokens"] or
            "after" in m or "release" in data or data["launch"]!="foreground" or data["requested_pid"]!=pid or
            data["errors"]!=["missing Motegi drain marker"] or settings([power])!=shared["device"] or
            (path/"sound-audit.json").exists()):
        raise ValueError("unmatched or already drained foreground profile")
    events=[label for _,label in launch_lines((path/"launch.log").read_text(),pid)]
    if (events!=["Motegi waiting "+token,*ACTIVITY,"Motegi ready 3 2 foreground","Motegi focus false"] or
            data["activity"]!=list(ACTIVITY) or (path/"result.txt").read_text().splitlines()!=
            ["INSTRUMENTATION_RESULT: shortMsg=Process crashed.","INSTRUMENTATION_CODE: 0"]):
        raise ValueError("missing foreground interruption")
    report=load(path/"exit-info-v1.json")
    crash,=report["crash"]
    info,=report["exit"]
    hit=re.search(rf"\s{pid}\s+(\d+) F libc\s*: Fatal signal 6 \(SIGABRT\).* in tid (\d+) .* pid {pid} ",crash)
    if (not hit or hit[1]!=hit[2] or report["pid"]!=pid or
            not any(f" pid={pid} " in s for s in info) or
            not any(f"process=org.pipeknight.{game}.pilot reason=5 (APP CRASH(NATIVE))" in s and
                    s.endswith("status=6") for s in info)):
        raise ValueError("unmatched Android exit reason")
    text=(path/"timing.log").read_text()
    fields=list(map(int,re.findall(rf"\s{pid}\s+{hit[1]} I PS2Pilot: render field=(\d+) ",text)))
    if (not fields or fields!=list(range(fields[0],fields[-1]+1,100)) or
            not ROUTES[game][1]<=fields[-1]<ROUTES[game][2]):
        raise ValueError("missing render thread evidence")
    names=("run.json","timing.log","launch.log","exit-info-v1.json","result.txt","sound-display.json")
    return dict(name=path.name,pid=pid,tid=int(hit[1]),last_render_marker=fields[-1],signal=6,
                files={k:file_hash(path/k) for k in names})


def unseen_launch(path,digest,native,controls,shared,maximum,phase,cell):
    """A launch timeout with no observed request supplies no timing or audio data."""
    mode,reference,live,base=controls
    m=load(path/"run.json")
    game=live["game"]
    token=m["command"][m["command"].index("motegiLaunch")+1]
    check_preflight((path/"preflight.txt").read_text())
    check_operating_range(dict(m,after=m["before"]),maximum)
    lines=(path/"result.txt").read_text().splitlines()
    pid,=[s.split("=")[1] for s in lines if s.startswith("INSTRUMENTATION_RESULT: pid=")]
    cfg=dict(mode=cell,detail=phase=="profile",preflight=file_hash(path/"preflight.txt"),
             display_sha256=file_hash(path/"sound-display.json"))
    if (not pid.isdigit() or int(pid)<=0 or lines!=[
            "INSTRUMENTATION_RESULT: failure=java.lang.IllegalStateException: Motegi launch, focus or 640x480 surface timed out",
            f"INSTRUMENTATION_RESULT: pid={pid}","INSTRUMENTATION_CODE: 1"] or
            m["game"]!=game or m["apk"]!=digest or m["sound"]!=cfg or m["audio"]!=(cell==3) or
            m["variant"]!="ordered" or m["surface"]!="SurfaceView" or "after" in m or
            m["route_id"]!=base[0]["route_id"] or m["route"]!=base[0]["route"] or
            m["inputs"]!=dict(base[0]["inputs"],libpilot_sha256=native) or
            m["command"]!=trial_command(live,ROUTES[game][2],mode,phase=="verify",cell,phase=="profile",token) or
            not re.fullmatch("[0-9a-f]{24}",token) or token in shared.get("tokens",set()) or
            file_hash(path/"rig-input.txt")!=file_hash(reference/"rig-input.txt") or
            load(path/"sound-display.json")!=dict(marks=[],snapshots={},errors=[],launch="foreground") or
            (path/"timing.log").stat().st_size or any((path/k).exists() for k in
            ("launch.log","rig-fields.txt","sound-audit.json","toca-sound.txt","rig-surface.txt"))):
        raise ValueError("unmatched launch timeout")
    return dict(name=path.name,pid=int(pid),manifest=file_hash(path/"run.json"),
                result=file_hash(path/"result.txt"),display=cfg["display_sha256"])


def trial(path,phase,cell,digest,native,controls,shared,maximum=MAX_START_DECI_C,*,minute=None,worker=False,core=None,
          unpack=None,leaf=None,path1=None,group=None,hint=None,role=None,ram=None,bundle=None):
    mode,reference,live,base=controls
    run=records(path)
    m,rows,pad,metrics=run
    game=m["game"]
    checkpoint,first,last,hz=ROUTES[game]
    grid=minute.grid if minute else None
    diagnostic=digest in toca_affinity.APKS.values()
    if (core is not None)!=(diagnostic or digest in PLACE_APKS.values()):
        raise ValueError("different placement APK")
    burst=digest==BURST_APKS[game]
    stream=digest==STREAM_APKS[game]
    if (unpack is not None)!=(burst or stream or digest==UNPACK_APKS[game]):
        raise ValueError("different VIF1 comparison APK")
    matrix=digest==MATRIX_APKS[game]
    clip=digest==CLIP_APKS[game]
    box=digest in SERIAL.get("box",{}).values()
    esum=digest in SERIAL.get("esum",{}).values()
    recip=digest==SERIAL.get("recip",{}).get(game)
    normal=digest==SERIAL.get("normal",{}).get(game)
    position=digest==SERIAL.get("position",{}).get(game)
    fixed=digest==SERIAL.get("fixed",{}).get(game)
    if (leaf is not None)!=(matrix or clip or box or esum or recip or normal or position or fixed or digest==LEAF_APKS[game]):
        raise ValueError("different VU comparison APK")
    if (path1 is not None)!=(digest==PATH1_APKS[game]):
        raise ValueError("different PATH1 scanner APK")
    if (group is not None)!=(digest==SERIAL.get("group",{}).get(game)):
        raise ValueError("different serial ring APK")
    if (hint is not None)!=(digest==SERIAL.get("hint",{}).get(game)):
        raise ValueError("different scheduling APK")
    if (role is not None)!=(digest==SERIAL.get("role",{}).get(game)):
        raise ValueError("different serial role APK")
    if (ram is not None)!=(digest==SERIAL.get("ram",{}).get(game)):
        raise ValueError("different generated EE APK")
    if (bundle is not None)!=(digest==SERIAL.get("bundle",{}).get(game)):
        raise ValueError("different serial bundle APK")
    if bool(grid)!=(digest in GRID_APKS.values()):
        raise ValueError("different long-grid producer")
    if minute:
        checkpoint,first,last,hz=minute.window
        if phase=="oracle": mode=0
    if grid and (digest!=GRID_APKS[game] or grid.route!=m["route"] or
                 (grid.seconds==1200)!=(phase=="endurance") or phase!="oracle" and cell!=3):
        raise ValueError("wrong grid, duration or sound")
    verify=phase in ("verify","oracle")
    detail=phase=="profile"
    audio=cell==3
    check_operating_range(m,maximum)
    check_preflight((path/"preflight.txt").read_text())
    events=path/"sound-display.json"
    data=load(events)
    journal=path/"toca-sound.txt"
    cfg=dict(mode=cell,detail=detail,preflight=file_hash(path/"preflight.txt"),display_sha256=file_hash(events))
    if audio: cfg["sha256"]=file_hash(journal)
    exact=digest in FOREGROUND
    surface_path=path/"rig-surface.txt"
    cpu=path/"toca-cpu.txt"
    clock=path/"toca-race-clock.txt"
    timed=digest in TIMED
    if worker and (not minute or digest!=SPLIT_APKS[game] or not audio or not mode):
        raise ValueError("unqualified VIF1 worker")
    if cpu.exists()!=bool(minute and detail) or bool(minute)!=minute_apk(game,digest) or clock.exists()!=timed:
        raise ValueError("unexpected minute recording or thread journal")
    if minute and detail: cfg["cpu_sha256"]=file_hash(cpu)
    if timed: cfg["clock_sha256"]=file_hash(clock)
    if (surface_path.exists()!=exact or m["observed"]["submit_worker"] or
            mode!=(0 if minute and phase=="oracle" else PRESENT_ARMS[game][int(exact)])):
        raise ValueError("unexpected surface instrumentation or mode")
    if exact:
        cfg["surface_sha256"]=file_hash(surface_path)
        bounded=surface(surface_path.read_text(),rows)
    token=data["release"]["token"]
    expected=trial_command(live,last,mode,verify,cell,detail,token,worker=worker,core=core,unpack=unpack,leaf=leaf,
                           path1=path1,group=group,hint=hint,role=role,ram=ram,bundle=bundle)
    receipt=(path/"result.txt").read_text().splitlines()
    pid=data["pid"]
    if (game!=live["game"] or m["command"]!=expected or m["sound"]!=cfg or journal.exists()!=audio or
            data["errors"] or data["launch"]!="foreground" or data["requested_pid"]!=pid or
            not re.fullmatch("[0-9a-f]{24}",token) or token in shared.setdefault("tokens",set()) or
            data["release"]["after"]!=m["after"] or (path/"rig-images.txt").stat().st_size or
            [v for v in receipt if v.startswith("INSTRUMENTATION_RESULT: motegiRelease=")]!=
            [f"INSTRUMENTATION_RESULT: motegiRelease={token}"] or
            any(receipt.count("INSTRUMENTATION_RESULT: "+v)!=1 for v in
                ("launch=foreground",f"motegiRelease={token}",f"pid={pid}","presented=0"))):
        raise ValueError("failed foreground, release, transfer or command check")
    check_activity(path,data,cell,callbacks=rows[checkpoint+1][1] if timed else None)
    shared["tokens"].add(token)
    device=settings([m,data["snapshots"]])
    if device["wakefulness"]!="Awake" or device!=shared.setdefault("device",device):
        raise ValueError("device controls changed")
    text=(path/"timing.log").read_text()
    raw=(path/"runtime-waits.txt").read_text(errors="replace")
    clio=grid and game=="toca3" and mode==47
    coverage=ordered_receipt(raw,mode,clio_end=last if clio else None)
    if not minute:
        if mode==43: feedback_coverage(coverage,"route",[r[5] for r in rows.values()])
        if mode==47: tour_steering(coverage,[r[5] for r in rows.values()])
    present=m["observed"]["present"]
    if (m["variant"]!="ordered" or m["apk"]!=digest or m["inputs"]["libpilot_sha256"]!=native or
            m["surface"]!="SurfaceView" or m["audio"]!=audio or m.get("joint_vu",False)!=(game=="toca3") or
            not present or present!=shared.setdefault("present",present) or m["observed"]!=observed(text,raw) or
            ("[wait-stats]" in raw)!=verify or not verify and any(path.glob("*.png")) or
            m["ordered"]!=coverage or mode and "upload" not in coverage or
            mode and game=="toca3" and coverage.get("epochs",{}).get("first")!=(checkpoint if clio else first) or
            coverage!=shared.setdefault("coverage" if mode else "oracle_coverage",coverage) or
            not minute and any(coverage[k]!=v for k,v in live["ordered"].items()) or
            rows[checkpoint+1][1]<=shared.get("end",0) or
            any(not rows[f][2]<=rows[f][10]<=rows[f][3] or rows[f-1][3]>rows[f][2] for f in range(first+1,last+1))):
        raise ValueError("different TOCA graphics, device, timing or build")
    shared["end"]=rows[last][3]
    original=dict(base[0],surface="SurfaceView",audio=audio,observed=dict(base[0]["observed"],present=present,vu_worker=worker))
    if not minute: verify_reference(path,run,reference,(original,*base[1:]),verify)
    profile=report(text.splitlines(),first,last)
    if (abs(profile["wall_ms"]-metrics["wall_ms"])>.01 or not profile["render_cpu_ms"] or
            not minute and not verify and profile["compute_passes"]!=(1739 if game=="toca3" else 1000) or
            len(pad)!=last-first or metrics["min_25_field_displacement"]<.5):
        raise ValueError("wrong field boundaries, GPU passes or steering")
    polls={int(f):int(t) for f,t,_ in map(str.split,(path/"rig-polls.txt").read_text().splitlines())
           if first<=int(f)<last}
    delays=[(rows[f+1][10]-polls[f])/1e6 for f in range(first,last)]
    if min(delays)<0: raise ValueError("surface handoff before guest input")
    metrics.pop("acquisition_error",None)
    metrics.update(speed_pct=100000/(hz*metrics["wall_ms"]),sio2_to_surface_call_p95_ms=quantile(delays,.95))
    result=dict(name=path.name,manifest=file_hash(path/"run.json"),phase=phase,cell=cell,
                metrics=metrics,profile=profile,device=device)
    if minute:
        result["minute"]=minute.verify(path,run,original,reference,phase,mode,shared,text)
        if grid and phase in ("verify","endurance"):
            from toca_grid import power
            result["power"]=power(data,device,rows,first,last,hz,probe=phase=="verify")
        elif "power" in data: raise ValueError("endurance telemetry in timing control")
        if core is not None:
            result["prime"]=core=="7"
            result["placement"]=placement(raw,core,minute.window,shared,result["minute"].get("threads",[]))
        elif "[toca-place]" in raw: raise ValueError("unexpected affinity change")
        if diagnostic:
            if native!=toca_affinity.NATIVE: raise ValueError("unverified placement library")
            check_vif1(raw,game)
            result["affinity"]=toca_affinity.receipt(text,pid,core,mask=result["placement"]["mask"])
        elif "affinity-v2" in text: raise ValueError("unexpected affinity diagnostic")
        if (stream or burst)!=("[toca-stream]" in raw) or burst!=("[toca-burst]" in raw):
            raise ValueError("unexpected serial stream or burst journal")
        if unpack is not None:
            check_vif1(raw,game)
            if stream or burst:
                import toca_burst,toca_stream
                counts=(toca_burst if burst else toca_stream).receipt(raw,game,unpack)
                result["burst" if burst else "stream"]=unpack
                result.update(fast_nops=counts["nops"],fast_writes=counts["writes"])
                if burst: result["fast_commands"]={k:counts[k] for k in ("cycles","fences","starts")}
            else:
                result["unpack"]=unpack
                result["fast_writes"]=toca_unpack.receipt(raw,game,unpack)
        elif "[toca-unpack]" in raw: raise ValueError("unexpected VIF1 fast path")
        if not recip and any(tag in raw for tag in ("[toca-recip]","[recip-program]","[recip-check]")):
            raise ValueError("unexpected VU1 reciprocal")
        if not normal and any(tag in raw for tag in ("[toca-normal]","[normal-program]","[normal-check]")):
            raise ValueError("unexpected VU1 cleanup")
        if not position and any(tag in raw for tag in ("[toca-position]","[position-")):
            raise ValueError("unexpected VU1 affine transform")
        if not fixed and any(tag in raw for tag in ("[toca-fixed]","[fixed-program]","[fixed-check]","[fixed-count]")):
            raise ValueError("unexpected VU1 output conversion")
        if fixed:
            import toca_fixed_device
            check_vif1(raw,game)
            result.update(fixed=leaf,vu_packet=toca_fixed_device.receipt(raw,game,leaf))
        elif position:
            import toca_position_device
            check_vif1(raw,game)
            result.update(position=leaf,vu_packet=toca_position_device.receipt(raw,game,leaf))
        elif normal:
            import toca_normal_device
            check_vif1(raw,game)
            result.update(normal=leaf,vu_packet=toca_normal_device.receipt(raw,game,leaf))
        elif recip:
            import toca_recip_device
            check_vif1(raw,game)
            result.update(recip=leaf,vu_packet=toca_recip_device.receipt(raw,game,leaf))
        elif box:
            import toca_box_device
            check_vif1(raw,game)
            result.update(box=leaf,vu_packet=toca_box_device.receipt(raw,game,leaf))
        elif "[toca-box]" in raw: raise ValueError("unexpected VU0 corners")
        elif leaf is not None:
            import toca_leaf_device
            check_vif1(raw,game)
            result[toca_leaf_device.variant(matrix,clip,esum)[0]]=leaf
            result["vu_packet"]=toca_leaf_device.receipt(raw,game,leaf,matrix=matrix,clip=clip,esum=esum)
        elif "[leaf-object]" in raw or "[toca-leaf]" in raw: raise ValueError("unexpected VU1 leaf")
        if path1 is not None:
            import toca_scan
            check_vif1(raw,game)
            result.update(path1=path1,silent_packets=toca_scan.receipt(raw,game,path1))
        elif "[toca-path1]" in raw: raise ValueError("unexpected PATH1 scanner")
        if group is not None:
            import toca_group_device
            check_vif1(raw,game)
            result.update(group=group,ring=toca_group_device.receipt(raw,game,group))
        elif "[toca-group]" in raw: raise ValueError("unexpected serial ring instrumentation")
        if hint is not None:
            import toca_hint
            check_vif1(raw,game)
            session=toca_hint.receipt(raw,game,hint,rows,(path/"rig-polls.txt").read_text(),text,pid)
            if (sum(b["wall_ns"] for b in session["blocks"])!=result["minute"]["timer"]["wall_ns"] or
                    hint and session["preferred_ns"]!=shared.setdefault("preferred_ns",session["preferred_ns"])):
                raise ValueError("changed performance hint rate or duration")
            result.update(hint=hint,session=session)
        elif "[toca-hint]" in raw or "[hint-work]" in raw: raise ValueError("unexpected performance hints")
        if role is not None:
            import toca_role_device
            check_vif1(raw,game)
            result.update(role=role,traffic=toca_role_device.receipt(raw,game,role))
        elif "[toca-role]" in raw: raise ValueError("unexpected serial role checks")
        if bundle is not None:
            import toca_bundle_device
            check_vif1(raw,game)
            result.update(bundle=bundle,sequences=toca_bundle_device.receipt(raw,game,bundle))
        elif "[toca-bundle]" in raw or "[bundle-" in raw: raise ValueError("unexpected VIF1 bundle")
        if ram is not None:
            import toca_ram_device
            check_vif1(raw,game)
            result.update(ram=ram,visits=toca_ram_device.receipt(raw,game,ram))
        elif any(tag in raw for tag in ("[toca-ram]","[ram-object]","[ram-check]")):
            raise ValueError("unexpected EE memory comparison")
        origins=digest==toca_origins.APKS[game]
        samples=origins or digest==SAMPLE_APKS[game]
        if samples:
            check_vif1(raw,game)
            if phase not in ("oracle","verify","profile") or audio!=(phase!="oracle"):
                raise ValueError("unexpected sampling trial")
        if ("[pc-" in raw)!=(samples and detail) or ("[outside]" in raw)!=(origins and detail):
            raise ValueError("unexpected or absent CPU sample journal")
        if samples or digest==SPLIT_APKS[game] or grid or any(v is not None for v in (core,unpack,leaf,path1,group,hint,role,ram,bundle)):
            events=re.findall(r"\bGeometry worker (online|joined)\b",text)
            if events!=(["online","joined"] if worker else []) or "TOCA acquisition failed" in text:
                raise ValueError("unmatched VIF1 worker lifetime or interrupted surface")
            result["worker"]=worker
    endings=re.findall(r"AAudio underruns=(\d+) frames_written=(\d+)",text)
    if audio:
        raw_audio=journal.read_text()
        sound=endpoint(raw_audio,rows,first,last,hz,detail,grid_host=minute.host if grid else None)
        check_output(sound,detail,endings,raw_audio.splitlines()[-1].split(),shared)
        result["audio"]=sound
    elif endings or "sound field=" in text: raise ValueError("AAudio in silent control")
    if exact:
        result["surface"]=dict(calls=len(bounded),sha256=cfg["surface_sha256"],
                               max_ms=max(r[3]-r[10] for r in bounded.values())/1e6)
    if detail:
        edges=[f for (_,a),(f,b) in zip(pad,pad[1:]) if bytes.fromhex(a)[7]!=bytes.fromhex(b)[7]]
        if not edges: raise ValueError("no steering changes")
        result["display"]=display(game,data["marks"],bounded if exact else rows,polls,first,last,
                                  exact=exact,edges=edges if exact else ())
    elif data["marks"]: raise ValueError("unexpected layer probe")
    return result


def summarize(results):
    if [(r["phase"],r["cell"]) for r in results]!=PLAN: raise ValueError("wrong sound schedule")
    aa,ab=results[3:9],results[9:]
    keys=("wall_ms","p95_ms","p99_ms","worst100_ms","sio2_to_surface_call_p95_ms","speed_pct")
    noise={k:paired_noise([x["metrics"][k] for x in aa],k=="wall_ms") for k in keys}
    if noise["wall_ms"]>=5: raise ValueError("unstable silent control")
    out=dict(noise=noise,savings=differences([r["metrics"]["wall_ms"] for r in ab]))
    for label,cell in (("silent",2),("sound",3)):
        subset=[r for r in ab if r["cell"]==cell]
        out[label]={k:median(r["metrics"][k] for r in subset) for k in keys}
    out["audio"]=[r["audio"]["race"] for r in ab if r["cell"]==3]
    return out


def audit(folder,*,reject=None):
    root=folder.parent
    state=load(folder/"series.json")
    digest,game=state["apk"],state["game"]
    apk=archive(root,game,digest)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    controls=gates(root,state)
    shared={}
    results=[]
    n=len(state["runs"])
    attempts=n+int(reject in ("native","timeout"))
    if (len(set(state["runs"]))!=n or len(state["conditions"])!=attempts or
            {p.name for p in folder.glob("trial-*.condition")}!={f"trial-{i:02}.condition" for i in range(1,attempts+1)} or
            not reject and (not state["complete"] or n!=len(PLAN)) or
            reject and (state["complete"] or reject not in ("noise","range","activity","native","timeout") or
                        not 1<=attempts<=len(PLAN) or
                        reject=="noise" and n!=9 or reject=="native" and n!=2)):
        raise ValueError("incomplete or duplicated sound series")
    ready,maximum=condition_limits(state.get("condition"))
    proof=dict(series=file_hash(folder/"series.json"),game=game,apk=digest,reason=reject,validated=[])
    for i,(name,(phase,cell)) in enumerate(zip(state["runs"],PLAN[:n],strict=True),1):
        path=root/name
        sample=folder/f"trial-{i:02}.condition"
        check_sensor(sample,ready)
        log=folder/f"trial-{i:02}.log"
        if (not re.fullmatch(r"run-\d{8}-\d{6}",name) or file_hash(sample)!=state["conditions"][i-1] or
                log.read_text(errors="replace").splitlines().count(f"{game} {digest} {name}")!=1):
            raise ValueError("changed TOCA trial or conditioning")
        if reject=="range" and i==n:
            m=records(path)[0]
            check_operating_range(dict(m,after=m["before"]),maximum)
            if (m["game"]!=game or m["apk"]!=digest or m["inputs"]["libpilot_sha256"]!=native or
                    m["ordered"]["counters"]["mode"]!=controls[0] or m["sound"]["mode"]!=cell or
                    m["sound"]["detail"]!=(phase=="profile") or m["audio"]!=(cell==3) or
                    m["surface"]!="SurfaceView" or m["route_id"]!=controls[-1][0]["route_id"] or
                    load(path/"sound-display.json")["release"]["after"]!=m["after"] or
                    file_hash(path/"sound-display.json")!=m["sound"]["display_sha256"]):
                raise ValueError("unmatched last sound trial")
            try: check_operating_range(m,maximum)
            except ValueError:
                proof["failed"]=dict(name=name,manifest=file_hash(path/"run.json"),before=m["before"],after=m["after"])
                break
            raise ValueError("operating range did not change")
        if reject=="activity" and i==n:
            m=records(path)[0]
            if (m["apk"]!=digest or m["inputs"]["libpilot_sha256"]!=native or
                    m["route_id"]!=controls[-1][0]["route_id"] or m["observed"]["dimensions"]!="640x480" or
                    m["surface"]!="SurfaceView" or m["ordered"]["counters"]["mode"]!=controls[0]):
                raise ValueError("unmatched Activity failure")
            try: trial(path,phase,cell,digest,native,controls,shared,maximum)
            except MissingSurfaceEvent:
                proof["failed"]=dict(name=name,manifest=file_hash(path/"run.json"),missing=ACTIVITY[1],
                                     launch=file_hash(path/"launch.log"),display=m["sound"]["display_sha256"])
                break
            raise ValueError("surface event was present")
        r=trial(path,phase,cell,digest,native,controls,shared,maximum)
        if reject:
            if load(path/"sound-audit.json")!=r: raise ValueError("changed completed trial")
            proof["validated"].append(dict(name=name,receipt=file_hash(path/"sound-audit.json")))
        else: save_audit(path/"sound-audit.json",r)
        results.append(r)
    if reject:
        if reject in ("native","timeout"):
            sample=folder/f"trial-{attempts:02}.condition"
            check_sensor(sample,ready)
            log=sample.with_suffix(".log")
            name,=re.findall(rf"^{game} {digest} (run-\d{{8}}-\d{{6}})$",log.read_text(errors="replace"),re.M)
            if file_hash(sample)!=state["conditions"][n] or name in state["runs"]:
                raise ValueError("unmatched interrupted foreground launch")
            args=(root/name,digest,native,controls,shared,maximum)
            proof["failed"]=aborted_profile(*args) if reject=="native" else unseen_launch(*args,*PLAN[n])
            proof["trial_log"]=file_hash(log)
        if len(results)>=9:
            proof["aa_ms"]=[r["metrics"]["wall_ms"] for r in results[3:9]]
            proof["noise_pct"]=paired_noise(proof["aa_ms"],True)
            if (proof["noise_pct"]>=5)!=(reject=="noise"): raise ValueError("wrong silent noise verdict")
        receipt=folder/f"rejected-{reject}-v1.json"
        save_audit(receipt,proof)
        print(receipt,file_hash(receipt),len(results),proof.get("noise_pct"))
        return proof
    out=dict(apk=digest,game=game,results=results,comparison=summarize(results))
    save_audit(folder/"audit.json",out)
    print(folder.name,out["comparison"],flush=True)
    return out


def command(args,reference,mode,phase,cell):
    third=args.game=="toca3"
    cmd=[sys.executable,"-B",str(HERE/"run_pilot.py"),args.game,"--adb",args.adb,"--port",args.port,
         "--stage",str(args.stage),"--worker","--rig","--native32","--rig-state","load",
         "--fast-until","4500" if third else "7700","--inputs",str(reference/"rig-input.txt"),
         "--ordered-archive",args.archive,"--ordered",str(mode),"--toca-sound",str(cell),
         "--waits" if phase in ("verify","oracle") else "--clean"]
    cmd+=["--osc","--joint-vu"] if third else ["--dtm"]
    if phase=="profile": cmd.append("--sound-detail")
    return cmd


@phone()
def series(args):
    game=args.game
    root=HERE.parents[1]/REPOS[game]/"local/android"
    apk=archive(root,game,args.archive)
    mode,reference,_,refs=inputs(root,game,args.archive)
    arms=PRESENT_ARMS[game] if args.archive==PRESENT_APKS[game] else [mode]
    native=build_inputs(apk,game,args.stage,joint_vu=game=="toca3")
    if native["staged_archives_sha256"]!=load(reference/"run.json")["inputs"]["staged_archives_sha256"]:
        raise ValueError("different steering producer")
    adb=connection(args)
    foreground(adb)
    folder=root/time.strftime("toca-sound-%Y%m%d-%H%M%S")
    folder.mkdir()
    policy=condition_policy(cool_retry=args.cool_retry)
    ready,maximum=condition_limits(policy)
    state=dict(game=game,apk=args.archive,screens=[],condition=policy,conditions=[],runs=[],complete=False)
    def save():
        (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    print(folder,flush=True)
    def verify(path):
        state["screens"].append(screen(adb,path,arms,False,archive=args.archive,verify_only=True,
                                       cool_retry=args.cool_retry).name)
        save()
    if args.after_graphics:
        state["graphics_source"],state["screens"]=prior_graphics(root,args.after_graphics,game,args.archive)
        save()
    else:
        if game=="toca3":
            with temporary_road(adb,*refs): verify(refs[0])
        else:
            for ref in refs[:-1]: verify(ref)
        verify(refs[-1])
    controls=gates(root,state)
    shared={}
    results=[]
    try:
        foreground(adb)
        if "Success" not in adb("install","-r",apk): raise RuntimeError("sound installation failed")
        for i,(phase,cell) in enumerate(PLAN,1):
            logfile=folder/f"trial-{i:02}.log"
            state["conditions"].append(condition(adb,logfile.with_suffix(".condition"),ready))
            save()
            with logfile.open("x") as stream:
                subprocess.run(command(args,reference,mode,phase,cell),stdout=stream,stderr=subprocess.STDOUT,check=True)
            name,=re.findall(r"^"+game+" "+args.archive+r" (run-\d{8}-\d{6})$",logfile.read_text(errors="replace"),re.M)
            state["runs"].append(name)
            save()
            result=trial(root/name,phase,cell,args.archive,native["libpilot_sha256"],controls,shared,maximum)
            save_audit(root/name/"sound-audit.json",result)
            results.append(result)
            print(name,phase,cell,result["metrics"]["wall_ms"],result.get("audio",{}).get("race"),flush=True)
            if i==9 and paired_noise([r["metrics"]["wall_ms"] for r in results[3:]],True)>=5:
                raise ValueError("unstable silent control")
    finally:
        check(adb,game,True)
    state["complete"]=True
    save()
    audit(folder)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--audit",type=Path)
    p.add_argument("--reject",choices=("range","noise","activity","native","timeout"),help="Reconstruct an interrupted foreground series")
    p.add_argument("--game",choices=CONTROLS)
    p.add_argument("--archive")
    p.add_argument("--after-graphics",type=Path,help="Recheck the pinned DTM GS screens, then run all 15 trials")
    p.add_argument("--cool-retry",action="store_true",help="Require three readings at or below 36.2 C before each foreground trial")
    p.add_argument("--stage",type=Path)
    p.add_argument("--adb",default="adb")
    p.add_argument("--port",default="5038")
    args=p.parse_args()
    if args.audit: audit(args.audit.resolve(),reject=args.reject)
    elif args.reject: p.error("--reject requires --audit")
    elif not all((args.game,args.archive,args.stage)): p.error("specify game, archive and stage")
    else: series(args)
