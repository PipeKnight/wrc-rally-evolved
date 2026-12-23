"""Time a single raster or upload change against its own TOCA control."""
import argparse
import json
from pathlib import Path
import re
import time

from armsx2_run import connection
from device_slot import phone
from gs_screen_audit import audit as screen_audit
from gs_series import COLUMN_CONTROL,DTM_CONTROL,MATCHED_CONTROL,device_suite,UPLOAD_CONTROL,FEEDBACK_CONTROL,FEEDBACK_TRIALS,PREFIX_CONTROL,TOUR_MODES,TOUR_RING,WORLD_CONTROL
from ordered_audit import audit as live_audit
from ordered_clock_audit import clut_dispatch,column_dispatch,dual_dispatch,inset_dispatch,lane_dispatch,overlay_dispatch,raw_dispatch,tour_dispatch,tour_upload_dispatch
from ordered_live import run_series
from ordered_series import driver_suite, screen, settings
from osc_audit import audit as graphics
from osc_increment import temporary_road
from pilot_gs import TOUR_MIXED,TOUR_OVERLAY
from pilot_manifest import file_hash
from rig_report import save_audit
from run_pilot import HERE, REPOS


TOUR_APK="d4f943bfc988fe14262fb4bb106e3431571bedbef104ae8856f91de7d522ee36"
CLUT_APK="d1fe056809d756065478ac8dbe449b807c9513cd7a839940bad585ed48ac764b"
DTM_TILES="23159198aec6937d29851e6cf5dde397100aad7164de89382f6ad81a0d86d37c"
WORLD_TILES="22a7abb999d4524f02d0cf06de8cfbd3f43f5968e2bc5d478afcd1818760242c"
WORLD_COLUMNS="b80584055295c93db44abf6ac3d589de256ad7d714964b812049204c92bf87b3"
WORLD_COLUMNS_RGB="f9e9095efc4574af2cfff7a34e69bf058af571029429e315632beaf8c013ed25"
WORLD_COLUMNS_RGB2="2ee757ad0a8ec2c484814f554671d2d6e40dccce1617ee88e4a719c0468a2a15"
TOUR_UPLOAD="784a349cc0df991891305b0d6ec24cdb68f9dc72d402957fe41a06c81c07b38a"
DTM_RAW="6dcaceed1d8d09d10901711a5aa2a728efc4d228790de2284aa2e8b34714b420"
DTM_DUAL="18760ac13de2d8fc1eab21b0864d69da2ed5ec38759305bccf8d5debe03009d7"
DTM_APKS={**dict.fromkeys((49,51,53,55),DTM_TILES),62:DTM_RAW,63:DTM_DUAL}
WORLD_APKS={47:TOUR_APK,48:CLUT_APK,50:WORLD_COLUMNS,**dict.fromkeys((52,54,56),WORLD_TILES),57:TOUR_UPLOAD}
WORLD_TAGS={47:"tour",48:"osc-clut",50:"osc-columns",52:"osc-lanes",54:"osc-inset",56:"osc-overlay",57:"tour-upload"}
DTM_TAGS={49:"sweep",51:"dtm-lanes",53:"dtm-inset",55:"dtm-overlay",62:"dtm-raw",63:"dtm-dual"}


def world_archive(mode,digest):
    return digest==WORLD_APKS[mode] or mode==50 and digest in (WORLD_COLUMNS_RGB,WORLD_COLUMNS_RGB2)


def dtm_dispatch(mode,data):
    if mode==49: return data["matched"][49]["general -> sweep"]
    return {51:lane_dispatch,53:inset_dispatch,55:overlay_dispatch,62:raw_dispatch,63:dual_dispatch}[mode](data["clocks"],8700)


def world_dispatch(mode,clocks,first):
    return {47:tour_dispatch,48:clut_dispatch,50:column_dispatch,52:lane_dispatch,
            54:inset_dispatch,56:overlay_dispatch,57:tour_upload_dispatch}[mode](clocks,first)


