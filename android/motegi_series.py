"""Run the signed RRE presentation matrix, retaining failed cells and restoring the stock pilot."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from armsx2_run import connection
import motegi_audit as audit
import motegi_device
from pilot_manifest import build_inputs,file_hash
from run_pilot import HERE,REPOS
from verify_install import check


ROOT=HERE.parents[1]/REPOS["rre"]/"local/android"


def series(args):
    root=ROOT
    adb=connection(args)
    background=args.background
    if not background: motegi_device.foreground(adb)
    apk=root/"rre-motegi.apk"
    if not re.fullmatch("[0-9a-f]{64}",args.archive): raise ValueError("invalid Motegi APK digest")
    archived=root/"private-controls"/args.archive[:12]/apk.name
    if archived.exists(): apk=archived
    digest=file_hash(apk)
    if digest!=args.archive or not re.fullmatch("[0-9a-f]{64}",digest):
        raise ValueError("use the pinned Motegi pilot")
    saved=root/"private-controls"/digest[:12]/apk.name
    saved.parent.mkdir(parents=True,exist_ok=True)
    if not saved.exists(): saved.hardlink_to(apk)
    if file_hash(saved)!=digest: raise ValueError("different saved Motegi pilot")
    ref=audit.load(root/audit.REFERENCE/"run.json")
    inputs=build_inputs(apk,"rre",args.stage)
    native=inputs["libpilot_sha256"]
    if (dict(ref["inputs"],libpilot_sha256=native)!=inputs or
            ref["apk"]!=file_hash(root/"rre-vk-arm64.apk")):
        raise ValueError("different Motegi archives or stock pilot")
    folder=root/time.strftime("motegi-background-%Y%m%d-%H%M%S" if background else "motegi-%Y%m%d-%H%M%S")
    folder.mkdir()
    state=dict(apk=digest,reference=audit.REFERENCE,runs=[],background=background,complete=False)
    def save():
        (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    print(folder,digest,flush=True)
    base=motegi_device.protocol(apk,background)
    base["preflight"]=not background
    try:
        if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
        for index,(phase,mode,depth) in enumerate(audit.sequence(background)):
            cmd=[sys.executable,"-B","-u",HERE/"run_pilot.py","rre","--stage",args.stage,
                 "--adb",args.adb,"--port",args.port,"--native32","--fast-until","5500","--worker",
                 "--rig","--motegi",str(mode),"--flight",str(depth),"--waits" if phase=="verify" else "--clean"]
            if phase=="profile": cmd.append("--motegi-detail")
            if background: cmd.append("--motegi-background")
            if apk==archived: cmd+=["--motegi-archive",digest]
            logfile=folder/f"{index:02}-{phase}-{mode}-{depth}.log"
            with logfile.open("w") as log:
                proc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
            text=logfile.read_text(errors="replace")
            if proc.returncode: print(text[-1800:],flush=True)
            proc.check_returncode()
            name,=re.findall(r"^rre "+digest+r" (run-\d{8}-\d{6})$",text,re.M)
            state["runs"].append(name)
            save()
            result=audit.trial(root/name,phase,mode,depth,digest,native,ref,base,background=background)
            (root/name/"motegi-audit.json").write_text(json.dumps(result,indent=2)+"\n")
            print(name,phase,mode,depth,result["metrics"]["wall_ms"],result.get("display",{}).get("verified"),
                  result.get("gpu",{}).get("compute_ms"),flush=True)
        state["complete"]=True
        save()
    finally:
        check(adb,"rre",True)
    return audit.audit(folder)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--archive",required=True)
    parser.add_argument("--background",action="store_true",help="separate diagnostic; excludes both SurfaceView cells")
    from device_slot import phone
    args=parser.parse_args()
    with phone():
        series(args)
