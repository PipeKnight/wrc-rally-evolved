"""Private TOCA VU1 capture and standalone AArch64 comparison on the USB phone."""
import argparse
import json
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import time

from armsx2_run import connection
from gs_device import probe
from ordered_live import verify_reference
from ordered_series import ORDER, differences, settings
from pilot_manifest import device, file_hash
from rig_report import paired_noise, records
from run_pilot import HERE, REPOS
from verify_install import check
from vu_report import audit


def capture(args,adb):
    root=HERE.parents[1]/REPOS[args.game]/"local/android"
    ref=root/"run-20261221-021837"
    route=(["--dtm","--rig-state","load","--inputs",str(ref/"rig-input.txt"),"--fast-until","7700"]
           if args.game=="toca2" else ["--osc","--rig-state",args.state,"--fast-until","4500"])
    cmd=[sys.executable,"-B",str(HERE/"run_pilot.py"),args.game,"--stage",str(args.stage),
         "--adb",args.adb,"--port",args.port,"--install","--worker","--native32","--rig",
         "--vu-probe","--waits",*route]
    try:
        proc=subprocess.run(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        print(proc.stdout[:220],proc.stdout[-3200:],flush=True)
        proc.check_returncode()
        match=re.search(r"^(\w+) ([0-9a-f]{64}) (run-\d{8}-\d{6})$",proc.stdout,re.M)
        if not match or match[1]!=args.game or match[2]!=file_hash(root/(args.game+"-vu-probe.apk")):
            raise ValueError("unverified VU1 build")
        path=root/match[3]
        run=records(path)
        if args.game=="toca2":
            verify_reference(path,run,ref,records(ref),True)
        else:
            def wire(p):
                return [(int(f),raw) for f,_,raw in (s.split() for s in (p/"rig-polls.txt").read_text().splitlines()) if int(f)>=5100]
            if wire(path)!=wire(root/"run-20261221-034947") or len(wire(path))!=1100:
                raise ValueError("Oschersleben original SIO2 control diverged")
        print("VU1 route checked",path.name,run[3],flush=True)
        return path
    finally:
        check(adb,args.game,True)


def compare(text,report):
    def parse(line):
        return {k:int(v) for k,v in (s.split("=") for s in line.split())}
    head,*trials=map(parse,text.splitlines())
    compiled=report["totals"]["compiled"]
    programs=[r for r in report["programs"] if r["cause"]=="registered"]
    if (head["compiled"]!=compiled or head["unique"]!=len(programs) or head["exact"]!=2048+len(programs)
            or head["kicks"]<=0 or bool(head["efu"])!=any(r["timed_p"] for r in programs)):
        raise ValueError("incomplete VU1 coverage")
    for i,(r,b) in enumerate(zip(trials,(0,1,*([0]*6),*ORDER),strict=True),-2):
        if ((r["trial"],r["arm"],r["core"],r["calls"])!=(i,b,4,81920)
                or min(r["cpu_ns"],r["wall_ns"])<=0):
            raise ValueError("unmatched VU1 replay")
    result=dict(coverage=head)
    for metric in ("cpu_ns","wall_ns"):
        vals=[r[metric]/r["calls"] for r in trials[2:]]
        noise=paired_noise(vals[:6],True)
        savings=differences(vals[6:])
        a,b=[median(v for v,i in zip(vals[6:],ORDER) if i==arm) for arm in (0,1)]
        result[metric]=dict(control=a,neon=b,noise=noise,savings=savings,
                            improved=noise<5 and min(savings)>0 and median(savings)>noise)
    return result


def replay(args,adb,path):
    report=audit(path)
    game=args.game
    meta=json.loads((path/"run.json").read_text())
    if meta["game"]!=game: raise ValueError("wrong VU1 game")
    suffix="-joint" if meta.get("joint_vu") else ""
    name="vu-pair-"+game+suffix
    base="arm64-v8a-"+game+"-vu"+suffix
    hashes={n:file_hash(args.stage/n) for n in (name,base+".a",base+"-arm.a",base+"-neon.a")}
    if hashes!={n:h for h,n in map(str.split,(args.stage/(name+".sha256")).read_text().splitlines())}:
        raise ValueError("standalone executable and VU archives are not from one build")
    if hashes[base+".a"]!=meta["inputs"]["staged_archives_sha256"][base+".a"]:
        raise ValueError("wrong VU1 control archive")
    probe(adb,args.stage,"check-vu-arm")
    dest=adb("shell","mktemp","-d","/data/local/tmp/vucase.XXXXXXXX")
    if not re.fullmatch(r"/data/local/tmp/vucase\.[A-Za-z0-9]{8}",dest): raise ValueError(dest)
    out=path/time.strftime("vu-pair-%Y%m%d-%H%M%S")
    out.mkdir()
    try:
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            exe=Path(tmp)/name
            shutil.copyfile(args.stage/name,exe)
            for p in (exe,path/"vu-cases.bin"):
                adb("push",p,dest+"/"+p.name)
                if adb("shell","sha256sum",dest+"/"+p.name).split()[0]!=file_hash(p):
                    raise ValueError("corpus or binary transfer mismatch")
        adb("shell","chmod","700",dest+"/"+name)
        data=dict(build=hashes,corpus=meta["vu_probe"]["vu-cases.bin"],before=device(adb))
        text=adb("shell",f"{dest}/{name} {game} < {dest}/vu-cases.bin")
        data["after"]=device(adb)
        (out/"trial.txt").write_text(text+"\n")
        data["controls"]=settings([data])
        data["result"]=compare(text,report)
        (out/"summary.json").write_text(json.dumps(data,indent=2)+"\n")
        print(out.name,data["result"],flush=True)
        return data
    finally:
        adb("shell","rm","-rf",dest)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=("toca2","toca3"))
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--state",choices=("save","load"),default="load")
    parser.add_argument("--capture",type=Path,help="Use an already validated VUC1 capture")
    parser.add_argument("--record-only",action="store_true")
    args=parser.parse_args()
    adb=connection(args)
    path=args.capture or capture(args,adb)
    if not args.record_only: replay(args,adb,path)