def dtm_gates(root,state,mode):
    clock,pair=[screen_audit(root/state[k]) for k in ("clock","pair")]
    if (any(v["modes"]!=[0,4,26,mode] or v["stream"]!="run-20261221-034607" or v["apk"]!=DTM_APKS[mode]
            for v in (clock,pair)) or clock["sequence"]!=[26,mode] or
            dtm_dispatch(mode,clock)!=state["clock_dispatch"] or
            any(pair[k]!=state[k] for k in ("noise","savings","improved"))):
        raise ValueError("different DTM clock or paired result")
    return pair


def audit_sweep(folder,mode=49):
    root=folder.parent
    state=json.loads((folder/"series.json").read_text())
    if (mode not in DTM_CONTROL or not state["complete"] or state["game"]!="toca2" or state["arms"]!=[26,mode] or
            state["archive"]!=DTM_APKS[mode] or state["reference"]!="run-20261221-021837"):
        raise ValueError("wrong DTM comparison")
    pair=dtm_gates(root,state,mode)
    if pair["improved"]!=("live" in state) or ("live" in state)!=("comparison" in state):
        raise ValueError("missing or premature DTM live comparison")
    if "retry" in state:
        prior=root/state["retry"]
        old=json.loads((prior/"series.json").read_text())
        if (prior.resolve().parent!=root.resolve() or file_hash(prior/"series.json")!=state["retry_sha256"] or
                old["complete"] or "retry" in old or "retry_sha256" in old or
                any(old[k]!=state.get(k) for k in old if k!="complete") or
                not pair["improved"] or "live" in old or "comparison" in old):
            raise ValueError("different DTM retry source")
    if pair["improved"] and ("retry" in state or mode in (62,63)):
        live=json.loads((root/state["live"]/"series.json").read_text())
        from ordered_live import condition_policy
        if {k:v for k,v in live["condition"].items() if k!="samples"}!=condition_policy(cool_retry=True):
            raise ValueError("missing DTM retry cooling policy")
    out=dict(series=file_hash(folder/"series.json"),dispatch=state["clock_dispatch"],
             paired={k:pair[k] for k in ("noise","savings","median","improved")})
    if pair["improved"]:
        live=root/state["live"]
        meta=json.loads((live/"series.json").read_text())
        if ((meta["screen"],meta["reference"],meta["candidate"],meta["baseline"])!=
                (state["pair"],state["reference"],mode,26)):
            raise ValueError("wrong DTM steering gates")
        out["metrics"]=live_audit(live)["metrics"]
        if out["metrics"]!=state["comparison"]: raise ValueError("different DTM verdict")
    save_audit(folder/"audit.json",out)
    return out


