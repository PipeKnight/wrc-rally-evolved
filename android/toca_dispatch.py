"""Time four isolated VU1 bodies on identical captured data, outside the live speed gates."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
from statistics import median
import tempfile

from armsx2_run import connection
from device_slot import phone
from ordered_live import check_operating_range,check_sensor,condition
from ordered_series import settings
from pilot_manifest import device,file_hash
from rig_report import paired_noise,save_audit
from toca_dispatch_arm import CONFIG,SRC,differential
from toca_leaf import LEAVES
import toca_leaf_device as leaf
import toca_matrix_arm


PROOFS={"dtm":"a0ec1a8ecf60797050818fc047a8d5f43c57f1e6e6c0605f0303af327e93da71",
        "osc":"00cb023f28c42ad93c51a1c8622b362424afb055295e13f33cf7ff7bdc3387d0"}
ARMS=("stock","leaf","matrix","retained")
SQUARE=((0,1,2,3),(1,3,0,2),(2,0,3,1),(3,2,1,0))
ORDER=(*range(4),*([0]*6),*(i for row in SQUARE*2 for i in row))


def results(key,text):
    n=CONFIG[key][2]
    head=toca_matrix_arm.expected(key)[0]
    report=f"[toca-leaf] 1 {LEAVES[key][0]} {n*(17+48*9)} {2*n}"
    lines=text.splitlines()
    if lines.count(report)!=3: raise ValueError("unmatched dispatch calls or fallbacks")
    rows=[line for line in lines if line!=report]
    if rows[:3]!=[head]*3: raise ValueError("missing full VUC1 differentials")
    data=[]
    for i,(line,arm) in enumerate(zip(rows[3:],ORDER,strict=True)):
        tag,*values=line.split()
        index,selected,core,calls,cpu,wall,before,after=map(int,values)
        if (tag!="dispatch" or (index,selected,core,calls)!=(i,arm,4,n*48)
                or min(cpu,wall,before,after)<=0 or max(before,after)>2592000):
            raise ValueError("wrong order, placement, timing or dispatch count")
        data.append(dict(arm=ARMS[arm],calls=calls,cpu_ns=cpu/calls,wall_ns=wall/calls,
                         start_khz=before,end_khz=after))
    summary={}
    for metric in ("cpu_ns","wall_ns"):
        aa=[d[metric] for d in data[4:10]]
        groups=[{d["arm"]:d[metric] for d in data[i:i+4]} for i in range(10,len(data),4)]
        by_arm={arm:median(g[arm] for g in groups) for arm in ARMS}
        gains={arm:[100*(g["stock"]/g[arm]-1) for g in groups] for arm in ARMS[1:]}
        gains["retained_vs_matrix"]=[100*(g["matrix"]/g["retained"]-1) for g in groups]
        summary[metric]=dict(noise_pct=paired_noise(aa,True),median=by_arm,paired_gain_pct=gains)
    return dict(cases=n,variants=n*16,fallback=n*2,core=4,rounds=48,group=8,rows=data,summary=summary)


def inputs(stage,key):
    root=stage/"ordered-host"/f"{key}-dispatch-arm-v1"
    proof=root/"audit-v1.json"
    if file_hash(proof)!=PROOFS[key]: raise ValueError("unmatched dispatch builder")
    meta=json.loads(proof.read_bytes())
    base,_,corpus,source=leaf.inputs(stage,key,matrix=True)
    asm=meta["disassembly"]
    if (meta["control"]!=CONFIG[key][3] or meta["corpus"]!=source["corpus"] or
            meta["leaf"]!=leaf.ARM[key] or meta["matrix"]!=leaf.MATRIX_ARM[key] or
            meta["driver"]!=file_hash(SRC/"toca_dispatch.cpp") or
            meta["builder"]!=file_hash(SRC/"toca_dispatch_arm.py") or
            meta["test"]!=hashlib.sha256(differential(key).encode()).hexdigest() or
            asm["matrix"]["object"]!=leaf.MATRIX_OBJECT[key] or
            asm["retained"]["object"]!=meta["files"]["leaf.o"] or
            any(file_hash(root/k)!=h for k,h in meta["files"].items())):
        raise ValueError("different driver, matrix ABI, control or inputs")
    out=base.parent/("dispatch-arm-"+PROOFS[key][:12])
    files={"dispatch":meta["files"]["dispatch"],corpus.name:source["corpus"]}
    return out,root/"dispatch",corpus,dict(build=PROOFS[key],files=files,manifest=source["manifest"],
                     leaf=leaf.audit(stage,key),matrix=leaf.audit(stage,key,matrix=True))


def custody(folder,cases,proof):
    path=folder/"run.json"
    data=json.loads(path.read_bytes())
    identity=settings([data])
    check_operating_range(data)
    check_sensor(folder/"before.condition",362)
    original=json.loads((cases.parent/"run.json").read_bytes())["before"]
    if (data["inputs"]!=proof or data["remote"]!=proof["files"] or identity["wakefulness"]!="Awake" or
            data["condition"]!=file_hash(folder/"before.condition") or data["log"]!=file_hash(folder/"trial.txt") or
            any(identity[k]!=original[k] for k in ("model","android","build"))):
        raise ValueError("different Android replay or device")
    return dict(diagnostic=True,run=file_hash(path),device=identity)


def audit(stage,key):
    folder,_,cases,proof=inputs(stage,key)
    verified=custody(folder,cases,proof)
    report=results(key,(folder/"trial.txt").read_text())
    target=folder/"audit-v1.json"
    save_audit(target,dict(verified,**report))
    print(key,file_hash(target),report["summary"],flush=True)


@phone()
def replay(args,*,prepare=inputs,verify=audit):
    adb=connection(args)
    for key in args.keys:
        folder,exe,corpus,proof=prepare(args.stage,key)
        if (folder/"run.json").exists():
            verify(args.stage,key)
            continue
        folder.mkdir()
        dest=adb("shell","mktemp","-d","/data/local/tmp/vudispatch.XXXXXXXX")
        if not re.fullmatch(r"/data/local/tmp/vudispatch\.[a-zA-Z0-9]{8}",dest):
            raise ValueError("wrong staging folder")
        try:
            remote={}
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                local=Path(tmp)/exe.name
                shutil.copyfile(exe,local)
                for path in (local,corpus):
                    if file_hash(path)!=proof["files"][path.name]: raise ValueError("changed local input")
                    adb("push",path,dest+"/"+path.name)
                    remote[path.name]=adb("shell","sha256sum",dest+"/"+path.name).split()[0]
                if remote!=proof["files"]: raise ValueError("different remote inputs")
            adb("shell","chmod","700",dest+"/dispatch")
            sensor=condition(adb,folder/"before.condition",362)
            before=device(adb)
            check_operating_range(dict(before=before,after=before))
            if before["wakefulness"]!="Awake": raise ValueError("phone asleep")
            text=adb("shell",f"{dest}/dispatch < {dest}/vu-cases.bin 2>&1")
            after=device(adb)
            log=folder/"trial.txt"
            with log.open("x") as f: f.write(text+"\n")
            save_audit(folder/"run.json",dict(inputs=proof,remote=remote,before=before,after=after,
                                              condition=sensor,log=file_hash(log)))
            verify(args.stage,key)
        finally:
            adb("shell","rm","-f",dest+"/dispatch",dest+"/vu-cases.bin")
            adb("shell","rmdir",dest)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys",nargs="+",choices=CONFIG)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--audit",action="store_true")
    p.add_argument("--adb",default="adb")
    p.add_argument("--port",default="5038")
    args=p.parse_args()
    if args.audit:
        for key in args.keys: audit(args.stage,key)
    else: replay(args)
