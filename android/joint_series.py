"""Verify the generator fix on the original World Tour control and steering route."""
import argparse
import ctypes
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from armsx2_run import connection
from joint_audit import check as compare
from ordered_series import screen
from osc_audit import audit
from osc_route import inspect
from pilot_manifest import file_hash
from run_pilot import HERE, REPOS
from verify_install import check


def compact(folder,*,journals=False):
    """Keep the original byte streams and verify them across NTFS compression."""
    meta=json.loads((folder/"run.json").read_text())
    if sys.platform!="win32": return
    size=ctypes.windll.kernel32.GetCompressedFileSizeW
    size.restype=ctypes.c_ulong
    saved=0
    files=dict(meta.get("stream",meta.get("vu_probe",{})))
    if journals: files.update(meta["wrc_trace"])
    for name,digest in files.items():
        if not re.fullmatch(r"(?:(?:vu-|gs-)[a-z]+|wrc-(?:lineage|path1))\.bin",name): continue
        path=folder/name
        if file_hash(path)!=digest: raise ValueError(f"{name}: wrong input")
        before=size(str(path),None)
        if before==0xffffffff: raise ctypes.WinError()
        subprocess.run(["compact.exe","/c","/q",path],check=True,stdout=subprocess.PIPE)
        if file_hash(path)!=digest: raise ValueError(f"{name}: wrong output")
        after=size(str(path),None)
        if after==0xffffffff: raise ctypes.WinError()
        saved+=before-after
    print(folder.name,"compressed and verified, saved",saved,"bytes; free",shutil.disk_usage(folder).free,flush=True)


def series(args):
    root=HERE.parents[1]/REPOS["toca3"]/"local/android"
    adb=connection(args)
    if not re.fullmatch("[0-9a-f]{64}",args.archive): raise ValueError("use full ordered digest")
    apk=root/"private-controls"/args.archive[:12]/"toca3-ordered.apk"
    if file_hash(apk)!=args.archive: raise ValueError("missing private ordered build")
    out=root/time.strftime("joint-efu-%Y%m%d-%H%M%S")
    out.mkdir()
    print(out,flush=True)
    usb=["--stage",args.stage,"--adb",args.adb,"--port",args.port]
    def launch(label,script,*options):
        logfile=out/(label+".log")
        with logfile.open("w") as stream:
            p=subprocess.run([sys.executable,"-B","-u",HERE/script,*options],stdout=stream,stderr=subprocess.STDOUT)
        text=logfile.read_text(errors="replace")
        if p.returncode: print(text[-2400:],flush=True)
        p.check_returncode()
        return text
    def rig(label,*extra):
        text=launch(label,"run_pilot.py","toca3","--osc","--rig","--worker","--native32","--waits",
                    "--install","--joint-vu","--fast-until","4500","--rig-state","load",*extra,*usb)
        match=re.search(r"^toca3 ([0-9a-f]{64}) (run-\d{8}-\d{6})$",text,re.M)
        if not match: raise ValueError("missing live build receipt")
        print(label,*match.groups(),flush=True)
        return root/match[2]
    def efu(label,path):
        text=launch(label,"vu_efu_run.py",path,"--joint",*usb)
        print(text[text.rfind("fallback=2888"):],flush=True)
    efu("original-corpus",args.original)
    try:
        corrected=rig("corrected","--vu-probe")
        compare(args.original,corrected)
        efu("corrected-corpus",corrected)
        compact(corrected)
        author=rig("author","--drive")
        replay=rig("fixed","--inputs",author/"rig-recorded.txt")
        if not inspect(replay,author)["moving_on_track"]: raise ValueError("off track")
        compare(args.steering,replay)
    finally:
        check(adb,"toca3",True)
    screens=[]
    for first in (5480,6100):
        if shutil.disk_usage(root).free<20_000_000_000: raise ValueError("retire obsolete captures first")
        before=set(root.glob("run-*"))
        launch(str(first),"gs_series.py","toca3","--joint-vu","--gs-first",str(first),*usb)
        capture,=set(root.glob("run-*"))-before
        launch(f"audit-{first}","gs_audit.py",capture)
        launch(f"runs-{first}","gs_runs.py",capture)
        compact(capture)
        screens.append(screen(adb,capture,[12],False,archive=args.archive))
    audit(corrected,*screens,12)
    state=dict(control=corrected.name,steering=replay.name,road=screens[0].name,finish=screens[1].name,
               archive=args.archive)
    (out/"checked.json").write_text(json.dumps(state,indent=2)+"\n")
    print(state,flush=True)
    if args.live:
        before=set(root.glob("ordered-live-*"))
        launch("live","ordered_live.py",screens[1],"--game","toca3","--mode","12","--reference",replay,*usb)
        live,=set(root.glob("ordered-live-*"))-before
        print(live,launch("live-audit","ordered_audit.py",live)[-1750:],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original",type=Path)
    parser.add_argument("steering",type=Path)
    parser.add_argument("--archive",required=True)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--live",action="store_true")
    series(parser.parse_args())
