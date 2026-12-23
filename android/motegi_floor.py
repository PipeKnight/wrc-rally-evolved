"""Cold Motegi CPU exclusions, exact PGS1 replay and independent queue timeline."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time

from armsx2_run import connection
from device_slot import phone
import floor_plan
import floor_report
import gs_audit
import gs_series
import motegi_geometry
from ordered_live import condition,check_sensor,check_operating_range,condition_limits,condition_policy
from ordered_series import settings
from pilot_manifest import build_inputs,file_hash,observed
from rig_report import match_images,records,save_audit
from run_pilot import HERE,REPOS,ROUTES
import timeline_report
from verify_install import check


ROOT=HERE.parents[1]/REPOS["rre"]/"local/android"
REFERENCE="run-20261221-104020"
BUILDS={"floor-stock":"837bb195b4bcf4f789749675ec9a10d153ab86b73359f095c3706dc5b19bf1d7",
        "gs-stream":"c0a766c0460bc11ffebc977d0d9611aceac1a4f0d37d8d8e2a01d856b2e580d3",
        "timeline":"558e7556e26d178c2ecf67a1640ab831d1ca00cd8abd28aff6e11437481d3567"}
MODES=("normal","sink","parsed")
ORDER=MODES+MODES[::-1]+MODES


def load(path):
    return json.loads((path/"run.json").read_text())


def archive(variant):
    digest=BUILDS[variant]
    apk=ROOT/"private-controls"/digest[:12]/f"rre-{variant}.apk"
    if file_hash(apk)!=digest: raise ValueError("unverified Motegi probe: "+variant)
    return apk


def live(path,variant,mode=None):
    ref=load(ROOT/REFERENCE)
    m=load(path)
    floor_report.motegi_route(path,m)
    apk=archive(variant)
    stats=(path/"runtime-waits.txt").read_text(errors="replace")
    log=(path/"timing.log").read_text()
    opts=m["command"]
    expected=ref["command"]
    args={k:v for k,v in zip(expected[5:-1:3],expected[6:-1:3],strict=True)
          if k!="flight" and not k.startswith("motegi")}
    args.update(waits="0",clean="1")
    if mode: args["floor"]=str(("record",*MODES).index(mode)+1)
    if variant=="timeline": args.update(timeline="6500",flight="2",handoff="16")
    native=build_inputs(apk,"rre",None)["libpilot_sha256"]
    if (m["variant"]!=variant or m["apk"]!=BUILDS[variant] or m.get("floor")!=mode
            or m["inputs"]!=dict(ref["inputs"],libpilot_sha256=native)
            or m["motegi_producer"]!=dict(rtc=1700000000,stick=[[6551,6563,168],[6601,6613,88]])
            or m["route"]!=ROUTES["rre"] or any(m[k]!=ref[k] for k in ("scale","surface","audio","observed"))
            or m["observed"]!=observed(log,stats) or "[wait-stats]" in stats
            or opts!=[*expected[:4],*(x for k,v in args.items() for x in ("-e",k,v)),expected[-1]]
            or mode!="record" and any(path.glob("*.png"))):
        raise ValueError(f"{path.name}: changed Motegi command, archives, driver or route")
    if mode:
        if m["symbols_sha256"]!=file_hash(apk.with_suffix(".nm")): raise ValueError("wrong Motegi symbols")
        floor_report.inspect(path)
    if mode not in ("sink","parsed"):
        _,fields,_,metrics=records(path)
        if metrics["mobile_batches"]!=18773: raise ValueError("different full Motegi raster coverage")
        images=list(map(int,(path/"rig-images.txt").read_text().splitlines()))
        fifo=match_images(fields,images)
        if (f"INSTRUMENTATION_RESULT: presented={len(images)}" not in (path/"result.txt").read_text().splitlines()
                or not all(f in fifo for f in range(6301,7001))):
            raise ValueError("incomplete Motegi presentation")
    return m


def replay(path,capture,summary,kind,core=None):
    m=load(path)
    raw=(path/"gs-replay.txt").read_text(errors="replace")
    result=(path/"result.txt").read_text().splitlines()
    extra=[] if core is None else ["-e","gsCore",str(core)]
    samples=[] if core is None else [f"[gs-core] core={core} samples={summary['pictures']+1}"]
    if (m.get("core")!=core or [s for s in raw.splitlines() if s.startswith("[gs-core]")]!=samples or
            m["command"]!=["shell","am","instrument","-w","-e","gsReplay",kind,*extra,
                       "org.pipeknight.rre.pilot/org.pipeknight.mobile.Probe"] or
            m["reference"]!=capture.name or m["game"]!="rre" or m["mode"]!=kind or
            m["apk"]!=BUILDS["gs-stream"] or m["scale"]!=1 or m["surface"] is not None or m["audio"] or
            m["stream"]!=load(capture)["stream"] or m["observed"]!=observed("",raw) or
            m["observed"]["driver"]!=load(capture)["observed"]["driver"] or
            m["observed"]["present"] or m["observed"]["submit_worker"] or not m["observed"]["native32"] or
            result.count("INSTRUMENTATION_CODE: 0")!=1 or result.count("INSTRUMENTATION_RESULT: result=GS replay complete")!=1
            or m["summary"]!=summary or gs_series.receipt(raw,kind)!=summary):
        raise ValueError("unmatched Motegi replay")
    times=[s for s in raw.splitlines() if s.startswith("[gs-time]")]
    if len(times)!=int(kind=="time") or bool(times)!=("timing" in m): raise ValueError("unexpected timed readback")
    if times:
        data={k:int(v) for k,v in (s.split("=") for s in times[0].split()[1:])}
        if (set(data)!={"wall_ns","cpu_ns","process_ns","peak_kib"} or min(data.values())<=0
                or m["timing"]!={k.replace("_ns","_ms"):round(v/100/1e6,5) if k.endswith("_ns") else v
                                  for k,v in data.items()}):
            raise ValueError("different Motegi headless timing")
    return m


def headless(capture,summary,paths,core=None):
    if len(paths)!=6 or len(set(paths))!=6 or paths!=sorted(paths):
        raise ValueError("need three fresh ordered Motegi control pairs")
    times=[replay(p,capture,summary,"time",core) for p in paths]
    wall=[m["timing"]["wall_ms"] for m in times]
    noise=100*max(abs(a-b)/a for a,b in zip(wall[::2],wall[1::2]))
    result=dict(summary=summary,wall_ms=wall,median_ms=median(wall),noise_pct=noise,
                stable=noise<5,controls=settings(times))
    if core is not None: result["core"]=core
    return result


def audit(folder,*,graphics_only=False):
    folder=folder.resolve()
    state=json.loads((folder/"series.json").read_text())
    names=state["runs"]
    if (folder.resolve().parent!=ROOT or state["reference"]!=REFERENCE or state["builds"]!=BUILDS
            or not 10<=len(names)<=19 or not graphics_only and len(names)!=19
            or len(set(names))!=len(names) or names!=sorted(names,key=lambda n:n[-15:])
            or any(not re.fullmatch(r"(?:run|gs-verify|gs-time)-\d{8}-\d{6}",n) for n in names)):
        raise ValueError("incomplete or reordered Motegi floor experiment")
    plan,capture,verify,*rest=[ROOT/name for name in names]
    timed,trace,arms=rest[:6],rest[6],rest[7:]
    live(plan,"floor-stock","record")
    floor_report.check_reference(plan,ROOT/REFERENCE)
    result=dict(plan=floor_plan.verify(plan))
    live(capture,"gs-stream")
    result["graphics"]=graphics=gs_audit.verify(capture,plan)
    save_audit(capture/"stream-audit.json",graphics)
    summary=gs_series.receipt((capture/"runtime-waits.txt").read_text(errors="replace"),"record")
    if (summary["from"],summary["first"],summary["end"],summary["pictures"],summary["fifo"])!=(6496,6500,6600,104,0):
        raise ValueError("wrong Motegi PGS1 interval")
    replay(verify,capture,summary,"verify")
    result["headless"]=headless(capture,summary,timed)
    live(trace,"timeline")
    timeline=timeline_report.analyze(trace)
    result["geometry"]=motegi_geometry.audit(capture,trace,timeline,graphics)
    save_audit(folder/"geometry-v1.json",result["geometry"])
    result["graphics_controls"]=settings([load(ROOT/name) for name in names[:10]])
    save_audit(trace/"timeline.json",timeline)
    result["timeline"]={k:v for k,v in timeline.items() if k not in ("fields","waits")}
    save_audit(folder/"graphics-v1.json",dict(runs=names[:10],**result))
    if graphics_only: return result
    trials=[]
    ready,maximum=condition_limits(state.get("condition"))
    for i,(path,mode) in enumerate(zip(arms,ORDER,strict=True)):
        m=live(path,"floor-stock",mode)
        check_operating_range(m,maximum)
        check_sensor(folder/f"{i:02}.condition",ready)
        trials.append(m)
    if state["conditioning"]!=[file_hash(folder/f"{i:02}.condition") for i in range(len(ORDER))]:
        raise ValueError("different CPU conditioning record")
    result["controls"]=settings([load(ROOT/name) for name in names])
    result["exclusions"]=floor_report.summarize(floor_report.compare([plan,*arms]))["stock"]
    save_audit(folder/"audit.json",result)
    print(folder.name,result["headless"],timeline["avg"],result["exclusions"],flush=True)
    return result


def audit_repeat(folder):
    folder=folder.resolve()
    state=json.loads((folder/"series.json").read_text())
    parent=ROOT/state["source"]
    original=json.loads((parent/"series.json").read_text())
    names=state["runs"]
    core=state.get("core")
    design=folder/"design.json"
    if core is not None or design.exists():
        if json.loads(design.read_text())!=dict(state,runs=[],conditioning=[]):
            raise ValueError("different predeclared Motegi replay design")
    if (core not in (None,7) or folder.parent!=ROOT or parent.resolve().parent!=ROOT or
            not re.fullmatch(r"motegi-floor-\d{8}-\d{6}",parent.name) or
            len(names)!=7 or names!=sorted(names,key=lambda n:n[-15:]) or
            not re.fullmatch(r"gs-verify-\d{8}-\d{6}",names[0]) or
            any(not re.fullmatch(r"gs-time-\d{8}-\d{6}",n) for n in names[1:]) or
            names[0][-15:]<=original["runs"][9][-15:] or set(names)&set(original["runs"]) or
            state["condition"]!=condition_policy() or state["conditioning"]!=[
                file_hash(folder/f"{i:02}.condition") for i in range(7)]):
        raise ValueError("incomplete or reused Motegi repeat")
    data=audit(parent,graphics_only=True)
    capture=ROOT/original["runs"][1]
    if (state["graphics"]!=file_hash(parent/"graphics-v1.json") or data["headless"]["stable"] or
            state["apk"]!=file_hash(archive("gs-stream"))):
        raise ValueError("wrong Motegi reference, build or noise rejection")
    summary=data["headless"]["summary"]
    replay(ROOT/names[0],capture,summary,"verify",core)
    for i,name in enumerate(names):
        check_sensor(folder/f"{i:02}.condition")
        check_operating_range(load(ROOT/name))
    result=headless(capture,summary,[ROOT/name for name in names[1:]],core)
    if settings([load(ROOT/name) for name in names])!=data["graphics_controls"]:
        raise ValueError("changed Motegi device conditions")
    result.update(series=file_hash(folder/"series.json"),source=state["graphics"])
    if result["stable"]:
        result.update(gap_ms=result["median_ms"]-1000/60,timeline_ms=data["timeline"]["avg"]["wall_ms"])
    save_audit(folder/"audit.json",result)
    print(folder.name,result,flush=True)
    return result


def repeat(args):
    parent=args.repeat.resolve()
    data=audit(parent,graphics_only=True)
    if data["headless"]["stable"]: raise ValueError("the existing GS control passed")
    capture=ROOT/json.loads((parent/"series.json").read_text())["runs"][1]
    apk=archive("gs-stream")
    summary=data["headless"]["summary"]
    with phone():
        adb=connection(args)
        base="/sdcard/Android/data/org.pipeknight.rre.pilot/files/"
        for name,value in load(capture)["stream"].items():
            if adb("shell","sha256sum",base+name).split()[0]!=value:
                raise ValueError("different installed Motegi capture: "+name)
        folder=ROOT/time.strftime("motegi-repeat-%Y%m%d-%H%M%S")
        folder.mkdir()
        state=dict(source=parent.name,graphics=file_hash(parent/"graphics-v1.json"),
                    apk=file_hash(apk),runs=[],condition=condition_policy(),conditioning=[])
        if args.core is not None: state["core"]=args.core
        save_audit(folder/"design.json",state)
        print(folder,flush=True)
        try:
            if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
            for i,kind in enumerate(("verify",*(["time"]*6))):
                state["conditioning"].append(condition(adb,folder/f"{i:02}.condition"))
                path,m=gs_series.run(adb,ROOT,"rre",apk,capture,kind,summary,core=args.core)
                state["runs"].append(path.name)
                (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
                replay(path,capture,summary,kind,args.core)
                check_operating_range(m)
                if settings([m])!=data["graphics_controls"]: raise ValueError("different device controls")
        finally:
            check(adb,"rre",True)
    return audit_repeat(folder)


def series(args):
    adb=connection(args)
    for variant in BUILDS:
        apk=archive(variant)
        if file_hash(ROOT/apk.name)!=BUILDS[variant]: raise ValueError("different active APK")
    ref=ROOT/REFERENCE
    floor_report.motegi_route(ref,load(ref))
    folder=ROOT/time.strftime("motegi-floor-%Y%m%d-%H%M%S")
    folder.mkdir()
    state=dict(reference=REFERENCE,builds=BUILDS,runs=[],condition=condition_policy(),conditioning=[])
    print(folder,flush=True)
    def save(path):
        state["runs"].append(path.name)
        (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    def launch(variant,mode=None,plan=None,install=True):
        cmd=[sys.executable,"-B",str(HERE/"run_pilot.py"),"rre","--stage",str(args.stage),
             "--adb",args.adb,"--port",args.port,"--rig","--worker","--native32","--fast-until","5500"]
        if install: cmd.append("--install")
        if mode: cmd+=["--floor",mode,"--ee-level","stock"]
        elif variant=="timeline": cmd.append("--timeline")
        else: cmd.append("--gs-capture")
        if plan: cmd+=["--plan",str(plan)]
        log=folder/f"{len(state['runs']):02}-{mode or variant}.log"
        with log.open("x") as stream:
            proc=subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT)
        text=log.read_text(errors="replace")
        if proc.returncode: print(text[-1300:],flush=True)
        proc.check_returncode()
        name,=re.findall(r"^rre "+BUILDS[variant]+r" (run-\d{8}-\d{6})$",text,re.M)
        path=ROOT/name
        save(path)
        live(path,variant,mode)
        print(name,mode or variant,flush=True)
        return path
    try:
        plan=launch("floor-stock","record")
        floor_report.check_reference(plan,ref)
        print(floor_plan.verify(plan),flush=True)
        capture=launch("gs-stream")
        graphics=gs_audit.verify(capture,plan)
        save_audit(capture/"stream-audit.json",graphics)
        print(graphics,flush=True)
        summary=gs_series.receipt((capture/"runtime-waits.txt").read_text(errors="replace"),"record")
        times=[]
        for kind in ("verify",*(["time"]*6)):
            path,m=gs_series.run(adb,ROOT,"rre",archive("gs-stream"),capture,kind,summary)
            save(path)
            replay(path,capture,summary,kind)
            if kind=="time":
                times.append(m)
                settings(times)
        trace=launch("timeline")
        print(timeline_report.analyze(trace)["avg"],flush=True)
        controls=[]
        for i,mode in enumerate(ORDER):
            state["conditioning"].append(condition(adb,folder/f"{i:02}.condition"))
            path=launch("floor-stock",mode,plan,install=i==0)
            m=load(path)
            check_operating_range(m)
            controls.append(m)
            settings(controls)
    finally:
        check(adb,"rre",True)
    return folder


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path)
    parser.add_argument("--core",type=int,choices=(7,),help="Constrain only the headless replay thread")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--audit",type=Path)
    group.add_argument("--graphics",type=Path)
    group.add_argument("--repeat",type=Path,help="new verification and six controls after a rejected A/A")
    group.add_argument("--audit-repeat",type=Path)
    args=parser.parse_args()
    if args.core is not None and not args.repeat: parser.error("use --core with --repeat")
    if args.repeat: repeat(args)
    elif args.audit_repeat: audit_repeat(args.audit_repeat)
    elif args.graphics: print(audit(args.graphics,graphics_only=True)["headless"])
    elif args.audit: audit(args.audit)
    else:
        if not args.stage: parser.error("use --stage for the device experiment")
        with phone(): args.audit=series(args)
        print("Run motegi_geometry.py on the Linux host with --capture, then --audit",args.audit)
