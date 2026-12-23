"""Time the DTM mixed batch on its own turn, then verify the entire driving route."""
import argparse
import json
from pathlib import Path
from statistics import median
import time

from armsx2_run import connection
from audio_budget import supply
from device_slot import phone
from dtm_bridge import match_clock,match_increment
from dtm_check import LATE,TURN
from dtm_turn import ROOT,STEERING,ORIGINAL,source
from gs_screen_audit import audit as screen_audit
from gs_series import FEEDBACK_TRIALS,FEEDBACK_V17,MATCHED_CONTROL
from ordered_audit import audit as live_audit
from ordered_clock_audit import matched
from ordered_live import METRICS,feedback_coverage,run_series
from ordered_series import ORDER,screen,settings
from pilot_gs import DTM_CLOCKS,DTM_TURN
from pilot_manifest import file_hash
from rig_report import records,save_audit


FEEDBACK_APK="6eb17abdad9c744fb794d4dbaf5d3aaf191003e842cd53e7d6d7bad261ed1fca"
APKS={43:"d7316806e80838ce1fca469ac71fca012a5cb4b0f3ce822a168018592c9bae9f",
      46:"0534be34fb367ce63a406cd2907e66606cff39227c4c572be42df95a96bac119",
      **dict.fromkeys(FEEDBACK_V17,FEEDBACK_APK),
      60:"7e4a3d31940a04929977bccafe3715ce4f31f1ef7a7d1038afc1d6153640e7d7"}
FIELDS=(*TURN,*LATE)
EXPECTED={9350:(264,63441),9384:(256,63772),9430:(264,63751)}


def load(path):
    return json.loads(path.read_text())


def bridge(ref):
    if file_hash(ref/"dtm-bridge-v1.json")!="85e3b99055e9bab9ea69900ac08a6a9e2a57b055c881393401c76b3b1dc657bd":
        raise ValueError("changed physical turn bridge")
    receipt=load(ref/"dtm-bridge-v1.json")
    summary=receipt["summary"]
    keys={str(f):n for f,(n,_) in EXPECTED.items()}
    if (receipt["stream"]!=load(ref/"run.json")["stream"] or summary["capture"]!=ref.name or
            summary["first"]!=DTM_TURN or set(receipt["draws"])!={"26","43","46"} or
            summary["clock_rasters"]!={m:keys for m in receipt["draws"]} or
            summary["promotions"]!=dict(prefix=47,prefix_prims=375024,feedback=165,feedback_prims=386415)):
        raise ValueError("use the bridge from this turn stream")
    return receipt["draws"]


def checked(path,ref,mode):
    data=screen_audit(path)
    if (data["stream"]!=ref.name or data["apk"]!=APKS[mode] or
            data["modes"]!=[0,4,MATCHED_CONTROL[mode],mode]):
        raise ValueError("wrong stream, control or build")
    if mode==43: feedback_coverage(data["coverage"][43],"turn" if ref!=ORIGINAL else "original")
    return data


def diagnostic(ref,mode,path,first,draws):
    data=checked(path,ref,mode)
    arms=[MATCHED_CONTROL[mode],mode]
    if data["sequence"]!=arms: raise ValueError("unexpected turn clock order")
    a,b=[data["clocks"][m] for m in arms]
    matched(b,a)
    if first==8700:
        if (mode not in (59,60) or ref!=ORIGINAL or a["first"]!=first or len(a["draws"])!=368):
            raise ValueError("wrong original Hockenheim clock")
        return dict(first=first,folder=path.name,rasters=len(a["draws"]),matched=data["matched"][mode],
                    gpu_ms=[a["ms_per_field"],b["ms_per_field"]],workload=a["upload_workload" if mode==59 else "workload"])
    if mode in FEEDBACK_TRIALS:
        count=match_increment(draws,a,b)
    large=[]
    for r in (a,b):
        if mode not in FEEDBACK_TRIALS: count=match_clock(draws[str(r["mode"])],r)
        if r["first"]!=first or count!=EXPECTED[first][0]:
            raise ValueError("wrong turn window or dispatch population")
        big=[d for d in r["draws"] if d["prims"]>=7000]
        label={26:"fallback",43:"feedback",46:"prefix",58:"prefix",59:"feedback",60:"feedback"}[r["mode"]]
        if ([d["field"] for d in big]!=list(range(first,first+8)) or
                sum(d["prims"] for d in big)!=EXPECTED[first][1] or
                any(d["path"]!=(label if first==9384 else "base") for d in big)):
            raise ValueError("missing big raster or incorrect selector")
        large.append(sum(d["ticks"] for d in big)*r["tick"]/8e6)
    key={58:"workload",59:"upload_workload",60:"workload"}.get(mode,"feedback_workload")
    return dict(first=first,folder=path.name,rasters=len(a["draws"]),large_ms=large,
                gpu_ms=[a["ms_per_field"],b["ms_per_field"]],matched=data["matched"][mode],
                workload=a[key])


