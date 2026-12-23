"""Screen an ordered GS mode on the exact TOCA stream before running the live comparison."""
import argparse
import json
import re
import zipfile
from pathlib import Path
from statistics import median
import subprocess
import time

from armsx2_run import connection, control
from android_rgb import ordered_report
from device_slot import phone
from gs_series import DTM_CONTROL, INCREMENTS, LATEST_SUITE, MATCHED_CONTROL, RING_CONTROL, TOCA3_TRIALS, device_suite, ordered_receipt, palette_coverage, run
from ordered_clock_audit import valid_arms
from pilot_gs import DTM_CLOCKS,DTM_TURN,TOUR_MIXED,TOUR_OVERLAY,window
from pilot_manifest import device,file_hash
from verify_install import check


CONTROLS=("model","android","build","low_power","thermal","wakefulness","policy3_max_khz","policy7_max_khz")
ORDER=(0,1,1,0,0,1)
BASELINES=(0,12,15,26,34,43,47)


def increment_arms(modes):
    """A second increment may only time the exact path it extends."""
    for candidate,control in INCREMENTS.items():
        if candidate in modes:
            if modes!=[control,candidate]:
                raise ValueError(f"mode {candidate} requires exactly {control} and {candidate}")
            return control


def settings(trials):
    states={tuple(m[q].get(k) for k in CONTROLS) for m in trials for q in ("before","after")}
    if len(states)!=1 or None in next(iter(states)):
        raise ValueError(f"unmatched device controls: {states}")
    return dict(zip(CONTROLS,next(iter(states))))


def cooled_series(folder,state,game,order):
    """Rebuild the cooled matrix in issue order, excluding reused data captures."""
    return settings(conditioned_manifests(folder,state,game,order))


def conditioned_manifests(folder,state,game,order):
    from ordered_live import check_condition,check_operating_range,condition_policy
    legacy=(game=="wrc" and folder.name=="matrix-20261221-190927" and file_hash(folder/"series.json")==
            "3380a56f2fe2a37ec2958b69d7cb5ad323709cd6f659b1d81a30828e5b490696")
    samples=state["samples"]
    if (not order or state["condition"]!=condition_policy(cool_retry=True) or list(samples)!=list(order) or
            {p.stem for p in folder.glob("*.condition")}!=set(order) or len(set(order.values()))!=len(order)):
        raise ValueError(f"{game}: unexpected process or sensor sequence")
    manifests=[]
    for tag,name in order.items():
        replay=tag.startswith(("legacy","verify-","writers-","cost-","headless-"))
        prefix=r"gs-(?:verify|time)" if replay else "run"
        if not re.fullmatch(prefix+r"-\d{8}-\d{6}",name): raise ValueError("wrong matrix process type")
        path=folder.parent/name/"run.json"
        sensor=folder/(tag+".condition")
        m=json.loads(path.read_text())
        proof=dict(name=name,manifest=file_hash(path),sensor=file_hash(sensor))
        if (samples[tag]!=proof or m["game"]!=game or replay and m.get("preflight")!=proof["sensor"]):
            raise ValueError(f"{game}: unmatched power history at {tag}")
        check_condition(sensor.read_text(),state["condition"]["ready_deci_c"],require_status=not legacy)
        check_operating_range(m)
        manifests.append(m)
    return manifests


def differences(values):
    if len(values)!=6: raise ValueError("need three ordered pairs")
    return [100*(values[a]-values[b])/values[a] for a,b in ((0,1),(3,2),(4,5))]


def driver_info(apk):
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
    versions=re.findall(rb"\[ordered-suite\] version=(\d+)",native)
    rgb=b"[column-rgb-v2] pixels=" in native
    if (rgb!=(b"[gs-rgb-v2] field=" in native) or
            rgb and (b"[gs-rgb] limit=" in native or b"[column-tie] pixels=" not in native)):
        raise ValueError("partial or ambiguous RGB build")
    if not versions and b"[lod-test]" not in native and not rgb: return None,False
    if len(versions)!=1 or versions[0] not in {str(n).encode() for n in range(2,LATEST_SUITE+1)}:
        raise ValueError("unknown APK micro suite")
    suite=int(versions[0])
    if rgb and suite<19: raise ValueError("RGB driver lacks the unquantized fixture")
    return suite,rgb


def driver_suite(apk):
    return driver_info(apk)[0]


