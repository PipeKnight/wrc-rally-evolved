"""Rebuild private TOCA screens and WRC matrix measurements from the device receipts."""
import argparse
import json
from pathlib import Path
import re
from statistics import median

from armsx2_run import control
from gs_series import MATCHED_CONTROL,MATCHED_SUITE,ordered_receipt,palette_coverage,receipt
from ordered_live import verify_gate
from ordered_series import ORDER,conditioned_manifests,differences,driver_suite,screen_conditions,settings
from android_rgb import compare_pngs,ordered_report
from pilot_gs import DTM_CLOCKS,DTM_TURN,TOUR_MIXED,TOUR_OVERLAY
from pilot_manifest import build_inputs,file_hash,observed
from rig_report import save_audit
import wrc_matrix
import wrc_series
import ordered_clock_audit


def replay(path,ref,original,summary,digest,kind,mode,*,extra=(),marker=None):
    log=(path/"gs-replay.txt").read_text(errors="replace")
    result=(path/"result.txt").read_text().splitlines()
    m=json.loads((path/"run.json").read_text())
    game=original["game"]
    probe=observed("",log)
    if game=="wrc":
        switch="wrcMatrix"
        detail=wrc_matrix.counters(log,mode)
        name="matrix"
    else:
        switch=name="ordered"
        detail=ordered_receipt(log,mode)
    cmd=["shell","am","instrument","-w","-e","gsReplay",kind]
    if game=="toca2" and summary["first"]==DTM_TURN: cmd+=["-e","gsFirst",str(DTM_TURN)]
    if game=="wrc" and summary["first"]==14460: cmd+=["-e","gsFirst","14460"]
    if game=="wrc" and summary["first"]==14800:
        live=original["command"]
        cmd+=["-e","ss1View",live[live.index("ss1View")+1]]
    cmd+=[*extra,"-e",switch,str(mode),f"org.pipeknight.{game}.pilot/org.pipeknight.mobile.Probe"]
    if (m["command"]!=cmd or m["apk"]!=digest or m["game"]!=game or m["reference"]!=ref.name
            or m["stream"]!=original["stream"] or m["scale"]!=1 or m["surface"] is not None or m["audio"]
            or probe!=m["observed"] or probe["driver"]!=original["observed"]["driver"] or not probe["native32"]
            or probe["present"] or probe["submit_worker"] or m["mode"]!=kind or m.get("marker")!=marker
            or detail!=m[name] or receipt(log,marker or kind)!=summary or m["summary"]!=summary
            or "INSTRUMENTATION_CODE: 0" not in result or "INSTRUMENTATION_RESULT: result=GS replay complete" not in result):
        raise ValueError(f"{path.name}: inconsistent headless receipt")
    times=[s for s in log.splitlines() if s.startswith("[gs-time]")]
    if len(times)!=int(kind=="time") or bool(m.get("timing"))!=bool(times):
        raise ValueError("unexpected headless timing")
    if times:
        values={k:int(v) for k,v in (p.split("=") for p in times[0].split()[1:])}
        n=summary["end"]-summary["first"]
        metrics={k[:-3]+"_ms":round(values[k]/n/1e6,5) for k in ("wall_ns","cpu_ns","process_ns")}
        metrics["peak_kib"]=values["peak_kib"]
        if min(metrics.values())<=0 or m["timing"]!=metrics: raise ValueError("inconsistent time per field")
    return m,detail


