"""Verify TOCA 3 VUC1 lighting cases against the staged Android interpreter."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from armsx2_run import connection
from pilot_manifest import device, file_hash
from vu_report import audit


def run(args):
    p=args.capture
    meta=json.loads((p/"run.json").read_text())
    if meta["game"]!="toca3": raise ValueError("use TOCA 3")
    report=audit(p)
    if report["totals"]["images"]!=1: raise ValueError("unexpected VU1 fallback set")
    fixed="arm64-v8a-toca3-vu-joint.a"
    lib=fixed if meta.get("joint_vu") else "arm64-v8a-toca3-vu.a"
    if lib==fixed and not args.joint: raise ValueError("use --joint to check the corrected archive")
    if file_hash(args.stage/lib)!=meta["inputs"]["staged_archives_sha256"][lib]:
        raise ValueError("different mobile archive")
    images=[p/"vu-missing"/"3AEB87CCF81C9054_2888.bin"]
    for pc in ("1D10","2410","2428","2A90"):
        img,=(p.parent/"recorded-vu1").glob("*_"+pc+".bin")
        images.append(img)
    if any(f.stat().st_size!=16384 for f in images): raise ValueError("short VU1 program")
    adb=connection(args)
    dest=adb("shell","mktemp","-d","/data/local/tmp/efutest.XXXXXXXX")
    if not re.fullmatch(r"/data/local/tmp/efutest\.[A-Za-z0-9]{8}",dest): raise ValueError(dest)
    try:
        with tempfile.TemporaryDirectory(dir=p) as temp:
            exe=Path(temp)/("vu-efu-joint" if args.joint else "vu-efu")
            shutil.copyfile(args.stage/exe.name,exe)
            files=[exe,*images,p/"vu-cases.bin"]
            hashes={f.name:file_hash(f) for f in files}
            hashes["arm64-v8a-toca3-vu.a"]=file_hash(args.stage/"arm64-v8a-toca3-vu.a")
            if args.joint: hashes[fixed]=file_hash(args.stage/fixed)
            for f in files:
                adb("push",f,dest+"/"+f.name)
                if adb("shell","sha256sum",dest+"/"+f.name).split()[0]!=hashes[f.name]:
                    raise ValueError("transfer mismatch")
        adb("shell","chmod","700",dest+"/"+exe.name)
        cmd="cat "+" ".join(dest+"/"+f.name for f in files[1:])+" | "+dest+"/"+exe.name
        status=0
        try:
            result=adb("shell",cmd)
        except subprocess.CalledProcessError as e:
            status=e.returncode
            result=e.output
        output=p/time.strftime("vu-efu-%Y%m%d-%H%M%S.json")
        output.write_text(json.dumps(dict(device=device(adb),hashes=hashes,report=result,status=status),indent=2)+"\n")
        print(output.name,result,sep="\n")
        lines=[s for s in result.splitlines() if s.startswith("entry=")]
        if (len(lines)!=4 or status or (args.joint and "fixed_archive=exact" not in result.splitlines()) or
                "fallback=2888 nested_branch=1 registered=0 efu=0" not in result.splitlines()):
            raise ValueError("incomplete or divergent joint P/Q comparison")
    finally:
        adb("shell","rm","-rf",dest)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--joint",action="store_true",help="Also compare the actual corrected Android VU archive")
    run(parser.parse_args())