def screen_conditions(folder,state,manifests):
    """Audit the complete thermal history, including validation before the clocks."""
    from ordered_live import check_sensor,check_operating_range,condition_policy
    gate=state.get("condition")
    power=state.get("micro_power")
    files={p.name for p in folder.glob("*.power.json")}
    linked=any("preflight" in m for m in manifests)
    if gate is None:
        if linked or files or power is not None or "cool_retry" in state or any(folder.glob("*.condition")):
            raise ValueError("missing headless conditioning policy")
        return
    policy=condition_policy(cool_retry=state.get("cool_retry",False))
    tests=[f"micro-{i}" for i in state["micro"]]
    runs=[f"replay-{j:02}" for j in range(len(manifests))]
    names=tests+runs
    if (not tests or not runs or "cool_retry" in state and state["cool_retry"] is not True or
            not isinstance(gate,dict) or not isinstance(gate.get("samples"),dict) or
            gate!={**policy,"samples":gate["samples"]} or list(gate["samples"])!=names or
            {p.stem for p in folder.glob("*.condition")}!=set(names)):
        raise ValueError("incomplete headless conditioning")
    for name in names:
        sample=folder/(name+".condition")
        if file_hash(sample)!=gate["samples"][name]: raise ValueError("changed headless sensor history")
        check_sensor(sample,policy["ready_deci_c"])
    history=[]
    if linked or files or power is not None or state.get("cool_retry"):
        if (not isinstance(power,dict) or list(power)!=tests or files!={f"{k}.power.json" for k in tests} or
                any(m.get("preflight")!=gate["samples"][k] for m,k in zip(manifests,runs,strict=True))):
            raise ValueError("missing or unpaired headless power snapshots")
        for key in tests:
            path=folder/f"{key}.power.json"
            sample=json.loads(path.read_text())
            if (file_hash(path)!=power[key] or sample.get("preflight")!=gate["samples"][key] or
                    sample.get("mode")!=int(key.split("-")[1])):
                raise ValueError("changed micro snapshots")
            history.append(sample)
    history.extend(manifests)
    for m in history: check_operating_range(m)
    settings(history)


def micro(adb,folder,mode,game="toca2",*,suite=None,preflight):
    from ordered_live import check_operating_range
    package="org.pipeknight."+game+".pilot"
    log=folder/f"micro-{mode}.txt"
    cmd=["shell","am","instrument","-w","-e","gsReplay","micro","-e","ordered",str(mode),
         package+"/org.pipeknight.mobile.Probe"]
    power=dict(mode=mode,preflight=preflight,before=device(adb))
    check_operating_range(dict(power,after=power["before"]))
    result=adb(*cmd)
    power["after"]=device(adb)
    journal=folder/f"micro-{mode}.power.json"
    journal.write_text(json.dumps(power,indent=2)+"\n")
    (folder/f"result-{mode}.txt").write_text(result)
    try:
        adb("pull",f"/sdcard/Android/data/{package}/files/gs-replay.txt",log)
    except subprocess.CalledProcessError as exc:
        (folder/f"pull-{mode}.txt").write_text(exc.output or str(exc))
        raise RuntimeError(f"Missing micro-{mode} receipt: {result}\n{exc.output}") from exc
    text=log.read_text(errors="replace")
    check_operating_range(power)
    if ("INSTRUMENTATION_CODE: 0" not in result.splitlines() or
        "INSTRUMENTATION_RESULT: result=GS replay complete" not in result.splitlines() or
        "[micro] cases=43 comparisons=4 words=1048576 invalid=0" not in text or "[micro-error]" in text):
        raise ValueError(f"{result}\n{text[-1100:]}")
    m=ordered_receipt(text,mode,suite=suite)
    print(log.name,"43 cases, 4 exact reads",m["counters"],flush=True)
    return m,power,file_hash(journal)


