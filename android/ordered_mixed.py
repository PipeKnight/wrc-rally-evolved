"""Screen the two independent material changes, then compare one candidate on the fixed steering tape."""
import argparse
import json
from pathlib import Path
import re
import time

from armsx2_run import connection
from gs_screen_audit import audit as screen_audit
from ordered_audit import audit as live_audit
from ordered_live import run_series
from ordered_series import driver_suite,screen
from osc_audit import audit as graphics
from osc_increment import temporary_road
from pilot_manifest import file_hash
from run_pilot import HERE,REPOS


ARMS=(29,31,32,33)


def world_tour_baseline(root,reference):
    # A corrected producer needs its own successful 12 -> 15 steering audit.
    for p in sorted(root.glob("ordered-live-*/audit.json"),reverse=True):
        state=json.loads((p.parent/"series.json").read_text())
        if (state.get("baseline"),state["candidate"],state["reference"])==(12,15,reference.name):
            return 15 if live_audit(p.parent)["metrics"]["timing_pass"] else 12
    return 12


def series(args):
    root=HERE.parents[1]/REPOS[args.game]/"local/android"
    apk=root/"private-controls"/args.archive[:12]/(args.game+"-ordered.apk")
    if (not re.fullmatch("[0-9a-f]{64}",args.archive) or file_hash(apk)!=args.archive or driver_suite(apk)!=3):
        raise ValueError("use the archived mixed-material APK")
    third=args.game=="toca3"
    if third:
        joint=json.loads((root/"joint-efu-20261221-063228/checked.json").read_text())
        def oracle(key):
            return root/json.loads((root/joint[key]/"series.json").read_text())["reference"]
        road,finish=oracle("road"),oracle("finish")
        args.reference=root/joint["steering"]
    else:
        finish=root/"run-20261221-034607"
        args.reference=root/"run-20261221-021837"
    args.baseline=world_tour_baseline(root,args.reference) if third else 26
    args.diagnostic=False
    args.road=None
    adb=connection(args)
    out=root/time.strftime("mixed-%Y%m%d-%H%M%S")
    out.mkdir()
    state=dict(game=args.game,archive=args.archive,baseline=args.baseline,arms=ARMS,complete=False)
    def save(**fields):
        state.update(fields)
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    def check(key,ref,candidates,**kwargs):
        p=screen(adb,ref,candidates,"baseline" in kwargs,archive=args.archive,**kwargs)
        save(**{key:p.name})
        return p,screen_audit(p)
    modes=[12,15,*ARMS] if third else [args.baseline,*ARMS]
    if third:
        with temporary_road(adb,road,finish):
            args.road,_=check("road",road,modes,verify_only=True)
    _,screening=check("screen",finish,modes)
    times=dict(zip(screening["sequence"][1:-1],screening["ms"][1:-1],strict=True))
    args.mode=min(ARMS,key=times.__getitem__)
    save(candidate=args.mode,diagnostic_ms=times)
    # Keep diagnostic clocks in a separate replay after the clean pair.
    args.screen,paired=check("pair",finish,[args.mode],baseline=args.baseline)
    if third: graphics(root/joint["control"],args.road,args.screen,args.mode)
    save(improved=paired["improved"])
    if paired["improved"]:
        before=set(root.glob("ordered-live-*"))
        run_series(args)
        live,=set(root.glob("ordered-live-*"))-before
        save(live=live.name)
        save(verdict=live_audit(live)["metrics"])
    check("clock",finish,ARMS,dispatch_clock=True)
    if third:
        with temporary_road(adb,road,finish):
            check("road_clock",road,ARMS,dispatch_clock=True)
    save(complete=True)
    print(out.name,state)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=("toca2","toca3"))
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--archive",required=True)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    from device_slot import phone
    args=parser.parse_args()
    with phone():
        series(args)
