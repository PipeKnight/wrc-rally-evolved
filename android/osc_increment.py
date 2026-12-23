"""Screen an incremental GS change on the two archived, matched World Tour oracles."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re

from armsx2_run import connection,control
from gs_screen_audit import audit as screen_audit
from ordered_audit import audit as live_audit
from ordered_live import run_series
from ordered_series import screen
from osc_audit import audit as graphics
from pilot_manifest import file_hash
from run_pilot import HERE,REPOS


BASE="/sdcard/Android/data/org.pipeknight.toca3.pilot/files/"
FILES=("gs-begin.bin","gs-end.bin","gs-packets.bin","gs-pictures.bin")


@contextmanager
def temporary_road(adb,road,finish):
    a,start,_=control(road)
    b,end,_=control(finish)
    if (a["game"]!="toca3" or b["game"]!="toca3" or (start["first"],end["first"])!=(5480,6100)
            or any(a[k]!=b[k] for k in ("observed","route_id","inputs"))
            or not a.get("joint_vu") or not b.get("joint_vu")):
        raise ValueError("different World Tour producers")
    def remote(name):
        return adb("shell","sha256sum",BASE+name).split()[0]
    for name in FILES:
        if (file_hash(road/name)!=a["stream"][name] or file_hash(finish/name)!=b["stream"][name]
                or remote(name)!=b["stream"][name]):
            raise ValueError("start with the verified 6100 stream on the phone: "+name)
    def replace(root,old,new,name):
        if old==new: return
        temp=adb("shell","mktemp",BASE+"swap.XXXXXXXX")
        if not re.fullmatch(re.escape(BASE)+r"swap\.[a-zA-Z0-9]{8}",temp):
            raise ValueError("invalid private staging path")
        try:
            adb("push",root/name,temp)
            if adb("shell","sha256sum",temp).split()[0]!=new or remote(name)!=old:
                raise ValueError("different source or destination: "+name)
            adb("shell","mv","-f",temp,BASE+name)
        finally:
            adb("shell","rm","-f",temp)
        if remote(name)!=new: raise ValueError("wrong installed stream: "+name)
    try:
        for name in FILES: replace(road,b["stream"][name],a["stream"][name],name)
        yield
    finally:
        for name in FILES:
            if remote(name)!=b["stream"][name]:
                replace(finish,a["stream"][name],b["stream"][name],name)
        print("Restored and verified",finish.name,flush=True)


def series(args):
    root=HERE.parents[1]/REPOS["toca3"]/"local/android"
    if (args.mode==61)!=(args.baseline==47) or args.mode==61 and not args.condition:
        raise ValueError("TourRing requires a conditioned 47 to 61 comparison")
    if args.joint.resolve().parent!=root: raise ValueError("use a private joint series")
    previous=json.loads((args.joint/"checked.json").read_text())
    def oracle(key):
        return root/json.loads((root/previous[key]/"series.json").read_text())["reference"]
    road,finish=oracle("road"),oracle("finish")
    if (not re.fullmatch("[0-9a-f]{64}",args.archive) or
            file_hash(root/"private-controls"/args.archive[:12]/"toca3-ordered.apk")!=args.archive
            or args.mode==args.baseline):
        raise ValueError("wrong APK or modes")
    adb=connection(args)
    if getattr(args,"after_headless",None):
        args.road,args.screen=(p.resolve() for p in args.after_headless)
        for folder,oracle_path in ((args.road,road),(args.screen,finish)):
            if folder.parent!=root or not re.fullmatch(r"ordered-gs-\d{8}-\d{6}",folder.name):
                raise ValueError("use complete local World Tour screens")
            state=json.loads((folder/"series.json").read_text())
            if (state["reference"]!=oracle_path.name or state["apk"]!=args.archive or
                    list(map(int,state["micro"]))!=[0,4,args.baseline,args.mode] or
                    state.get("verify_only",False)!=(folder==args.road) or state["paired"]!=(folder==args.screen)):
                raise ValueError("unmatched prior World Tour screens")
        screen_audit(args.road)
        meta,_,_=control(finish)
        for name in FILES:
            if adb("shell","sha256sum",BASE+name).split()[0]!=meta["stream"][name]:
                raise ValueError("finish stream was not restored")
    else:
        with temporary_road(adb,road,finish):
            args.road=screen(adb,road,[args.baseline,args.mode],False,archive=args.archive,verify_only=True)
            screen_audit(args.road)
        args.screen=screen(adb,finish,[args.mode],True,baseline=args.baseline,archive=args.archive)
    result=screen_audit(args.screen)
    graphics(root/previous["control"],args.road,args.screen,args.mode)
    if not result["improved"]:
        print("Rejected: no repeatable GS improvement on 6100–6200")
        return
    args.reference=root/previous["steering"]
    args.game="toca3"
    args.diagnostic=False
    live_audit(run_series(args))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("joint",type=Path)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--archive",required=True)
    parser.add_argument("--mode",type=int,choices=(*range(14,34),36,39,61),default=15)
    parser.add_argument("--baseline",type=int,choices=(12,15,47),default=12)
    parser.add_argument("--after-headless",type=Path,nargs=2,metavar=("ROAD","FINISH"),
                        help="Re-audit both complete screens and start all live trials afresh")
    parser.add_argument("--condition",action="store_true")
    parser.add_argument("--cool-retry",action="store_true")
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    from device_slot import phone
    args=parser.parse_args()
    if args.cool_retry and not args.condition: parser.error("use --condition with --cool-retry")
    with phone():
        series(args)
