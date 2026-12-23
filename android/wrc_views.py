"""Replay two fixed SS1 cameras on an unseen section with a frozen marker classifier."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from armsx2_run import connection
from gs_audit import verify
from gs_series import receipt,run
from joint_series import compact
from pilot_manifest import file_hash
from run_pilot import HERE
from verify_install import check
import wrc_lineage
import wrc_mark_run
from wrc_route import inspect,read
from wrc_stage import UNSEEN,directory


def controls(folder):
    root=folder.parent
    series=json.loads((folder/"series.json").read_text())
    if not series.get("moving_turn") or not series.get("matched_views"):
        raise ValueError("two verified views of a moving SS1 turn required")
    runs=series["runs"]
    floor=root/series["floor"]
    straight=root/runs["straight"]
    fixed=root/runs["fixed"]
    camera=root/series["camera"]
    a=inspect(straight,floor)
    b=inspect(fixed,floor,root/runs["author"])
    c=inspect(camera,floor,fixed)
    if (not a["original"] or not b["moving_turn"] or not c["moving_turn"] or not c["view"]["distinct"]
            or any(t["course"]!=series["course"] or t["apk"]!=series["apk"] for t in (a,b,c))):
        raise ValueError("unmatched SS1 inputs")
    initial,first,second=(read(p)[3] for p in (straight,fixed,camera))
    markers=range(UNSEEN,UNSEEN+8)
    gap=min(first[f][12] for f in markers)-max(initial[f][12] for f in wrc_lineage.FIELDS)
    shift=min(math.dist(first[f][16:19],second[f][16:19]) for f in markers)
    if gap<10 or shift<=.5: raise ValueError("insufficient station or eye separation")
    print("minimum station separation",gap,"minimum eye shift",shift,flush=True)
    return floor,(fixed,camera),dict(gap_m=gap,eye_m=shift,station_m=[first[f][12] for f in markers])


def validated_first(previous,state,adb,floor,reference):
    """Only reuse a complete, verified camera. These are untimed controls."""
    from gs_screen_audit import replay
    from wrc_mark_audit import load
    from wrc_pass_run import reference as source
    root=floor.parent
    if previous.parent!=root or not previous.name.startswith("ss1-views-"):
        raise ValueError("use a private SS1 camera series")
    old=json.loads((previous/"series.json").read_text())
    if (old.get("complete") or len(old["views"])!=1 or
            any(old[k]!=v for k,v in state.items() if k!="views")):
        raise ValueError("expected one prior view with the same drive, producer and frozen classes")
    data=old["views"][0]
    for key,prefix in (("capture","run"),("verified","gs-verify"),("marks","wrc-marks")):
        if not re.fullmatch(prefix+r"-\d{8}-\d{6}",data[key]):
            raise ValueError("invalid camera evidence path")
    path=root/data["capture"]
    m,summary,where=source(path)
    marks=load(root/data["marks"])
    if (data["reference"]!=reference.name or data["directory"]!=directory(0) or
            not where.endswith(directory(0)) or summary["first"]!=UNSEEN or summary!=data["summary"] or
            marks["capture"]!=path.name or marks["trace"]!=path.name or marks["frozen_from"]!=state["classes"] or
            marks["apk"]!=state["markers"] or marks["signature"]!=data["signature"] or
            not inspect(path,floor,reference)["moving_turn"] or verify(path)["gif_sha256"]!=data["gif"] or
            wrc_lineage.audit(path,path)["semantic_sha256"]!=data["signature"]):
        raise ValueError("different first camera evidence")
    replay(root/data["verified"],path,m,summary,state["archive"],"verify",3)
    for k,v in m["stream"].items():
        if adb("shell","sha256sum",where+k).split()[0]!=v:
            raise ValueError("first camera stream changed on the phone")
    return data


def series(args):
    root=HERE.parent/"local/android"
    if args.drive.resolve().parent!=root or args.classes.resolve().parent!=root:
        raise ValueError("use the private SS1 drive and original classes")
    floor,views,geometry=controls(args.drive.resolve())
    capture=root/"wrc-views.apk"
    marker=root/"wrc-view-marks.apk"
    if file_hash(capture)!=args.archive or file_hash(marker)!=args.markers:
        raise ValueError("different SS1 view probes")
    training=json.loads((args.classes/"series.json").read_text())
    if training["first"]!=14320 or not training.get("complete"): raise ValueError("missing frozen classifier")
    if shutil.disk_usage(root).free<20_000_000_000: raise ValueError("retire obsolete captures first")
    out=root/time.strftime("ss1-views-%Y%m%d-%H%M%S")
    state=dict(drive=args.drive.name,classes=args.classes.name,plan=training["plan"],geometry=geometry,
               archive=args.archive,markers=args.markers,views=[])
    adb=connection(args)
    if getattr(args,"resume",None):
        previous=args.resume.resolve()
        state["views"].append(validated_first(previous,state,adb,floor,views[0]))
        state["resumed_from"]=previous.name
    out.mkdir()
    print(out,state,flush=True)
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    for view,reference in enumerate(views):
        if view<len(state["views"]): continue
        try:
            log=out/f"view-{view}.log"
            command=[sys.executable,"-B","-u",HERE/"run_pilot.py","wrc","--rig","--worker","--geometry",
                     "--native32","--fast-until","12900","--end-at","14900","--wrc-matrix","7","--wrc-stage",
                     "--stage",args.stage,"--adb",args.adb,"--port",args.port,"--inputs",reference/"rig-input.txt",
                     "--gs-capture","--ss1-view",str(view),"--install"]
            with log.open("w") as stream:
                status=subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT)
            text=log.read_text(errors="replace")
            if status.returncode: print(text[-2100:],flush=True)
            status.check_returncode()
            name,=re.findall(r"^wrc "+args.archive+r" (run-\d{8}-\d{6})$",text,re.M)
            path=root/name
            data=dict(reference=reference.name,capture=name,directory=directory(view))
            state["views"].append(data)
            save()
            if not inspect(path,floor,reference)["moving_turn"]: raise ValueError("different trajectory in probe")
            audit=verify(path)
            (path/"stream-audit.json").write_text(json.dumps(audit,indent=2)+"\n")
            summary=receipt((path/"runtime-waits.txt").read_text(errors="replace"),"record")
            if (summary["pictures"],summary["reads"],summary["fifo"])!=(12,12,0):
                raise ValueError("unexpected SS1 consumer sequence")
            replay,meta=run(adb,root,"wrc",capture,path,"verify",summary,matrix=3)
            if meta["apk"]!=args.archive: raise ValueError("changed SS1 replay executable")
            data.update(verified=replay.name,summary=summary,gif=audit["gif_sha256"])
            save()
        finally:
            check(adb,"wrc",True)
        compact(path,journals=True)
        data["signature"]=wrc_lineage.audit(path,path)["semantic_sha256"]
        save()
        marks=wrc_mark_run.series(argparse.Namespace(trace=path,capture=path,classes=args.classes,
                                                     adb=args.adb,port=args.port))
        data["marks"]=marks.name
        save()
    a,b=state["views"]
    if a["gif"]==b["gif"] or a["signature"]==b["signature"]:
        raise ValueError("second camera submitted the same geometry")
    state["complete"]=True
    save()
    print(out,state,flush=True)
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drive",type=Path)
    parser.add_argument("classes",type=Path)
    parser.add_argument("--archive",required=True)
    parser.add_argument("--markers",required=True)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--resume",type=Path,help="Revalidate an untimed first view and capture the second in a new series")
    from device_slot import phone
    args=parser.parse_args()
    with phone():
        series(args)