def ordered(folder,state,ref,original,summary):
    game=original["game"]
    root=folder.parent
    digest=state["apk"]
    apk=root/"private-controls"/digest[:12]/(game+"-ordered.apk")
    if file_hash(apk)!=digest or game not in ("toca2","toca3"): raise ValueError("wrong archive")
    modes=list(map(int,state["micro"]))
    if modes[:2]!=[0,4] or len(modes)<3: raise ValueError("missing control or forced fallback")
    turn=summary["first"]==DTM_TURN
    for mode in modes[2:]:
        verify_gate(root,folder,digest,mode,game,road_marking=summary["first"]==5480,turn=turn)
    baseline=state.get("baseline",0)
    verify_only=state.get("verify_only",False)
    clock=state.get("dispatch_clock",False)
    alternate=(summary["first"]==5480 and state.get("turn_clock")==TOUR_MIXED and modes[2:] in ([15,47],[47,57]) or
               summary["first"]==6100 and state.get("turn_clock")==TOUR_OVERLAY and modes[2:]==[15,50])
    if ("turn_clock" in state)!=((turn or alternate) and clock) or turn and clock and state["turn_clock"] not in DTM_CLOCKS:
        raise ValueError("missing or misplaced turn diagnostic")
    first=state.get("turn_clock",summary["first"])
    if clock:
        if (state["paired"] or baseline or verify_only or state.get("timeline") or state.get("profile") or
                not ordered_clock_audit.valid_arms(modes[2:])):
            raise ValueError("unexpected clock controls")
        sequence=modes[2:]
    elif verify_only:
        if state["paired"] or baseline or state.get("timeline") or state.get("profile"):
            raise ValueError("unexpected timed or instrumented replay")
        sequence=[]
    elif state["paired"]:
        if (modes[2:-1]!=([baseline] if baseline else []) or
                modes[-1] in MATCHED_CONTROL and MATCHED_CONTROL[modes[-1]]!=baseline):
            raise ValueError("unexpected baseline")
        sequence=[baseline]*6+[modes[-1] if b else baseline for b in ORDER]
    else:
        sequence=[0,*modes[2:],0]
    expect=[("verify",i) for i in modes]+[("time",i) for i in sequence]
    runs=state["runs"]
    if len(set(r[0] for r in runs))!=len(expect) or [(kind,i) for _,kind,i in runs]!=expect:
        raise ValueError("missing, repeated or reordered replay")
    checked={}
    timed=[]
    clocks={}
    manifests=[]
    rgb={}
    for run,kind,i in runs:
        extra=["-e","orderedClock",str(first)] if clock and kind=="time" else []
        m,c=replay(root/run,ref,original,summary,digest,kind,i,extra=extra)
        manifests.append(m)
        text=(root/run/"gs-replay.txt").read_text(errors="replace")
        if kind=="verify":
            detail=ordered_report(apk,text,summary["first"],i)
            if detail is not None: rgb[str(i)]=detail
        elif "[gs-rgb" in text:
            raise ValueError("verification readback during timing")
        if extra:
            clocks[i]=ordered_clock_audit.read(root/run,m,first,i)
            if MATCHED_SUITE.get(i,0)>=5 and clocks[i]["version"]!=driver_suite(apk):
                raise ValueError("wrong matched clock descriptor version")
        elif "clock_sha256" in m:
            raise ValueError("clock in verification or clean run")
        if c!=checked.setdefault(i,c): raise ValueError("different coverage during timing")
        if kind=="time": timed.append(m)
        elif c["device"]!=checked[0]["device"] or c["device"]!=state["micro"][str(i)]["device"]:
            raise ValueError("different driver limits")
    screen_conditions(folder,state,manifests)
    if state.get("rgb",{})!=rgb: raise ValueError("wrong or unmatched RGB coverage")
    palette_coverage(checked)
    if timed and settings(timed)!=state["controls"]: raise ValueError("different controls")
    wall=[m["timing"]["wall_ms"] for m in timed]
    result=dict(apk=digest,stream=ref.name,modes=modes,exact=summary,coverage=checked,sequence=sequence,ms=wall)
    if rgb:
        result["rgb"]=rgb
        result["stream_summary"]=result.pop("exact")
    if clock:
        result.pop("ms")
        result["clocks"]=clocks
        result["matched"]={i:ordered_clock_audit.matched(clocks[sequence[0]],clocks[i]) for i in sequence[1:]}
        for i,r in clocks.items():
            print(i,r["commands"],{k:round(v["ms_per_field"],5) for k,v in r["groups"].items()})
    elif state["paired"]:
        noise=max(100*abs(b-a)/a for a,b in zip(wall[:6:2],wall[1:6:2]))
        changes=differences(wall[6:])
        test=dict(noise=noise,savings=changes,median=median(changes),improved=min(changes)>0 and median(changes)>noise)
        if noise>=5 or any(state[k]!=v for k,v in test.items()): raise ValueError("different paired verdict")
        result.update(test)
        print("A/A",noise,"paired",changes,test["improved"])
    elif not verify_only and state["diagnostic_ms"]!=wall:
        raise ValueError("different diagnostic times")
    if not clock: print(folder.name,summary,dict(zip(modes[2:],wall[1:-1])) if not state["paired"] else wall)
    for i,c in checked.items():
        if i and i!=4:
            print(i,c["counters"]["accepted"],{k:v for k,v in c.items() if k in ("specialized","indexed","solid","decode","palette","sprite16","upload","feedback","prefix","tour","sweep","columns","lanes","inset","overlay","raw","dual")})
    return result