@phone()
def screen(adb,ref,candidates,paired,*,profile=False,archive=None,timeline=False,verify_only=False,baseline=0,
           dispatch_clock=False,turn_clock=None,cool_retry=False):
    if not candidates or len(set(candidates))!=len(candidates) or set(candidates)&{0,4}:
        raise ValueError("use distinct candidates")
    if baseline not in BASELINES or baseline in candidates or (baseline and not paired) or (paired and len(candidates)!=1):
        raise ValueError("select one paired candidate and a distinct baseline")
    meta,summary,_=control(ref)
    game=meta["game"]
    allowed={"toca2":{(8700,8800),(DTM_TURN,DTM_TURN+100)},"toca3":{(5800,5900),(5480,5580),(6100,6200)}}
    if (summary["first"],summary["end"]) not in allowed.get(game,set()):
        raise ValueError("use a verified TOCA stream")
    turn=summary["first"]==DTM_TURN
    if turn and (window(meta)!=(DTM_TURN,DTM_TURN+100) or not (dispatch_clock or verify_only or paired)):
        raise ValueError("use the dedicated DTM turn oracle for validation, pairs or clocks")
    extra=(summary["first"]==5480 and turn_clock==TOUR_MIXED and candidates in ([15,47],[47,57]) or
           summary["first"]==6100 and turn_clock==TOUR_OVERLAY and candidates==[15,50])
    if turn_clock is not None and not (dispatch_clock and (extra or turn and turn_clock in DTM_CLOCKS)):
        raise ValueError("select a matched TOCA diagnostic window")
    if game!="toca2" and profile:
        raise ValueError("use the Hockenheim capture for raster diagnostics")
    if profile and set(candidates).intersection((17,18,20,23,24,26,*range(28,36))):
        raise ValueError("PGL1 requires the original mip table selector")
    root=ref.parent
    apk=root/(game+("-ordered-trace.apk" if timeline else "-ordered.apk"))
    if archive:
        apk=root/"private-controls"/archive[:12]/apk.name
    digest=file_hash(apk)
    if archive and digest!=archive: raise ValueError("archived APK hash mismatch")
    suite,rgb_driver=driver_info(apk)
    if baseline in (34,43,47) and MATCHED_CONTROL.get(candidates[0])!=baseline:
        raise ValueError("use the matched trial for this baseline")
    prior=increment_arms(([baseline] if baseline else [])+list(candidates))
    from sound_audit import FOREGROUND,present_screen
    foreground=verify_only and present_screen(game,digest,suite,candidates)
    if digest in FOREGROUND and not foreground:
        raise ValueError("the TOCA sound probe requires its verification-only arms")
    for mode in set(candidates)&MATCHED_CONTROL.keys():
        if mode==prior: continue
        if (suite!=device_suite(mode) and not foreground or timeline or profile or
                mode in DTM_CONTROL and summary["first"]!=8700 or
                MATCHED_CONTROL[mode] not in [baseline,*candidates] or
                (mode in TOCA3_TRIALS)!=(game=="toca3") or game=="toca3" and (not meta.get("joint_vu") or summary["first"]==5800)):
            raise ValueError("use the matched TOCA control, producer and suite")
    if set(candidates)&RING_CONTROL.keys():
        if (game!="toca3" or not meta.get("joint_vu") or
                36 in candidates and (suite not in (3,4) or 15 not in [baseline,*candidates]) or
                timeline or summary["first"] not in (5480,6100)):
            raise ValueError("use matched corrected World Tour captures for the ring experiment")
        with zipfile.ZipFile(apk) as z:
            native=z.read("lib/arm64-v8a/libpilot.so")
            if not all(tag in native for tag in (b"[ring-test] ",b"[ring-field] ")):
                raise ValueError("use the APK with palette generation checks")
    palette_trial=any(MATCHED_CONTROL.get(i)==34 for i in candidates)
    if set(candidates)&{34,35} and not (palette_trial and 35 not in candidates) and (
            suite not in range(3,LATEST_SUITE+1) or 26 not in [baseline,*candidates]):
        raise ValueError("palette trials require the mode 26 control and suite v3 or newer")
    if sum((profile,paired,timeline,verify_only,dispatch_clock))>1: raise ValueError("diagnostics and timing are separate runs")
    if dispatch_clock:
        if suite not in range(3,LATEST_SUITE+1) or not valid_arms(candidates) or summary["first"]==5800:
            raise ValueError("clock matched TOCA arms")
        if candidates[0]==26 or suite>=5:
            with zipfile.ZipFile(apk) as z:
                tag=f"[ordered-clock] version={suite if suite>=5 else 3} ".encode()
                if tag not in z.read("lib/arm64-v8a/libpilot.so"):
                    raise ValueError("missing physical workload descriptors")
    base=f"/sdcard/Android/data/org.pipeknight.{game}.pilot/files/"
    if turn: base+="dtm-9350/"
    for name,value in meta["stream"].items():
        if file_hash(ref/name)!=value or adb("shell","sha256sum",base+name).split()[0]!=value:
            raise ValueError("wrong stream: "+name)
    tag="ordered-clock" if dispatch_clock else "ordered-profile" if profile else "ordered-gs"
    out=root/time.strftime(tag+"-%Y%m%d-%H%M%S")
    out.mkdir()
    from ordered_live import condition,condition_policy,check_operating_range
    report=dict(apk=digest,reference=ref.name,runs=[],paired=paired,baseline=baseline,micro_power={},
                condition=dict(condition_policy(cool_retry=cool_retry),samples={}))
    if cool_retry: report["cool_retry"]=True
    if (turn or extra) and dispatch_clock: report["turn_clock"]=turn_clock or DTM_TURN
    def save():
        (out/"series.json").write_text(json.dumps(report,indent=2)+"\n")
    def prepare(name):
        report["condition"]["samples"][name]=condition(adb,out/(name+".condition"),report["condition"]["ready_deci_c"])
        save()
        return report["condition"]["samples"][name]
    print(out.name,digest,flush=True)
    save()
    try:
        if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
        verified={}
        timed=[]
        manifests=[]
        power=[]
        def replay(index,mode):
            preflight=prepare(f"replay-{len(manifests):02}")
            folder,m=run(adb,root,game,apk,ref,mode,summary,ordered=index,preflight=preflight,profile=profile and index!=4,
                          ordered_clock=dispatch_clock and mode=="time",turn_clock=turn_clock if mode=="time" else None)
            manifests.append(m)
            report["runs"].append([folder.name,mode,index])
            save()
            check_operating_range(m)
            settings(power+manifests)
            if m["apk"]!=digest or m["observed"]["driver"]!=meta["observed"]["driver"]:
                raise ValueError("changed build or driver")
            counters=m["ordered"]["counters"]
            if mode=="verify":
                rgb=ordered_report(apk,(folder/"gs-replay.txt").read_text(errors="replace"),summary["first"],index)
                if rgb is not None: report.setdefault("rgb",{})[str(index)]=rgb
                verified[index]=m["ordered"]
                if index==0: print("enabled limits",m["ordered"]["device"],flush=True)
                elif m["ordered"]["device"]!=verified[0]["device"]: raise ValueError("changed wgpu device")
                if index not in (0,2,4) and counters["accepted"]!=verified[4]["counters"]["forced"]:
                    raise ValueError("fallback did not cover the same runs")
            else:
                if m["ordered"]!=verified[index]: raise ValueError("different path coverage during timing")
                timed.append(m)
            save()
        report["micro"]={}
        modes=[0,4]+([baseline] if baseline else [])+list(candidates)
        for i in modes:
            key=f"micro-{i}"
            sample=prepare(key)
            report["micro"][i],snap,report["micro_power"][key]=micro(adb,out,i,game,suite=suite,preflight=sample)
            power.append(snap)
            settings(power)
            if ("column_rgb" in report["micro"][i])!=rgb_driver:
                raise ValueError("missing or unexpected column plane measurements")
            save()
        for i in modes: replay(i,"verify")
        palette_coverage(verified)
        for i in set(modes)&RING_CONTROL.keys():
            if verified[i].get("epochs",{}).get("first")!=summary["from"] or not verified[i]["ring"]["deferred"]:
                raise ValueError("unverified palette deferral on this capture")
        if dispatch_clock:
            report["dispatch_clock"]=True
            for i in candidates: replay(i,"time")
            report["controls"]=settings(timed)
        elif verify_only:
            report["verify_only"]=True
        elif timeline:
            report["timeline"]=True
        elif profile:
            report["profile"]=True
        elif paired:
            for _ in range(6): replay(baseline,"time")
            aa=[m["timing"]["wall_ms"] for m in timed]
            report["controls"]=settings(timed)
            report["noise"]=max(100*abs(b-a)/a for a,b in zip(aa[::2],aa[1::2]))
            save()
            if report["noise"]>=5: raise ValueError("unstable GS control")
            for b in ORDER: replay(candidates[0] if b else baseline,"time")
            settings(timed)
            ab=[m["timing"]["wall_ms"] for m in timed[6:]]
            savings=differences(ab)
            report.update(savings=savings,median=median(savings),
                          improved=min(savings)>0 and median(savings)>report["noise"])
        else:
            for i in [0,*candidates,0]: replay(i,"time")
            report["controls"]=settings(timed)
            report["diagnostic_ms"]=[m["timing"]["wall_ms"] for m in timed]
        save()
        screen_conditions(out,report,manifests)
        print(out.name,{k:v for k,v in report.items() if k not in ("micro","runs","condition")},flush=True)
    finally:
        check(adb,game,True)
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--modes",nargs="+",type=int,choices=(1,2,3,*range(5,max(MATCHED_CONTROL)+1)),default=[1,2,3,5])
    parser.add_argument("--paired",action="store_true")
    parser.add_argument("--baseline",type=int,choices=BASELINES,default=0,help="A arm for paired timing")
    parser.add_argument("--profile",action="store_true",help="Serialized eight-field command trace during verification only")
    parser.add_argument("--dispatch-clock",action="store_true",help="Separate inside-pass diagnostics for indexed or palette modes")
    parser.add_argument("--timeline",action="store_true",help="Verify the separate timeline build without timing it")
    parser.add_argument("--archive",help="Use a privately archived APK by full SHA-256")
    args=parser.parse_args()
    if args.paired and len(args.modes)!=1: parser.error("select one mode")
    screen(connection(args),args.run,args.modes,args.paired,profile=args.profile,archive=args.archive,
           timeline=args.timeline,baseline=args.baseline,dispatch_clock=args.dispatch_clock)
