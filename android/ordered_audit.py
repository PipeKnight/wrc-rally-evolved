"""Rebuild the live verdict from raw logs, receipts and the private APK."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
import zipfile
import hashlib

from gs_series import DTM_CONTROL, FEEDBACK_TRIALS, PREFIX_CONTROL, FEEDBACK_PREFIX, WORLD_CONTROL, ordered_receipt, palette_coverage
from ordered_live import ROUTES, evaluate, live_screen, steering_reference, sweep_steering, tour_steering, verify_reference
from ordered_live import PREFIX_COVERAGE, check_sensor, check_operating_range, condition_limits, feedback_coverage
from ordered_series import CONTROLS, ORDER, settings
from pilot_manifest import file_hash
from rig_report import SPEED_POLICY, records, save_audit, validate_runs, validate_work
from timing_report import report


def interrupted(folder,data,order,diagnostics):
    """Rebuild the final, uncommitted process after a failed device-range check."""
    i=len(data["runs"])
    if ("comparison" in data or not len(diagnostics)<=i<len(order) or
            data.get("policy")!=SPEED_POLICY or
            sorted(folder.glob("trial-*.log"))!=[folder/f"trial-{k:02}.log" for k in range(1,i+2)]):
        raise ValueError("not an interrupted live series")
    names=[]
    for k in range(1,i+2):
        log=(folder/f"trial-{k:02}.log").read_text(errors="replace")
        name,=re.findall(rf"^{data['game']} {data['apk']} (run-\d{{8}}-\d{{6}})$",log,re.M)
        names.append(name)
    if len(set(names))!=len(names) or names[:-1]!=[r["name"] for r in data["runs"]]:
        raise ValueError("different partial live log order")
    path=folder.parent/names[-1]
    _,start,end,_=ROUTES[data["game"]]
    profile=report((path/"timing.log").read_text().splitlines(),start,end)
    return [*data["runs"],dict(name=path.name,mode=order[i],diagnostic=False,
                               metrics=records(path)[3],profile=profile)]


def rejected_controls(prior,last,maximum):
    control=settings(prior)
    for phase in ("before","after"):
        if any(last[phase].get(k) is None for k in CONTROLS) or any(
                last[phase][k]!=control[k] for k in ("model","android","build")):
            raise ValueError("missing snapshot or different device")
    try: check_operating_range(last,maximum)
    except ValueError: return
    if all(last[q]["wakefulness"]==control["wakefulness"] for q in ("before","after")):
        raise ValueError("final process did not fail the operating gate")


def audit(folder,*,reject_range=False):
    root=folder.parent
    data=json.loads((folder/"series.json").read_text())
    game=data.get("game","toca2")
    checkpoint,start,end,_=ROUTES[game]
    digest,mode=data["apk"],data["candidate"]
    apk=root/"private-controls"/digest[:12]/(game+"-ordered.apk")
    if file_hash(apk)!=digest: raise ValueError("unverified archived APK")
    with zipfile.ZipFile(apk) as z:
        native=hashlib.sha256(z.read("lib/arm64-v8a/libpilot.so")).hexdigest()
    screen=root/data["screen"]
    baseline=data.get("baseline",0)
    road=root/data["road"] if "road" in data else None
    turn=root/data["turn"] if "turn" in data else None
    record=live_screen(root,screen,digest,mode,game,baseline,road,turn)
    reference=root/data.get("reference","run-20261221-021837")
    base=steering_reference(reference,game,record)
    paths=[]
    timed=[]
    coverage={}
    windows=[]
    rows=data["runs"]
    diagnostics=[baseline,mode] if baseline else [mode]
    order=diagnostics+[baseline]*6+[mode if i else baseline for i in ORDER]
    if reject_range:
        rows=interrupted(folder,data,order,diagnostics)
        order=order[:len(rows)]
    if len({r["name"] for r in rows})!=len(order) or [r["mode"] for r in rows]!=order:
        raise ValueError("incomplete or reordered live sequence")
    conditions=sorted(folder.glob("trial-*.condition"))
    operating=[]
    if (turn or mode in WORLD_CONTROL or mode in DTM_CONTROL) and not conditions:
        raise ValueError("missing TOCA conditioning records")
    if conditions or "condition" in data:
        policy=data.get("condition",{}).copy()
        if (conditions!=[folder/f"trial-{i+1:02}.condition" for i in range(len(rows))] or
                policy.pop("samples",None)!=[file_hash(p) for p in conditions]):
            raise ValueError("missing or changed TOCA conditioning record")
        ready,maximum=condition_limits(policy)
        for p in conditions: check_sensor(p,ready)
    for i,r in enumerate(rows):
        p=root/r["name"]
        run=records(p)
        m,fields,polls,metrics=run
        if conditions:
            if reject_range and i==len(rows)-1:
                rejected_controls(operating,m,maximum)
            else:
                check_operating_range(m,maximum)
        operating.append(m)
        diagnostic=i<len(diagnostics)
        if (r["diagnostic"]!=diagnostic or m["apk"]!=digest or m["inputs"]["libpilot_sha256"]!=native
                or metrics!=r["metrics"] or m["variant"]!="ordered" or len(fields)!=end-checkpoint
                or len((p/"rig-polls.txt").read_text().splitlines())!=end-checkpoint):
            raise ValueError(f"{p.name}: wrong build or inconsistent rig summary")
        verify_reference(p,run,reference,base,diagnostic)
        state=ordered_receipt((p/"runtime-waits.txt").read_text(errors="replace"),r["mode"])
        if state!=m["ordered"] or state!=coverage.setdefault(r["mode"],state):
            raise ValueError(f"{p.name}: different ordered path")
        if mode in WORLD_CONTROL:
            tour_steering(state,[v[5] for v in fields.values()])
        if mode in DTM_CONTROL:
            sweep_steering(state,[v[5] for v in fields.values()])
        if mode in FEEDBACK_TRIALS or r["mode"]==43:
            feedback_coverage(state,"route",[v[5] for v in fields.values()])
        cmd=m["command"].copy()
        if cmd.count("ordered")!=1 or cmd[cmd.index("ordered")+1]!=str(r["mode"]):
            raise ValueError("mode differs from command")
        cmd[cmd.index("ordered")+1]="0"
        lines=(p/"timing.log").read_text().splitlines()
        profile=report(lines,start,end)
        if profile!=r["profile"] or not profile["sampled_passes"] or not profile["gpu_timestamp_supported"]:
            raise ValueError("unexpected driver profile")
        if diagnostic: continue
        paths.append(p)
        timed.append((dict(m,command=cmd),fields,polls,metrics))
        windows.append([report(lines,f,f+100) for f in range(start,end,100)])
    palette_coverage(coverage)
    if (mode in PREFIX_CONTROL or mode in FEEDBACK_PREFIX) and coverage[mode]["prefix"]!=PREFIX_COVERAGE["route"]:
        raise ValueError("different full-route prefix coverage")
    if reject_range:
        validate_work(paths,timed)
        control=settings(operating[:-1])
        if data.get("controls",control)!=control:
            raise ValueError("unmatched controls before the final trial")
        if not conditions:
            # Legacy trials stopped at settings(). Do not invent a thermal policy.
            if "controls" not in data or "condition" in data:
                raise ValueError("missing controls for interrupted series")
            try: settings(operating)
            except ValueError: pass
            else: raise ValueError("no device change in the final trial")
            policy=None
        keys=("battery_deci_c","wakefulness","thermal","low_power","policy3_max_khz","policy7_max_khz")
        trials=[dict(name=r["name"],mode=r["mode"],manifest=file_hash(root/r["name"]/"run.json"),
                     samples=file_hash(sensor) if sensor else None,controls={q:{k:m[q][k] for k in keys} for q in ("before","after")})
                for r,m,sensor in zip(rows,operating,conditions or [None]*len(rows),strict=True)]
        result=dict(series=file_hash(folder/"series.json"),policy=policy,runs=trials,accepted=False,
                    failed=trials[-1]["name"],screen=data["screen"],coverage=coverage[mode])
        path=folder/"rejected-range-v1.json"
        save_audit(path,result)
        print(folder.name,len(rows),"checked; rejected",trials[-1],file_hash(path))
        return result
    validate_runs(paths,timed)
    if conditions and settings(operating)!=data["controls"]: raise ValueError("diagnostic controls differ")
    if settings([m for m,*_ in timed])!=data["controls"]: raise ValueError("device controls differ")
    result=evaluate([x[3] for x in timed[:6]],[x[3] for x in timed[6:]],game)
    recorded=result.copy()
    if "policy" not in data:
        # Reconstruct the historical field-time decision before scoring the
        # same raw trials in throughput units. Preserve both original files.
        speed=recorded.pop("speed")
        recorded["timing_pass"]=speed["repeatable"] and result["median_savings"]>={"toca2":10,"toca3":5}[game]
    elif data["policy"]!=SPEED_POLICY:
        raise ValueError("unrecognized live policy")
    if recorded!=data["comparison"]: raise ValueError("live verdict differs from records")
    def medians(items):
        return {key:median(m[key] for m in items) for key in
                ("wall_ms","main_cpu_ms","render_cpu_ms","process_cpu_ms","gpu_sample_ms_per_pass","vu1_interpreted")}
    arms={}
    for label,arm in (("control",0),("candidate",1)):
        indices=[i+6 for i,b in enumerate(ORDER) if b==arm]
        arms[label]=dict(route=medians([rows[i+len(diagnostics)]["profile"] for i in indices]),
                         blocks={f:medians([windows[i][j] for i in indices]) for j,f in enumerate(range(start,end,100))},
                         samples=[rows[i+len(diagnostics)]["profile"]["sampled_passes"] for i in indices])
    temperatures=[int(m[phase]["battery_deci_c"])/10 for m,*_ in timed for phase in ("before","after")]
    output=dict(sha256=digest,libpilot=native,controls=data["controls"],battery_c=[min(temperatures),max(temperatures)],
                coverage=coverage,metrics=result,profiles=arms)
    save_audit(folder/"audit.json",dict(output,metrics=recorded))
    if "policy" not in data:
        save_audit(folder/(SPEED_POLICY+".json"),dict(series_sha256=file_hash(folder/"series.json"),
                   audit_sha256=file_hash(folder/"audit.json"),previous_pass=recorded["timing_pass"],metrics=result))
    for r in rows[len(diagnostics):]:
        print(r["name"],r["mode"],*[round(r["metrics"][k],5) for k in result["control"]])
    print(result)
    for label,values in arms.items():
        print(label,values["route"],start,values["blocks"][start],"samples",values["samples"])
    print("battery",output["battery_c"],"coverage",coverage[mode])
    return output


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--reject-range",action="store_true",help="Recheck a clean trial interrupted by a power change")
    args=parser.parse_args()
    audit(args.folder,reject_range=args.reject_range)