def interrupted_matrix(folder,state,ref,original,summary):
    """The runner stores the last manifest before it checks wakefulness and appends the row."""
    i=len(state["live"])
    if ("comparison" in state or not 2<=i<2+len(wrc_series.ORDER) or
            sorted(folder.glob("live-*.log"))!=[folder/f"live-{j:02}.log" for j in range(i+1)]):
        raise ValueError("not a clean matrix interruption")
    names=[]
    for j in range(i+1):
        log=(folder/f"live-{j:02}.log").read_text(errors="replace")
        name,=re.findall(rf"^wrc {state['apk']} (run-\d{{8}}-\d{{6}})$",log,re.M)
        names.append(name)
    if names[:-1]!=[r["name"] for r in state["live"]] or len(set(names))!=len(names):
        raise ValueError("wrong matrix trial order")
    mode=wrc_series.ORDER[i-2]
    m,metrics=wrc_series.route(folder.parent/names[-1],ref,original,summary,mode,False)
    return [*state["live"],dict(name=names[-1],mode=mode,verify=False,counters=m["matrix"],metrics=metrics)]


def matrix(folder,state,ref,original,summary,floor,*,reject_start=False,reject_wake=False):
    root=folder.parent
    digest=state["apk"]
    apk=root/"wrc-matrix.apk"
    if file_hash(apk)!=digest or summary!=state["oracle"] or tuple(state["planned"])!=wrc_series.ORDER:
        raise ValueError("wrong WRC matrix build, stream or design")
    native=build_inputs(apk,"wrc",None)["libpilot_sha256"]
    checked={}
    timed=[]
    headless=state["headless"]
    manifests=[]
    expect=[("verify",i) for i in range(4)]+[("time",i) for i in (0,1,2,3,0)]
    if [(r["kind"],r["mode"]) for r in headless]!=expect: raise ValueError("wrong GS sequence")
    for r in headless:
        i=r["mode"]
        m,c=replay(root/r["name"],ref,original,summary,digest,r["kind"],i)
        manifests.append(m)
        if not wrc_series.equivalent(checked.setdefault(i,c),c) or r["counters"]!=c or m.get("timing")!=r["timing"]:
            raise ValueError("different matrix coverage")
        if r["kind"]=="time": timed.append(m)
    wrc_series.coverage(checked)
    if settings(timed)!=state["screen_controls"]: raise ValueError("unmatched GS controls")
    print("verified matrix",summary,[m["timing"]["wall_ms"] for m in timed])
    live=state["live"]
    modes=(7,3) if reject_start else (7,3,*wrc_series.ORDER)
    if reject_wake:
        live=interrupted_matrix(folder,state,ref,original,summary)
        modes=modes[:len(live)]
    if (tuple(r["mode"] for r in live)!=modes or
            len({r["name"] for r in headless+live})!=len(headless)+len(live)):
        raise ValueError("incomplete or duplicated matrix sequence")
    controls=[]
    costs=[]
    commands={}
    counts={}
    def shots(p):
        return {f:file_hash(p/f"test-{f}.png") for f in (14000,14500,14599)}
    images=shots(floor)
    fm=json.loads((floor/"run.json").read_text())
    if (fm["floor"]!="record" or fm["route_id"]!=original["route_id"] or
            fm["inputs"]["initial_state_sha256"]!=original["inputs"]["initial_state_sha256"]):
        raise ValueError("different floor reference")
    from contextlib import ExitStack
    from gs_audit import controls as floor_controls,maps
    from wrc_route import FLOOR
    plan=floor/"floor-plan.bin"
    if file_hash(plan)!=FLOOR: raise ValueError("changed SS1 floor plan")
    with ExitStack() as stack:
        _,_,draws=floor_controls(maps(stack,plan),14300,14400)
        if (max(draws)!=14600 or int(state["joined"][0].split()[1])!=draws[14600][0] or
                draws[14599][0]!=109299508):
            raise ValueError("lifetime totals do not match the final floor draw")
    for j,r in enumerate(live):
        path=root/r["name"]
        i=r["mode"]
        verify=j<2
        meta,t=wrc_series.route(path,ref,original,summary,i,verify)
        manifests.append(meta)
        cmd=meta["command"].copy()
        for key,value in (("wrcMatrix",i),("wrcCheck",int(verify)),("waits",int(verify)),("clean",int(not verify))):
            if cmd.count(key)!=1 or cmd[cmd.index(key)+1]!=str(value): raise ValueError("wrong live controls")
            cmd[cmd.index(key)+1]="0"
        log=(path/"runtime-waits.txt").read_text(errors="replace")
        raw=observed((path/"timing.log").read_text(),log)
        c=meta["matrix"]
        if (meta["apk"]!=digest or meta["inputs"]["libpilot_sha256"]!=native or meta["variant"]!="matrix"
                or cmd!=commands.setdefault(verify,cmd) or raw!=meta["observed"] or "0x00257220..0x00257600" not in log
                or wrc_matrix.joined(log)!=state["joined"]
                or r["verify"]!=verify or t!=r["metrics"] or c!=r["counters"]
                or not wrc_series.equivalent(c,counts.setdefault(i,c))):
            raise ValueError("inconsistent WRC live build or telemetry")
        if verify:
            compare_pngs(floor,path,wrc_series.FLOOR_SHOTS,wrc_series.EXTENT)
            if j: compare_pngs(root/live[0]["name"],path,wrc_series.FLOOR_SHOTS,wrc_series.EXTENT)
        else:
            costs.append(t)
            controls.append(meta)
    if reject_wake:
        order={f"{label}-{j:02}":r["name"] for label,rows in (("headless",headless),("live",live))
               for j,r in enumerate(rows)}
        if conditioned_manifests(folder,state,"wrc",order)!=manifests:
            raise ValueError("different matrix power evidence")
        prior=settings(manifests[:-1])
        before,after=[settings([dict(before=manifests[-1][k],after=manifests[-1][k])]) for k in ("before","after")]
        if (state["screen_controls"]!=prior or state.get("controls",prior)!=prior or before!=prior or
                after!=dict(prior,wakefulness=after["wakefulness"]) or
                {before["wakefulness"],after["wakefulness"]}!={"Dozing","Awake"}):
            raise ValueError("no isolated final wakefulness change")
        return dict(accepted=False,series=file_hash(folder/"series.json"),screen=checked,live=counts,
                    samples=state["samples"],failed=live[-1]["name"],before=before,after=after)
    if reject_start:
        # The historical unconditioned run stopped at the first clean launch.
        from ordered_live import CEILINGS,check_operating_range
        if ("comparison" in state or "condition" in state or "samples" in state or
                sorted(folder.glob("live-*.log"))!=[folder/f"live-{j:02}.log" for j in range(3)]):
            raise ValueError("not a pre-launch matrix rejection")
        for m in manifests[:-1]: check_operating_range(m)
        if settings(manifests[:-1])!=state["screen_controls"]: raise ValueError("earlier device change")
        text=(folder/"live-02.log").read_text()
        name,=re.findall(rf"^wrc {digest} (run-\d{{8}}-\d{{6}})$",text,re.M)
        path=root/name
        aborted=json.loads((path/"run.json").read_text())
        cmd=aborted["command"]
        def caps(snapshot): return tuple(int(snapshot[f"policy{i}_max_khz"]) for i in (3,7))
        if (list(path.iterdir())!=[path/"run.json"] or "operating range changed" not in text or
                "after" in aborted or aborted["inputs"]!=manifests[-1]["inputs"] or aborted["apk"]!=digest or
                aborted["route_id"]!=original["route_id"] or cmd[cmd.index("wrcMatrix")+1]!="4" or
                cmd[cmd.index("clean")+1]!="1" or caps(manifests[-1]["before"])!=CEILINGS or
                any(a>=b for q in (manifests[-1]["after"],aborted["before"]) for a,b in zip(caps(q),CEILINGS))):
            raise ValueError("no demonstrated CPU ceiling drop before the first timed process")
        return dict(accepted=False,series=file_hash(folder/"series.json"),screen=checked,live=counts,
                    completed={r["name"]:file_hash(root/r["name"]/"run.json") for r in headless+live},
                    failed=name,manifest=file_hash(path/"run.json"),after=caps(manifests[-1]["after"]),
                    before=caps(aborted["before"]))
    if wrc_series.power(folder,state,manifests)!=state["controls"]: raise ValueError("unmatched SS1 device")
    wrc_series.coverage({i:counts[i+4] for i in range(4)})
    for key in ("runs","vertices","adc","shapes","rejected","batches","prims","entries","tiles","words"):
        if counts[3][key]!=counts[7][key]: raise ValueError("registration changed GS work")
    result=wrc_series.paired(modes[2:],costs)
    if (settings(controls)!=state["controls"] or result["noise"]["wall_ms"]>=5
            or json.loads(json.dumps(result))!=state["comparison"]):
        raise ValueError("different matrix decision")
    print(result)
    return dict(apk=digest,libpilot=native,images=images,screen=checked,live=counts,metrics=result)


