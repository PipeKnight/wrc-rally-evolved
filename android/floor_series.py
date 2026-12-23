"""Run serialized CPU controls on one USB phone and restore the installed pilot."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from floor_report import compare, inspect
from run_pilot import HERE, REPOS


def matrix(first,modes):
    """Reverse both EE and mode order in the middle pair."""
    other="O1" if first=="O3" else "O3"
    pair=[(level,mode) for level in (first,other) for mode in modes]
    return pair+pair[::-1]+pair


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=("toca2","wrc"))
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--inputs",type=Path)
    parser.add_argument("--level",choices=("O1","O3"),default="O3")
    parser.add_argument("--floor-core",type=int,choices=(-1,3,4,5,6,7),help="Sample producer clocks; -1 leaves scheduling to Android")
    order=parser.add_mutually_exclusive_group()
    order.add_argument("--pair",action="store_true",help="Repeat the selected modes in reverse order with the other EE level")
    order.add_argument("--matrix",action="store_true",help="Run three EE pairs AB, BA, AB, reversing mode order for BA")
    parser.add_argument("--plan",type=Path,help="Use an already validated recording on the device")
    parser.add_argument("--modes",nargs="+",choices=("normal","sink","parsed"),default=["normal","sink","parsed"])
    args=parser.parse_args()
    if bool(args.inputs)!=(args.game=="toca2"): parser.error("only TOCA 2 requires the fixed recording")
    root=HERE.parents[1]/REPOS[args.game]/"local/android"
    out=root/time.strftime("floor-%Y%m%d-%H%M%S")
    out.mkdir()
    usb=["--adb",args.adb,"--port",args.port]
    py=[sys.executable,"-B"]
    route=(["--dtm","--rig-state","load","--inputs",str(args.inputs),"--fast-until","7700"]
           if args.game=="toca2" else ["--geometry","--end-at","14600","--fast-until","12900"])
    base=py+[str(HERE/"run_pilot.py"),args.game,*usb,"--stage",str(args.stage),
             "--worker","--rig","--native32",*route]
    variant="floor-"
    if args.floor_core is not None:
        base+=["--floor-core",str(args.floor_core)]
        variant="placement-"
    runs=[]
    trials=[(args.level,m) for m in args.modes]
    if args.matrix:
        trials=matrix(args.level,args.modes)
    elif args.pair:
        other="O1" if args.level=="O3" else "O3"
        trials.extend((other,m) for m in reversed(args.modes))
    if args.plan:
        if args.plan.resolve().parent!=root.resolve(): parser.error("plan must belong to this game's local runs")
        previous=inspect(args.plan)
        if previous[0]["floor"]!="record": parser.error("not a recording")
        runs.append(args.plan)
    else: trials.insert(0,(args.level,"record"))
    print(out.name,flush=True)
    try:
        for i,(level,mode) in enumerate(trials):
            cmd=base+["--floor",mode,"--ee-level",level]
            if not i or trials[i-1][0]!=level: cmd.append("--install")
            if mode!="record": cmd+=["--plan",str(runs[0])]
            log=out/f"{i+1}-{level}-{mode}.log"
            with log.open("w") as stream:
                status=subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT)
            text=log.read_text(errors="replace")
            if status.returncode:
                print(text[-1800:])
                status.check_returncode()
            match=re.search(r"^(\w+) ([0-9a-f]{64}) (run-\d{8}-\d{6})$",text,re.M)
            if not match or match[1]!=args.game: raise RuntimeError("no run ID")
            path=root/match[3]
            runs.append(path)
            (out/"runs.json").write_text(json.dumps([p.name for p in runs],indent=2)+"\n")
            meta,stats,threads,*_=inspect(path)
            if (meta["floor"]!=mode or meta["variant"]!=variant+level or meta["apk"]!=match[2]
                or meta.get("floor_core")!=args.floor_core):
                raise ValueError("unverified run")
            print(path.name,level,mode,stats["fields"],"fields",threads["main"],flush=True)
        compare(runs)
    finally:
        subprocess.run(py+[str(HERE/"verify_install.py"),args.game,*usb,"--install"],check=True)


if __name__=="__main__":
    main()
