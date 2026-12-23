"""Cold Android correctness, then screenshot-free wait diagnostics and clean race intervals."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time

from armsx2_run import connection
from android_rgb import POLICY,compare_pngs
from ordered_live import check_condition,check_operating_range,condition,condition_policy
from ordered_series import settings
from pilot_manifest import file_hash
from tokyo_device import records
from run_pilot import HERE
from tokyo import REPOS,moving_route
from tokyo_audit import cold,compare_images,package,pair,selection,verify
from verify_install import check


PHASES=("cold","cold","waits","clean","clean","waits","waits","clean")


def command(args,plan,phase,install):
    flags=["--rig","--worker","--native32","--fast-until",str(plan["start"]-300)]
    if args.joined: flags.extend(["--tokyo-joined",args.joined])
    if install: flags.append("--install")
    if phase!="cold": flags.append("--tokyo-moving")
    flags.append("--clean" if phase=="clean" else "--waits")
    return [sys.executable,"-B","-u",HERE/"run_pilot.py",args.game,*flags,"--adb",args.adb,
            "--port",args.port,"--stage",args.stage]


def wire(path,end):
    # Include boot and menu traffic and check ordering before comparing the two tapes.
    packets=[]
    last=-1
    for line in (path/"rig-polls.txt").read_text().splitlines():
        f,_,payload=line.split()
        f=int(f)
        if f<0 or f<last: raise ValueError(f"{path.name}: reordered controller polls")
        last=f
        if f<end: packets.append((f,payload))
    if not packets: raise ValueError("Empty Tokyo wire prefix")
    return packets


def examine(core,reference,build,path,index,original,previous):
    phase=PHASES[index]
    meta,rows,_,_=records(path)
    if phase=="cold":
        outcome=cold(core,path,reference,build)
    else:
        if (any(meta[k]!=v for k,v in build.items()) or meta["route"]!=moving_route(core)
                or not meta["tokyo_moving"]):
            raise ValueError("Wrong moving build or route")
        outcome=verify(path,core)
    limit=meta["route"]["limit"]
    cmd=meta["command"]
    if (outcome["clean"]!=(phase=="clean") or any(outcome["cumulative"]) or meta["tokyo_moving"]!=(phase!="cold") or
            not meta["observed"]["native32"] or (not outcome["mobile_batches"] and "generic_window" not in outcome) or
            cmd[cmd.index("fastUntil")+1]!=str(meta["route"]["start"]-300) or
            rows[1][1]<=previous or "acquisition_error" in outcome):
        raise ValueError(f"{path.name}: incomplete, overlapping or incorrect {phase} run")
    if original:
        old,base,_,_=records(original)
        if (old["observed"]!=meta["observed"] or wire(path,limit)!=wire(original,limit) or
                any(row[4]!=base[f][4] or f>=meta["route"]["start"]-300 and row[5]!=base[f][5]
                    for f,row in rows.items())):
            raise ValueError(f"{path.name}: different renderer, EE clock or SIO2 prefix")
        if phase=="cold":
            compare_pngs(original,path,[f"test-{f}.png" for f in reference["shots"]],(640,448))
    return meta,outcome,rows[limit][1]


def summarize(trials):
    if len(trials)!=len(PHASES): raise ValueError("Incomplete Tokyo series")
    manifests,outcomes=zip(*trials)
    controls=settings(manifests[2:])
    if any(v["clean"]!=(p=="clean") or any(v["calls"].values()) or any(v["cumulative"])
           for p,v in zip(PHASES,outcomes,strict=True)):
        raise ValueError("Wrong phase or new interpreter work")
    clean=[r for p,r in zip(PHASES,outcomes) if p=="clean"]
    diagnostics=[r for p,r in zip(PHASES,outcomes) if p=="waits"]
    counts=[[b["compute_passes"] for b in r["blocks"]] for r in clean+diagnostics]
    if any("joined" in r for r in outcomes):
        if (any("joined" not in r or r["reader"]["missing"] for r in outcomes) or
                any(r["joined"]!=outcomes[2]["joined"] for r in outcomes[3:])):
            raise ValueError("different joined timing workloads or missing images")
    if (not counts[0] or len(counts[0])*100!=clean[0]["fields"] or min(counts[0])<=0 or
            any(v!=counts[0] for v in counts)):
        raise ValueError("Different compute pass counts across screenshot-free runs")
    def means(rows,group,keys):
        return {k:median(r[group][k] for r in rows) for k in keys}
    return dict(controls=controls,passes=counts[0],fields=clean[0]["fields"],
                budget_ms=clean[0]["budget_ms"],gap_ms=median(r["gap_ms"] for r in clean),
                guest_speed_pct=median(r["guest_speed_pct"] for r in clean),
                measured=means(clean,"measured",("wall_ms","p50_ms","p95_ms","p99_ms","worst100_ms")),
                timing=means(clean,"timing",("main_cpu_ms","render_cpu_ms","process_cpu_ms",
                             "gpu_sample_ms_per_pass","sampled_passes","compute_passes")),
                 waits=means(diagnostics,"diagnostic_waits",("fields","wall_ms","wait_ms","present_wait_ms",
                             "download_wait_ms","ring_ms")),calls=[r["calls"] for r in outcomes[2:]])


def preflights(folder,state,first=0):
    """Reconstruct the original sensor sequence, including a reused first cold."""
    gate=state.get("condition")
    files={p.name for p in folder.glob("*.condition")}
    if "condition" not in state:
        if first or files or "rgb_policy" in state or "joined" in state:
            raise ValueError("missing Tokyo conditioning")
        return False
    names=[f"{i}-{PHASES[i]}.condition" for i in range(first,len(state["runs"]))]
    if (state.get("rgb_policy")!=POLICY or not isinstance(gate,dict) or
            not isinstance(gate.get("samples"),list) or gate!=dict(condition_policy(),samples=gate["samples"]) or
            files!=set(names) or len(names)!=len(gate["samples"])):
        raise ValueError("unexpected Tokyo acceptance policy or preflights")
    for name,digest in zip(names,gate["samples"],strict=True):
        sensor=folder/name
        if file_hash(sensor)!=digest: raise ValueError("changed Tokyo conditioning")
        check_condition(sensor.read_text(),require_status=True)
    return True


def series(args):
    core,plan,stamp=selection(args.game,args.stage)
    if args.audit or args.after_cold:
        source=(args.audit or args.after_cold).resolve(strict=True)
        if source.parent!=core.output: raise ValueError("Wrong game folder")
        previous_state=json.loads((source/"series.json").read_text())
        paths=[core.output/name for name in previous_state["desktop"]]
    else:
        paths=args.desktop
    if args.audit:
        folder=source
        state=previous_state
    if not paths or len(paths)!=2: raise ValueError("Supply the two PC controls")
    reference=pair(core,stamp,paths)
    joined=previous_state.get("joined") if args.audit or args.after_cold else args.joined
    build=package(core,args.stage,stamp,joined=joined)
    args.joined=joined
    desktop_control=dict(runner=reference["runner"],cycles=reference["cycles"],
                         shots={str(f):digest for f,digest in reference["shots"].items()})
    controls=dict(game=args.game,apk=build["apk"],desktop=reference["desktop"],
                  desktop_control=desktop_control,phases=list(PHASES))
    if joined: controls["joined"]=joined
    if args.audit:
        if (any(state.get(k)!=v for k,v in controls.items()) or len(state["runs"])!=len(PHASES)
                or len(set(state["runs"]))!=len(PHASES)):
            raise ValueError("Unmatched build, phase schedule or runs")
    else:
        if args.archive and build["apk"]!=args.archive: raise ValueError("Unexpected pilot APK")
        folder=core.output/time.strftime("tokyo-%Y%m%d-%H%M%S")
        folder.mkdir()
        state=dict(**controls,runs=[],rgb_policy=POLICY,condition=dict(condition_policy(),samples=[]))
        if args.after_cold:
            state.update(first_cold=source.name,source_sha256=file_hash(source/"series.json"))
    resume="first_cold" in state
    if resume:
        prior=core.output/state["first_cold"]
        if (not re.fullmatch(r"tokyo-\d{8}-\d{6}",prior.name) or prior.resolve().parent!=core.output or prior==folder or
                file_hash(prior/"series.json")!=state["source_sha256"]):
            raise ValueError("changed first cold source")
        original=json.loads((prior/"series.json").read_text())
        if ("first_cold" in original or any(original.get(k)!=v for k,v in controls.items()) or len(original["runs"])!=1 or
                args.audit and original["runs"][0]!=state["runs"][0]):
            raise ValueError("need exactly one matched cold diagnostic")
        preflights(prior,original)
        if not args.audit: state["runs"].append(original["runs"][0])
    gated=preflights(folder,state,int(resume))
    print(folder,controls,flush=True)
    trials=[]
    previous=0
    for i,phase in enumerate(PHASES):
        reused=resume and i==0
        if args.audit or reused:
            name=state["runs"][i]
        else:
            (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
            state["condition"]["samples"].append(condition(connection(args),folder/f"{i}-{phase}.condition"))
            output=folder/f"{i}-{phase}.log"
            with output.open("w") as log:
                status=subprocess.run(command(args,plan,phase,i==int(resume)),stdout=log,stderr=subprocess.STDOUT)
            text=output.read_text(errors="replace")
            print(text[-2000:],flush=True)
            found=re.findall(rf"^{args.game} {build['apk']} (run-\d{{8}}-\d{{6}})$",text,re.M)
            if not found: status.check_returncode()
            name,=found
            state["runs"].append(name)
            (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
            if status.returncode and phase=="cold" and len(list((core.output/name).glob("test-*.png")))==len(plan["shots"]):
                compare_images(core,core.output/name,reference)
            status.check_returncode()
            if i==int(resume) and not joined: check(connection(args),args.game,False)
        if not re.fullmatch(r"run-\d{8}-\d{6}",name): raise ValueError("Invalid run directory")
        meta,outcome,previous=examine(core,reference,build,core.output/name,i,
                                     core.output/state["runs"][0] if i else None,previous)
        if gated:
            check_operating_range(meta)
            if not args.audit and not reused: preflights(folder,state,int(resume))
        trials.append((meta,outcome))
        if gated: settings([m for m,_ in trials])
        elif i>=2: settings([m for m,_ in trials[2:]])
    result=summarize(trials)
    receipt=dict(**state,result=result)
    audit=folder/"audit.json"
    if args.audit and audit.exists():
        if json.loads(audit.read_text())!=receipt:
            raise ValueError("Previously recorded Tokyo summary differs from raw evidence")
    else:
        audit.write_text(json.dumps(receipt,indent=2)+"\n")
    print(folder.name,result,flush=True)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=REPOS)
    parser.add_argument("desktop",nargs="*",type=Path)
    parser.add_argument("--stage",type=Path,required=True)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--archive")
    group.add_argument("--joined",help="Use an archived post-join FIFO build")
    group.add_argument("--after-cold",type=Path,help="Recheck a single cold diagnostic before a fresh second boot and all timing")
    group.add_argument("--audit",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    from device_slot import phone
    args=parser.parse_args(argv)
    if args.audit: series(args)
    else:
        with phone():
            try: series(args)
            finally:
                if args.joined: check(connection(args),args.game,True)


if __name__=="__main__":
    main()
