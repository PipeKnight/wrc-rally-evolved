"""Recheck small palette and indexed gains against the verified Hockenheim control."""
import argparse
import json
from pathlib import Path
import re
import time

from armsx2_run import connection
from device_slot import phone
from gs_screen_audit import audit as screen_audit
from ordered_audit import audit as live_audit
from ordered_live import run_series
from ordered_series import driver_suite,screen
from pilot_manifest import file_hash
from run_pilot import HERE,REPOS


ROOT=HERE.parents[1]/REPOS["toca2"]/"local/android"
INDEXED=(28,29,30)
PALETTE=(34,35)


def checked_screen(name,ref,digest,modes,paired):
    """Only reuse whole, independently re-audited screens. Never resume live pairs."""
    if not re.fullmatch(r"ordered-gs-\d{8}-\d{6}",name): raise ValueError("invalid GS series")
    path=ref.parent/name
    data=screen_audit(path)
    if (data["apk"]!=digest or data["stream"]!=ref.name or data["modes"]!=[0,4,*modes] or
            ("improved" in data)!=paired or not paired and data["sequence"]!=[0,*modes,0]):
        raise ValueError("different Hockenheim build, capture or design")
    return path,data


def series(args):
    root=ROOT
    apk=root/"private-controls"/args.archive[:12]/"toca2-ordered.apk"
    if not re.fullmatch("[0-9a-f]{64}",args.archive) or file_hash(apk)!=args.archive or driver_suite(apk)!=3:
        raise ValueError("use the archived palette build with suite v3")
    prior=root/"ordered-live-20261221-100109"
    meta=json.loads((prior/"series.json").read_text())
    if (meta["baseline"],meta["candidate"])!=(15,26) or not live_audit(prior)["metrics"]["timing_pass"]:
        raise ValueError("unverified Hockenheim control")
    args.game="toca2"
    args.reference=root/meta["reference"]
    args.baseline=26
    args.diagnostic=False
    if getattr(args,"cool_retry",False) and not args.condition:
        raise ValueError("use --condition with --cool-retry")
    ref=root/"run-20261221-034607"
    adb=connection(args)
    state_file="rig-dtm-8000.state"
    checkpoint=json.loads((args.reference/"run.json").read_text())["inputs"]["initial_state_sha256"]
    remote="/sdcard/Android/data/org.pipeknight.toca2.pilot/files/"+state_file
    if adb("shell","sha256sum",remote).split()[0]!=checkpoint:
        raise ValueError("wrong Hockenheim checkpoint")
    source=getattr(args,"after_headless",None)
    prior_pair=None
    if source:
        source=source.resolve()
        if source.parent!=root or not re.fullmatch(r"polish-\d{8}-\d{6}",source.name):
            raise ValueError("use a private polish series")
        prev=json.loads((source/"series.json").read_text())
        if (prev["complete"] or prev["apk"]!=args.archive or prev["prior"]!=prior.name or
                prev["checkpoint"]!=checkpoint or prev["baseline"]!=26 or len(prev["trials"])!=1):
            raise ValueError("expected an interruption after the first GS pair")
        initial,result=checked_screen(prev["screen"],ref,args.archive,[26,*PALETTE,*INDEXED],False)
        prior_pair=checked_screen(prev["trials"][0]["pair"],ref,args.archive,[26,34],True)
    out=root/time.strftime("polish-%Y%m%d-%H%M%S")
    out.mkdir()
    state=dict(apk=args.archive,prior=prior.name,baseline=args.baseline,checkpoint=checkpoint,trials=[],complete=False)
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    if source:
        state["headless_from"]=source.name
        state["headless_sha256"]=file_hash(source/"series.json")
    else:
        initial=screen(adb,ref,[26,*PALETTE,*INDEXED],False,archive=args.archive)
        result=screen_audit(initial)
    times=dict(zip(result["sequence"][1:-1],result["ms"][1:-1],strict=True))
    # Both original prefix widths get independent pairs. The diagnostic
    # time chooses only which indexed implementation to recheck.
    state.update(screen=initial.name,diagnostic_ms=times,selected=[*PALETTE,min(INDEXED,key=times.__getitem__)])
    if source and (prev["selected"]!=state["selected"] or prev["diagnostic_ms"]!={str(k):v for k,v in times.items()}):
        raise ValueError("changed indexed choice or screen times")
    save()
    for mode in state["selected"]:
        args.mode=mode
        if prior_pair and mode==34:
            args.screen,pair=prior_pair
        else:
            args.screen=screen(adb,ref,[mode],True,baseline=args.baseline,archive=args.archive)
            pair=screen_audit(args.screen)
        row=dict(mode=mode,pair=args.screen.name,improved=pair["improved"],noise=pair["noise"],savings=pair["savings"])
        if prior_pair and mode==34 and prev["trials"]!=[row]: raise ValueError("changed or already timed first arm")
        state["trials"].append(row)
        save()
        if not pair["improved"]: continue
        folder=run_series(args)
        row.update(live=folder.name,comparison=live_audit(folder)["metrics"])
        save()
    state["complete"]=True
    save()
    print(out.name,state,flush=True)
    return out,state


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--archive",required=True)
    parser.add_argument("--after-headless",type=Path,help="Recheck the diagnostic and completed 26/34 pair before fresh live runs")
    parser.add_argument("--condition",action="store_true")
    parser.add_argument("--cool-retry",action="store_true")
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    args=parser.parse_args()
    with phone():
        series(args)
