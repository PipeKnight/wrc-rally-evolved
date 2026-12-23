"""Reproduce the SS1 straight control, author one turn, and challenge a fixed replay with L2."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from armsx2_run import connection
from pilot_manifest import file_hash
from run_pilot import HERE
from verify_install import check
from wrc_route import inspect,road


def series(args):
    root=HERE.parent/"local/android"
    floor=args.floor.resolve()
    if floor.parent!=root: raise ValueError("use the private WRC floor recording")
    apk=root/"wrc-stage.apk"
    if file_hash(apk)!=args.archive: raise ValueError("different stage build")
    course=road(floor)[2]
    out=root/time.strftime("wrc-drive-%Y%m%d-%H%M%S")
    out.mkdir()
    adb=connection(args)
    state=dict(apk=args.archive,course=course["sha256"],floor=floor.name,runs={})
    print(out,state,flush=True)
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    def trial(label,limit,reference=None,*extra):
        logfile=out/(label+".log")
        command=[sys.executable,"-B","-u",HERE/"run_pilot.py","wrc","--rig","--worker","--geometry",
                 "--native32","--fast-until","12900","--end-at",str(limit),"--wrc-matrix","7","--wrc-stage",
                 "--stage",args.stage,"--adb",args.adb,"--port",args.port,"--waits",*extra]
        with logfile.open("w") as log:
            p=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT)
        text=logfile.read_text(errors="replace")
        if p.returncode: print(text[-1800:],flush=True)
        p.check_returncode()
        name,=re.findall(r"^wrc "+args.archive+r" (run-\d{8}-\d{6})$",text,re.M)
        state["runs"][label]=name
        save()
        return root/name,inspect(root/name,floor,reference)
    try:
        if "Success" not in adb("install","-r",apk): raise RuntimeError("stage installation failed")
        _,straight=trial("straight",14600)
        if not straight["original"] or straight["peak_offset_m"]<15: raise ValueError("missing off-line control")
        author,a=trial("author",14900,None,"--drive")
        if not a["moving_turn"]:
            print("Review controller against the measured SS1 trace",a["samples"],flush=True)
        fixed,b=trial("fixed",14900,author,"--inputs",author/"rig-recorded.txt")
        if b["moving_turn"]!=a["moving_turn"]: raise ValueError("steering verdict changed")
        for mask in (256,4096):
            camera,c=trial(f"view-{mask}",14900,fixed,"--inputs",fixed/"rig-input.txt","--wrc-camera",str(mask))
            if c["view"]["distinct"]:
                state["camera"]=camera.name
                break
        state["moving_turn"]=b["moving_turn"]
        state["matched_views"]="camera" in state
        save()
        print(state,flush=True)
    finally:
        check(adb,"wrc",True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("floor",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--archive",required=True)
    series(parser.parse_args())