def audit(folder,floor=None,*,reject_start=False,reject_wake=False):
    if reject_start and reject_wake: raise ValueError("choose a single matrix interruption")
    folder=folder.resolve()
    state=json.loads((folder/"series.json").read_text())
    ref=folder.parent/state["reference"]
    original,summary,_=control(ref)
    for name,value in original["stream"].items():
        if file_hash(ref/name)!=value: raise ValueError("changed reference: "+name)
    if original["game"]=="wrc":
        if floor is None: raise ValueError("pass --floor for the WRC image check")
        result=matrix(folder,state,ref,original,summary,floor,reject_start=reject_start,reject_wake=reject_wake)
        if reject_start or reject_wake:
            path=folder/("rejected-wake-v1.json" if reject_wake else "rejected-start-v1.json")
            save_audit(path,result)
            print("rejected",result["failed"],result["after"],result["before"],file_hash(path))
            return result
    else:
        if reject_start or reject_wake: raise ValueError("a matrix rejection requires WRC")
        result=ordered(folder,state,ref,original,summary)
    save_audit(folder/"screen-audit.json",result)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path,nargs="+")
    parser.add_argument("--floor",type=Path)
    reject=parser.add_mutually_exclusive_group()
    reject.add_argument("--reject-start",action="store_true")
    reject.add_argument("--reject-wake",action="store_true")
    args=parser.parse_args()
    for folder in args.folder: audit(folder,args.floor,reject_start=args.reject_start,reject_wake=args.reject_wake)