def audit_tour(folder):
    root=folder.parent
    state=json.loads((folder/"series.json").read_text())
    if (not state["complete"] or state["game"]!="toca3" or state["arms"] not in ([b,m] for m,b in WORLD_CONTROL.items() if m not in TOUR_RING) or
            state["reference"]!="run-20261221-063549"):
        raise ValueError("not a complete corrected World Tour series")
    baseline,mode=state["arms"]
    tour=mode in TOUR_MODES
    columns=mode in COLUMN_CONTROL
    if (not world_archive(mode,state["archive"]) or ("mixed_clock" in state)!=tour or
            ("overlay_clock" in state)!=columns):
        raise ValueError("unexpected World Tour build or clock design")
    def checked(key,ref):
        data=screen_audit(root/state[key])
        if (data["modes"]!=[0,4,baseline,mode] or data["apk"]!=state["archive"] or
                data["stream"]!="run-20261221-"+ref):
            raise ValueError("wrong World Tour producer, APK or arms")
        return data
    timed=[]
    clocks=[]
    windows=[("road_clock",5480),("clock",6100)]
    if tour: windows.insert(1,("mixed_clock",TOUR_MIXED))
    if columns: windows.append(("overlay_clock",TOUR_OVERLAY))
    for key,first in windows:
        data=checked(key,"064220" if first in (6100,TOUR_OVERLAY) else "063753")
        dispatch=world_dispatch(mode,data["clocks"],first)
        if data["sequence"]!=[baseline,mode] or dispatch!=state[key+"_dispatch"]:
            raise ValueError("different World Tour clock")
        clocks.append(dispatch)
        rows=json.loads((root/state[key]/"series.json").read_text())["runs"]
        timed.extend(root/name for name,kind,_ in rows if kind=="time")
    if len(set(timed))!=len(timed) or len(timed)!=2*len(windows):
        raise ValueError("missing or reused clock process")
    controls=settings([json.loads((p/"run.json").read_text()) for p in timed])
    pair=checked("pair","064220")
    if (controls!=state["clock_controls"] or any(pair[k]!=state[k] for k in ("noise","savings","improved"))
            or state["restored"]!=json.loads((root/pair["stream"]/"run.json").read_text())["stream"]
            or pair["improved"]!=("live" in state) or ("live" in state)!=("comparison" in state)):
        raise ValueError("changed clock controls or paired verdict")
    graphics(root/"run-20261221-063235",root/state["road_clock"],root/state["pair"],mode)
    out=dict(clocks=clocks,controls=controls,series=file_hash(folder/"series.json"),
             paired={k:pair[k] for k in ("noise","savings","median","improved")})
    if pair["improved"]:
        live=root/state["live"]
        meta=json.loads((live/"series.json").read_text())
        if ((meta["road"],meta["screen"],meta["reference"],meta["candidate"],meta["baseline"])!=
                (state["road_clock"],state["pair"],state["reference"],mode,baseline)):
            raise ValueError("different live gates")
        out["metrics"]=live_audit(live)["metrics"]
        if out["metrics"]!=state["comparison"]: raise ValueError("different steering verdict")
    save_audit(folder/"audit.json",out)
    return out