def windows(path):
    """Keep the original delayed wall panels distinct from the issuing markers."""
    data=load(path/"series.json")
    mode=data["candidate"]
    control=data["baseline"]
    if (mode not in APKS or path.resolve().parent!=ROOT or data["reference"]!=STEERING.name or
            "condition" not in data or control!=MATCHED_CONTROL[mode] or data["apk"]!=APKS[mode]):
        raise ValueError("unmatched prefix live trial")
    order=[control,mode]+[control]*6+[mode if arm else control for arm in ORDER]
    if (len({r["name"] for r in data["runs"]})!=len(order) or
            [(r["mode"],r["diagnostic"]) for r in data["runs"]]!=[(m,i<2) for i,m in enumerate(order)]):
        raise ValueError("incomplete or reordered prefix pairs")
    _,base,_,_=records(ROOT/"run-20261221-101242")
    if list(base)!=list(range(8001,9701)): raise ValueError("incomplete control trace")
    after=0
    expected={}
    for f in base:
        after+=int(f-1 in FIELDS)
        expected[f]=after
    runs=[]
    budgets={}
    for row in data["runs"]:
        m,t,polls,stats=records(ROOT/row["name"])
        if (m["apk"]!=data["apk"] or "acquisition_error" in stats or
                [f for f,_ in polls]!=list(range(8700,9700)) or stats["poll_to_next_buffer_samples"]!=len(polls)
                or list(t)!=list(base) or m["ordered"]["counters"]["mode"]!=row["mode"]):
            raise ValueError("incomplete FIFO or unexpected per-picture MOBILE32 change")
        if row["mode"] in (26,46):
            if any(t[f][5]-base[f][5]!=(expected[f] if row["mode"]==46 else 0) for f in base):
                raise ValueError("wrong prefix promotion fields")
        else:
            feedback_coverage(m["ordered"],"route",[t[f][5] for f in base])
        if row["diagnostic"]: continue
        sound=supply(t,8700,9700,50)
        budgets[row["name"]]=sound
        def wall(lo,hi): return (t[hi][1]-t[lo][1])/1e6/(hi-lo)
        runs.append(dict(name=row["name"],mode=row["mode"],before=wall(9319,9369),
                         turn=wall(9369,9417),after=wall(9417,9467),late=wall(9547,9585),
                         sparse=median(wall(f+3,f+4) for f in LATE),
                         drought_ms=sound["actual"]["ms"],normalized_ms=sound["normalized"]["0"]["ms"],
                         **{k:stats[k] for k in METRICS}))
    medians={str(arm):{k:median(r[k] for r in runs[6:] if r["mode"]==arm)
                       for k in runs[0] if k not in ("name","mode")} for arm in (control,mode)}
    return dict(runs=runs,paired_medians=medians,audio_budgets=budgets)


def markers(mode):
    return (8700,*DTM_CLOCKS) if mode in (59,60) else DTM_CLOCKS


