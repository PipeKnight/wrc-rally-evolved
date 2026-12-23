"""Isolate SS1 upload-ring eviction in matched headless replays and live FIFO runs."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time
import zipfile

from armsx2_run import connection
from device_slot import phone
from gs_screen_audit import replay
from gs_series import run
from ordered_series import ORDER,settings
from pilot_manifest import build_inputs,file_hash
from rig_report import paired_noise,speed_gate
from verify_install import check
import wrc_pass
import wrc_pass_run as scene
import wrc_route
import wrc_upload
import wrc_wire_run as live


ROOT=live.ROOT
PAIRS=(0,)*6+ORDER
SEMANTIC=("runs","vertices","adc","shapes","rejected","prims","entries","calls","eligible","hits","transformed")


def plan(oracles,screen_only):
    # Both original and specialized raster paths need exact PGS1 evidence.
    # Fix the raster path at 4 for the entire timing experiment.
    for oracle in oracles:
        for raster in (0,4):
            for policy in (0,1): yield "verify",oracle,raster,policy
    for oracle in (14300,14460):
        for policy in PAIRS: yield "time",oracle,4,policy
    if screen_only: return
    for oracle in oracles:
        for policy in (0,1): yield "match",oracle,4,policy
    for oracle in (14300,14800):
        if oracle in oracles:
            for policy in PAIRS: yield "race",oracle,4,policy


def setup(state):
    apk=live.executable(state["apk"])
    with zipfile.ZipFile(apk) as z:
        if b"[ss1-upload]" not in z.read("lib/arm64-v8a/libpilot.so") or b"wrcUpload" not in z.read("classes.dex"):
            raise ValueError("use the instrumented upload APK")
    if (apk.parent==ROOT or build_inputs(apk,"wrc",None)["libpilot_sha256"]!=state["native"] or
            not live.direct_build(apk) or not live.wrc_reader.enabled(apk) or state["scene"]!=4 or
            not state["reader"] or not state["direct"] or not isinstance(state["screen_only"],bool)):
        raise ValueError("unverified SS1 upload executable or selectors")
    checks=live.controls(state)
    if list(checks)!=([14300,14460,14800,14801] if state["views"] else [14300,14460]):
        raise ValueError("unverified SS1 oracle schedule")
    return apk,checks


def live_run(args,out,c,oracle,verify,policy,index):
    fixed=out/(c["route"]+".txt")
    if not fixed.exists(): fixed.write_bytes(c["fixed"])
    cmd=[sys.executable,"-B","-u",live.HERE/"run_pilot.py","wrc","--rig","--worker","--geometry",
         "--native32","--fast-until","12900","--end-at",str(c["meta"]["route"]["limit"]),
         "--stage",args.stage,"--adb",args.adb,"--port",args.port,"--inputs",fixed,
         "--wrc-stage","--wrc-matrix","7","--wrc-pass","4","--wrc-wire","0","--wire-reader","fifo",
         "--wire-archive",args.archive,"--wrc-upload",str(policy)]
    cmd+=(["--waits","--wrc-check",c["ref"]] if verify else ["--clean"])
    logfile=out/f"{index:02}-{oracle}-{policy}.log"
    with logfile.open("w") as log:
        proc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
    text=logfile.read_text(errors="replace")
    if proc.returncode: print(text[-2200:],flush=True)
    proc.check_returncode()
    name,=re.findall(r"^wrc "+args.archive+r" (run-\d{8}-\d{6})$",text,re.M)
    return ROOT/name


def summarize_ring(rows,first,end):
    keys="requests bytes hits inserts evictions wraps blocked disjoint forced retry_miss submits".split()
    return {k:sum(rows[f][k] for f in range(first,end)) for k in keys}


def compare_work(cache,key,policy,m,ring):
    # Forced submits split raster batches and change tile-list storage, not
    # source vertices, culled kicks, accepted primitives or tile references.
    inputs=([m["matrix"][k] for k in SEMANTIC],[(f,r["requests"],r["bytes"]) for f,r in ring.items()])
    if inputs!=cache.setdefault((key,"inputs"),inputs):
        raise ValueError("different upload sources or accepted geometry")
    base=cache.setdefault((key,policy),m)
    scene.coverage(m,base)
    if ring!=cache.setdefault((key,policy,"ring"),ring):
        raise ValueError("non-repeatable upload journal under the same policy")


def examine(state,checks,cache,path,kind,oracle,raster,policy):
    c=checks[oracle]
    summary=c["summary"]
    if kind in ("verify","time"):
        extra=("-e","wrcPass",str(raster),"-e","wrcClock","0","-e","wrcUpload",str(policy))
        m,_=replay(path,c["ref"],c["meta"],summary,state["apk"],kind,3,extra=extra)
        source=path/"gs-replay.txt"
        log=source.read_text(errors="replace")
        if (m.get("upload")!=dict(policy=policy,sha256=file_hash(source)) or
                wrc_pass.counters(log,raster)!=m["scene"] or "[wrc-clock]" in log):
            raise ValueError("unverified SS1 upload or raster selection")
        begin,first,end=(summary[k] for k in ("from","first","end"))
        row=dict(name=path.name)
        if kind=="time": row["metrics"]=m["timing"]
    else:
        phase="verify" if kind=="match" else "time"
        ctrl=dict(state,phase=phase,upload=policy)
        m,row=live.trial(path,ctrl,oracle,"C",c,cache.setdefault(("live",policy),{}))
        log=(path/"runtime-waits.txt").read_text(errors="replace")
        begin,first,end=13900,14300,m["route"]["limit"]
        actual=[m[k] for k in ("route_id","inputs","joined","wrc_stage_sha256")]
        if actual!=cache.setdefault(("guest",c["route"]),actual):
            raise ValueError("different guest trajectory or lifetime totals")
        if kind=="match":
            prior=cache.setdefault(("shots",c["route"]),path)
            if prior!=path:
                wrc_route.compare_pngs(prior,path,[p.name for p in path.glob("test-*.png")],wrc_route.EXTENT)
        row.pop("arm")
    ring=wrc_upload.counters(log,policy,begin,end)
    compare_work(cache,(kind,oracle),policy,m,ring)
    stop=14500 if first==14300 and begin==13900 else end
    row.update(kind=kind,oracle=oracle,raster=raster,policy=policy,measured=summarize_ring(ring,first,stop),
               warmup=summarize_ring(ring,begin,first),batches=m["matrix"]["batches"])
    if kind in ("time","race"):
        group=cache.setdefault((kind,oracle,"timed"),[])
        group.append(dict(before=m["before"],after=m["after"],wall_ms=row["metrics"]["wall_ms"]))
        settings(group)
        if len(group)==6 and paired_noise([v["wall_ms"] for v in group],True)>=5:
            raise ValueError("noisy SS1 upload control")
    return row


def verdict(rows,race):
    if tuple(r["policy"] for r in rows)!=PAIRS: raise ValueError("incomplete upload pairs")
    metrics=[r["metrics"] for r in rows]
    values=scene.decide([dict(timing=m) for m in metrics])
    keys=live.METRICS if race else ("wall_ms","cpu_ms","process_ms","peak_kib")
    control,candidate=[{k:median(m[k] for m,p in zip(metrics[6:],ORDER,strict=True) if p==i)
                        for k in keys} for i in (0,1)]
    values.update(control=control,candidate=candidate)
    if race:
        noise={k:paired_noise([m[k] for m in metrics[:6]],False) for k in keys[1:]}
        regressions=[k for k in noise if candidate[k]-control[k]>noise[k]]
        speed=speed_gate(50,control["wall_ms"],candidate["wall_ms"],values["savings"],values["noise"],regressions)
        values.update(latency_noise=noise,regressions=regressions,speed=speed,timing_pass=speed["timing_pass"],
                      passes_5pct=speed["repeatable"] and values["median"]>=5)
    return values


def audit(folder):
    state=live.load(folder/"series.json")
    _,checks=setup(state)
    runs=state["runs"]
    if not state["complete"] or len(set(runs))!=len(runs): raise ValueError("incomplete or duplicated upload series")
    cache={}
    rows=[examine(state,checks,cache,ROOT/name,*cell)
          for name,cell in zip(runs,plan(checks,state["screen_only"]),strict=True)]
    results={}
    for kind in ("time","race"):
        for oracle in checks:
            group=[r for r in rows if r["kind"]==kind and r["oracle"]==oracle]
            if group:
                v=verdict(group,kind=="race")
                v["device"]=settings(cache[kind,oracle,"timed"])
                results[f"{kind}/{oracle}"]=v
    out=dict(apk=state["apk"],runs=rows,results=results)
    saved=folder/"upload-audit.json"
    if saved.exists():
        if live.load(saved)!=out: raise ValueError("changed SS1 upload evidence")
    else: saved.write_text(json.dumps(out,indent=2)+"\n")
    print(folder.name,results,flush=True)
    return out


def series(args):
    apk=live.executable(args.archive)
    state=dict(apk=args.archive,native=build_inputs(apk,"wrc",None)["libpilot_sha256"],direct=True,reader=True,
               scene=4,floor=args.floor.name,trace=args.trace.name,captures=[args.capture.name,args.second.name],
               views=args.views.name if args.views else None,screen_only=args.screen_only,complete=False,runs=[])
    apk,checks=setup(state)
    adb=connection(args)
    for c in checks.values():
        _,_,where=scene.reference(c["ref"])
        for name,value in c["meta"]["stream"].items():
            if adb("shell","sha256sum",where+name).split()[0]!=value: raise ValueError("wrong phone stream")
    out=ROOT/time.strftime("ss1-upload-%Y%m%d-%H%M%S")
    out.mkdir()
    print(out,state,flush=True)
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    cache={}
    try:
        if "Success" not in adb("install","-r",apk): raise ValueError("SS1 installation failed")
        for cell in plan(checks,state["screen_only"]):
            kind,oracle,raster,policy=cell
            c=checks[oracle]
            if kind in ("verify","time"):
                path,_=run(adb,ROOT,"wrc",apk,c["ref"],kind,c["summary"],matrix=3,scene=raster,upload=policy)
            else:
                path=live_run(args,out,c,oracle,kind=="match",policy,len(state["runs"]))
            state["runs"].append(path.name)
            save()
            print(examine(state,checks,cache,path,*cell),flush=True)
        state["complete"]=True
        save()
    finally:
        check(adb,"wrc",True)
    return audit(out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("floor","trace","capture","second","views","stage","audit"):
        p.add_argument("--"+key,type=Path)
    p.add_argument("--archive")
    p.add_argument("--port",default="5038")
    p.add_argument("--adb",default="adb")
    p.add_argument("--screen-only",action="store_true")
    args=p.parse_args()
    if args.audit: audit(args.audit.resolve())
    else:
        with phone(): series(args)
