"""Probe the device without modifying its settings or starting a game."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile
import time

from armsx2_run import connection
from pilot_manifest import device, file_hash
from run_pilot import HERE, REPOS


def probe(adb,stage,name="gs-device"):
    dest=adb("shell","mktemp","-d","/data/local/tmp/gsprobe.XXXXXXXX")
    if not re.fullmatch(r"/data/local/tmp/gsprobe\.[A-Za-z0-9]{8}",dest):
        raise ValueError(dest)
    root=HERE.parents[1]/REPOS["toca2"]/"local/android"
    try:
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path=Path(tmp)/name
            shutil.copyfile(stage/path.name,path)
            digest=file_hash(path)
            target=dest+"/"+path.name
            adb("push",path,target)
            if adb("shell","sha256sum",target).split()[0]!=digest: raise ValueError("wrong binary")
            adb("shell","chmod","700",target)
            record=dict(executable=digest,device=device(adb),report=adb("shell",target))
        out=root/time.strftime(name+"-%Y%m%d-%H%M%S.json")
        out.write_text(json.dumps(record,indent=2)+"\n")
        print(out.name,digest,record["report"],sep="\n")
    finally:
        adb("shell","rm","-rf",dest)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--subpass",action="store_true")
    args=parser.parse_args()
    probe(connection(args),args.stage,"gs-subpass" if args.subpass else "gs-device")