def audit(folder):
    state=load(folder/"series.json")
    ref=ROOT/state["capture"]
    mode=state["mode"]
    if (not state["complete"] or state["archive"]!=APKS[mode] or state["source"]!=source(ref)
            or state["bridge"]!=file_hash(ref/"dtm-bridge-v1.json")):
        raise ValueError("incomplete series or different evidence")
    draws=bridge(ref)
    clocks=[]
    trials=[]
    windows_to_check=markers(mode)
    for name,first in zip(state["clocks"],windows_to_check,strict=True):
        path=ROOT/name
        clocks.append(diagnostic(ORIGINAL if first==8700 else ref,mode,path,first,draws))
        trials.extend(ROOT/p for p,kind,m in load(path/"series.json")["runs"] if kind=="time")
    if (len(trials)!=2*len(windows_to_check) or len(set(trials))!=len(trials)
            or len(set(state["clocks"]))!=len(windows_to_check)):
        raise ValueError("incomplete or reused turn diagnostics")
    out=dict(clocks=clocks,controls=settings([load(p/"run.json") for p in trials]),series=file_hash(folder/"series.json"))
    if mode!=43:
        if checked(ROOT/state["original"],ORIGINAL,mode)["sequence"]:
            raise ValueError("needs a verify-only original screen")
        pair=checked(ROOT/state["pair"],ref,mode)
        out["paired"]={k:pair[k] for k in ("noise","savings","median","improved")}
        if pair["improved"]!=("live" in state): raise ValueError("missing or premature steering trial")
        if pair["improved"]:
            live=ROOT/state["live"]
            meta=load(live/"series.json")
            if (meta["screen"],meta["turn"],meta["candidate"])!=(state["original"],state["pair"],mode):
                raise ValueError("wrong live gates")
            out["metrics"]=live_audit(live)["metrics"]
            out["windows"]=windows(live)
    save_audit(folder/"audit.json",out)
    return out


@phone()
def series(args):
    ref=args.capture.resolve()
    mode=args.mode
    draws=bridge(ref)
    apk=APKS[mode]
    control=MATCHED_CONTROL[mode]
    adb=connection(args)
    folder=ROOT/time.strftime(f"turn-{mode}-%Y%m%d-%H%M%S")
    state=dict(capture=ref.name,mode=mode,archive=apk,source=source(ref),
               bridge=file_hash(ref/"dtm-bridge-v1.json"),complete=False,clocks=[])
    folder.mkdir()
    print(folder,flush=True)
    def save(**fields):
        state.update(fields)
        (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    trials=[]
    for first in markers(mode):
        stream=ORIGINAL if first==8700 else ref
        path=screen(adb,stream,[control,mode],False,archive=apk,dispatch_clock=True,
                    turn_clock=None if first==8700 else first)
        print(diagnostic(stream,mode,path,first,draws),flush=True)
        trials.extend(load(ROOT/p/"run.json") for p,kind,m in load(path/"series.json")["runs"] if kind=="time")
        settings(trials)
        state["clocks"].append(path.name)
        save()
    if mode!=43:
        args.game="toca2"
        args.reference=STEERING
        args.condition=True
        args.diagnostic=False
        args.baseline=control
        args.screen=screen(adb,ORIGINAL,[control,mode],False,archive=apk,verify_only=True)
        checked(args.screen,ORIGINAL,mode)
        save(original=args.screen.name)
        args.turn=screen(adb,ref,[mode],True,baseline=control,archive=apk)
        pair=checked(args.turn,ref,mode)
        save(pair=args.turn.name)
        if pair["improved"]:
            live=run_series(args)
            save(live=live.name)
    save(complete=True)
    return audit(folder)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--capture",type=Path)
    action.add_argument("--audit",type=Path)
    action.add_argument("--windows",type=Path,help="Recheck the complete live series and report turn and audio panels")
    parser.add_argument("--mode",type=int,choices=APKS)
    parser.add_argument("--stage",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    args=parser.parse_args()
    if args.capture and not (args.mode and args.stage):
        parser.error("select an audited DTM turn capture, mode and private stage")
    if args.windows:
        live=args.windows.resolve()
        metrics=live_audit(live)["metrics"]
        report=windows(live)
        save_audit(live/"turn-windows-v1.json",dict(series=file_hash(live/"series.json"),metrics=metrics,**report))
        print(json.dumps(report["paired_medians"],indent=2))
    else:
        print(json.dumps(audit(args.audit) if args.audit else series(args),indent=2))
