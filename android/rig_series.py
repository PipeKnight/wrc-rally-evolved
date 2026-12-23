"""Repeat a verified private Hockenheim recording as three sequential A/A pairs."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from rig_report import compare, records, same_route, validate_runs
from run_pilot import HERE, REPOS


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference",type=Path,help="Directory of the visually verified fixed-input diagnostic")
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5041")
    parser.add_argument("--stage",type=Path,required=True)
    args=parser.parse_args()
    reference=records(args.reference)
    if "recording_sha256" in reference[0] or not (args.reference/"test-9450.png").is_file():
        parser.error("use the fixed-input diagnostic with corner checkpoints")
    root=HERE.parents[1]/REPOS["toca2"]/"local/android"
    output=root/time.strftime("aa-%Y%m%d-%H%M%S")
    output.mkdir()
    usb=["--adb",args.adb,"--port",args.port]
    python=[sys.executable,"-B"]
    command=python+[str(HERE/"run_pilot.py"),"toca2",*usb,"--stage",str(args.stage),
                    "--worker","--rig","--dtm","--native32","--clean","--rig-state","load",
                    "--fast-until","7700","--inputs",str(args.reference/"rig-input.txt")]
    paths=[]
    runs=[]
    print(output.name,flush=True)
    for index in range(6):
        logfile=output/f"trial-{index+1}.log"
        with logfile.open("w") as stream:
            subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT,check=True)
        match=re.search(r"^toca2 ([0-9a-f]{64}) (run-\d{8}-\d{6})$",logfile.read_text(errors="replace"),re.M)
        if not match or match[1]!=reference[0]["apk"]: raise RuntimeError("missing trial ID or wrong APK")
        name=match[2]
        paths.append(root/name)
        (output/"trials.json").write_text(json.dumps([p.name for p in paths],indent=2)+"\n")
        runs.append(records(paths[-1]))
        meta,_,_,metrics=runs[-1]
        print(index+1,name,meta["before"]["thermal"],meta["before"]["wakefulness"],metrics,flush=True)
        same_route(name,reference,runs[-1])
        validate_runs(paths,runs)
    compare(paths,runs)


if __name__=="__main__":
    main()