def series(args):
    args.baseline=MATCHED_CONTROL[args.mode]
    upload=args.mode in UPLOAD_CONTROL
    feedback=args.mode in FEEDBACK_CONTROL
    tour=args.mode in TOUR_MODES
    world=args.mode in WORLD_CONTROL
    third=args.baseline in (15,47)
    args.game="toca3" if third else "toca2"
    root=HERE.parents[1]/REPOS[args.game]/"local/android"
    apk=root/"private-controls"/args.archive[:12]/f"{args.game}-ordered.apk"
    if (world and not world_archive(args.mode,args.archive) or args.mode in DTM_CONTROL and args.archive!=DTM_APKS[args.mode] or
            not re.fullmatch("[0-9a-f]{64}",args.archive) or file_hash(apk)!=args.archive or
            driver_suite(apk)!=device_suite(args.mode)):
        raise ValueError("use the corresponding archived TOCA APK and micro suite")
    args.diagnostic=False
    args.condition=True
    if args.mode in (62,63): args.cool_retry=True
    args.road=None
    if third:
        joint=json.loads((root/"joint-efu-20261221-063228/checked.json").read_text())
        def oracle(key):
            return root/json.loads((root/joint[key]/"series.json").read_text())["reference"]
        road,finish=oracle("road"),oracle("finish")
        args.reference=root/joint["steering"]
    else:
        finish=root/"run-20261221-034607"
        args.reference=root/"run-20261221-021837"
    arms=[args.baseline,args.mode]
    adb=connection(args)
    tag=WORLD_TAGS.get(args.mode) or DTM_TAGS.get(args.mode) or ("upload-join" if upload else "feedback" if feedback else "sprite16")
    out=root/time.strftime(tag+"-%Y%m%d-%H%M%S")
    out.mkdir()
    state=dict(game=args.game,archive=args.archive,arms=arms,reference=args.reference.name,complete=False)
    def save(**fields):
        state.update(fields)
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    if getattr(args,"after_headless",None):
        prior=args.after_headless.resolve()
        if args.mode not in DTM_CONTROL or prior.parent!=root.resolve():
            raise ValueError("use a local DTM tile comparison")
        old=json.loads((prior/"series.json").read_text())
        if (any(old.get(k)!=v for k,v in state.items()) or "live" in old or "comparison" in old or
                "retry" in old or "retry_sha256" in old
                or not dtm_gates(root,old,args.mode)["improved"]):
            raise ValueError("need a complete GS pair followed by an interrupted steering trial")
        save(**old,retry=prior.name,retry_sha256=file_hash(prior/"series.json"))
        args.screen=root/state["pair"]
        args.cool_retry=True
        live=run_series(args)
        save(live=live.name,comparison=live_audit(live)["metrics"],complete=True)
        audit_sweep(out,args.mode)
        print(out.name,state,flush=True)
        return
    save()
    timed=[]
    def clock(ref,key,window=None):
        path=screen(adb,ref,arms,False,archive=args.archive,dispatch_clock=True,turn_clock=window)
        data=screen_audit(path)
        if world:
            join=world_dispatch(args.mode,data["clocks"],window or (6100 if ref==finish else 5480))
            rows=json.loads((path/"series.json").read_text())["runs"]
            timed.extend(json.loads((root/name/"run.json").read_text()) for name,kind,_ in rows if kind=="time")
            state["clock_controls"]=settings(timed)
        elif args.mode in DTM_CONTROL:
            join=dtm_dispatch(args.mode,data)
        else:
            label="upload -> upload" if upload else "fallback -> feedback" if feedback else "fallback -> sprite16"
            join=data["matched"][args.mode][label]
        save(**{key:path.name,key+"_dispatch":join})
        return path
    if third:
        with temporary_road(adb,road,finish):
            args.road=clock(road,"road_clock")
            if tour: clock(road,"mixed_clock",TOUR_MIXED)
    clock(finish,"clock")
    if args.mode in COLUMN_CONTROL: clock(finish,"overlay_clock",TOUR_OVERLAY)
    # The swap verifies every remote file on exit. The finish clock rechecks
    # the complete installed stream against this same manifest before launch.
    if world: save(restored=json.loads((finish/"run.json").read_text())["stream"])
    args.screen=screen(adb,finish,[args.mode],True,baseline=args.baseline,archive=args.archive)
    pair=screen_audit(args.screen)
    if third: graphics(root/joint["control"],args.road,args.screen,args.mode)
    save(pair=args.screen.name,improved=pair["improved"],noise=pair["noise"],savings=pair["savings"])
    if pair["improved"]:
        live=run_series(args)
        save(live=live.name,comparison=live_audit(live)["metrics"])
    save(complete=True)
    if world: audit_tour(out)
    if args.mode in DTM_CONTROL: audit_sweep(out,args.mode)
    print(out.name,state,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",type=int,choices=sorted(MATCHED_CONTROL.keys()-PREFIX_CONTROL.keys()-FEEDBACK_TRIALS.keys()-TOUR_RING.keys()))
    parser.add_argument("--archive")
    parser.add_argument("--after-headless",type=Path,help="Recheck a DTM tile clock and pair before a fresh cooled live series")
    parser.add_argument("--stage",type=Path)
    parser.add_argument("--audit-tour",type=Path)
    parser.add_argument("--audit-sweep",type=Path)
    parser.add_argument("--audit-dtm-lanes",type=Path)
    parser.add_argument("--audit-dtm-inset",type=Path)
    parser.add_argument("--audit-dtm-overlay",type=Path)
    parser.add_argument("--audit-dtm-raw",type=Path)
    parser.add_argument("--audit-dtm-dual",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    args=parser.parse_args()
    if args.audit_dtm_dual:
        print(audit_sweep(args.audit_dtm_dual.resolve(),63))
    elif args.audit_dtm_raw:
        print(audit_sweep(args.audit_dtm_raw.resolve(),62))
    elif args.audit_dtm_overlay:
        print(audit_sweep(args.audit_dtm_overlay.resolve(),55))
    elif args.audit_dtm_inset:
        print(audit_sweep(args.audit_dtm_inset.resolve(),53))
    elif args.audit_dtm_lanes:
        print(audit_sweep(args.audit_dtm_lanes.resolve(),51))
    elif args.audit_sweep:
        print(audit_sweep(args.audit_sweep.resolve()))
    elif args.audit_tour:
        print(audit_tour(args.audit_tour.resolve()))
    else:
        if not (args.mode and args.archive and args.stage): parser.error("select mode, archive and stage")
        with phone():
            series(args)
