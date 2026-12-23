"""Compare scalar and NEON VU registration at fixed mode 12, after standalone replay."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time
import zipfile

from armsx2_run import connection
from gs_series import ordered_receipt
from ordered_live import METRICS, ROUTES, steering_reference, verify_gate, verify_reference
from ordered_series import ORDER, differences, screen, settings
from pilot_manifest import file_hash
from rig_report import SPEED_POLICY, paired_noise, records, save_audit, speed_gate, validate_runs
from run_pilot import HERE, REPOS
from timing_report import report
from verify_install import check
import vu_branch
import vu_series


SEQUENCE=(0,1)+(0,)*6+ORDER


def compare(samples,game):
    if len(samples)!=12: raise ValueError("use six A/A and six A/B processes")
    keys=(*METRICS,"main_cpu_ms","render_cpu_ms","process_cpu_ms","gpu_sample_ms_per_pass")
    output={}
    for k in keys:
        values=[r[k] for r in samples]
        if min(values)<=0: raise ValueError("missing timing: "+k)
        relative=k not in METRICS[1:]
        noise=paired_noise(values[:6],relative)
        savings=differences(values[6:])
        a,b=[median(v for v,i in zip(values[6:],ORDER) if i==arm) for arm in (0,1)]
        output[k]=dict(control=a,neon=b,noise=noise,savings=savings,median=median(savings))
    tails=[k for k in METRICS[1:] if output[k]["neon"]-output[k]["control"]>output[k]["noise"]]
    def improved(k):
        x=output[k]
        return x["noise"]<5 and min(x["savings"])>0 and x["median"]>x["noise"]
    wall=output["wall_ms"]
    speed=speed_gate(ROUTES[game][-1],wall["control"],wall["neon"],wall["savings"],wall["noise"],tails)
    return dict(metrics=output,regressions=tails,main_cpu_improved=improved("main_cpu_ms"),
                wall_improved=improved("wall_ms"),speed=speed,timing_pass=speed["timing_pass"])


def validate(folder,complete=True):
    """Rebuild the decision from the APK, driver receipts and per-field logs."""
    data=json.loads((folder/"series.json").read_text())
    game,digest=data["game"],data["apk"]
    root=folder.parent
    _,start,end,_=ROUTES[game]
    a,b,_=vu_branch.names(game)
    hashes=data["standalone"]["build"]
    apk=root/"private-controls"/digest[:12]/(game+"-ordered.apk")
    if file_hash(apk)!=digest: raise ValueError("unexpected dual APK")
    with zipfile.ZipFile(apk) as z:
        lib=z.read("lib/arm64-v8a/libpilot.so")
    native=hashlib.sha256(lib).hexdigest()
    if any(lib.count(vu_branch.receipt(game,hashes,i).encode())!=1 for i in (0,1)):
        raise ValueError("missing compiled branch receipts")
    ref=root/data["reference"]
    capture=verify_gate(root,root/data["screen"],digest,12,game)
    base=steering_reference(ref,game,capture)
    if (capture["inputs"]["staged_archives_sha256"][a]!=hashes[a] or
            data["standalone"]["corpus"]!=file_hash(root/data["corpus"]/"vu-cases.bin")):
        raise ValueError("unmatched original VU or cases")
    paths=[]
    runs=[]
    samples=[]
    control=None
    if len(set(data["runs"]))!=len(data["runs"]) or (complete and len(data["runs"])!=len(SEQUENCE)):
        raise ValueError("incomplete or duplicated runs")
    for i,name in enumerate(data["runs"]):
        arm=SEQUENCE[i]
        path=root/name
        run=records(path)
        m,fields,polls,metrics=run
        log=(path/"runtime-waits.txt").read_text(errors="replace")
        verify_reference(path,run,ref,base,i<2)
        cmd=m["command"].copy()
        if (m["apk"]!=digest or m["inputs"]["libpilot_sha256"]!=native or
                m["vu_pair"]!=dict(arm=arm,build=hashes,selected=(a,b)[arm]) or
                [s for s in log.splitlines() if s.startswith("[vu-pair]")]!=[vu_branch.receipt(game,hashes,arm)]
                or cmd.count("vuArm")!=1 or cmd[cmd.index("vuArm")+1]!=str(arm)
                or cmd[cmd.index("ordered")+1]!="12" or m["ordered"]!=ordered_receipt(log,12)):
            raise ValueError("unverified VU or renderer selection: "+name)
        cmd[cmd.index("vuArm")+1]="0"
        lines=(path/"timing.log").read_text().splitlines()
        profile=report(lines,start,end)
        counters=(m["ordered"],metrics["mobile_batches"],
                  [report(lines,f,f+100)["vu1_interpreted"] for f in range(start,end,100)])
        if control is None: control=counters
        if counters!=control: raise ValueError("different primitive or fallback coverage")
        if i<2: continue
        if not profile["sampled_passes"] or not profile["gpu_timestamp_supported"]:
            raise ValueError("missing GPU samples")
        paths.append(path)
        runs.append((dict(m,command=cmd),fields,polls,metrics))
        samples.append({**profile,**metrics})
    if not runs: return
    validate_runs(paths,runs)
    controls=settings([m for m,*_ in runs])
    if len(samples)>=6 and paired_noise([v["wall_ms"] for v in samples[:6]],True)>=5:
        raise ValueError("unstable live A/A")
    if complete:
        comparison=compare(samples,game)
        result=dict(controls=controls,comparison=comparison,samples=samples,coverage=control)
        if "policy" not in data:
            old={k:v for k,v in comparison.items() if k not in ("speed","timing_pass")}
            old["passes_5pct"]=comparison["speed"]["repeatable"] and old["metrics"]["wall_ms"]["median"]>=5
            save_audit(folder/"audit.json",dict(result,comparison=old))
            save_audit(folder/(SPEED_POLICY+".json"),dict(series_sha256=file_hash(folder/"series.json"),
                       audit_sha256=file_hash(folder/"audit.json"),previous_pass=old["passes_5pct"],comparison=comparison))
        elif data["policy"]==SPEED_POLICY: save_audit(folder/"audit.json",result)
        else: raise ValueError("unrecognized VU policy")
        print(folder.name,result["comparison"],flush=True)
        return result


def series(args):
    game=args.game
    root=HERE.parents[1]/REPOS[game]/"local/android"
    prior=args.live.resolve()
    previous=json.loads((prior/"series.json").read_text())
    audited=json.loads((prior/"audit.json").read_text())
    if (prior.parent!=root or previous.get("game","toca2")!=game or previous["candidate"]!=12
            or not audited["metrics"]["timing_pass"] or audited["metrics"]!=previous["comparison"]):
        raise ValueError("use a passed mode 12 steering series")
    ref=root/previous["reference"]
    oracle=root/json.loads((root/previous["screen"]/"series.json").read_text())["reference"]
    hashes=vu_branch.archives(args.stage,game)
    lib=vu_branch.names(game)[0]
    if (args.corpus.resolve().parent!=root or
            json.loads((oracle/"run.json").read_text())["inputs"]["staged_archives_sha256"][lib]!=hashes[lib]):
        raise ValueError("wrong VU control")
    digest=args.archive
    if not re.fullmatch("[0-9a-f]{64}",digest): raise ValueError("full digest required")
    apk=root/"private-controls"/digest[:12]/(game+"-ordered.apk")
    if file_hash(apk)!=digest: raise ValueError("wrong dual archive")
    adb=connection(args)
    pair=vu_series.replay(args,adb,args.corpus)
    if pair["build"]!=hashes or not pair["result"]["cpu_ns"]["improved"]:
        raise ValueError("no repeatable standalone VU gain")
    gate=screen(adb,oracle,[12],False,archive=digest,verify_only=True)
    record=verify_gate(root,gate,digest,12,game)
    steering_reference(ref,game,record)
    folder=root/time.strftime("vu-live-%Y%m%d-%H%M%S")
    folder.mkdir()
    data=dict(game=game,apk=digest,renderer=12,policy=SPEED_POLICY,reference=ref.name,screen=gate.name,prior=prior.name,
              corpus=args.corpus.name,standalone=pair,order=SEQUENCE,runs=[])
    print(folder,flush=True)
    cmd=[sys.executable,"-B",HERE/"run_pilot.py",game,"--stage",args.stage,"--adb",args.adb,
         "--port",args.port,"--native32","--worker","--rig","--rig-state","load","--inputs",ref/"rig-input.txt",
         "--ordered","12","--ordered-archive",digest,"--fast-until","7700" if game=="toca2" else "4500"]
    cmd+=["--dtm"] if game=="toca2" else ["--osc","--joint-vu"]
    try:
        if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
        for i,arm in enumerate(SEQUENCE):
            logfile=folder/f"trial-{i:02}.log"
            with logfile.open("w") as log:
                proc=subprocess.run([*cmd,"--vu-arm",str(arm),"--waits" if i<2 else "--clean"],
                                    stdout=log,stderr=subprocess.STDOUT)
            text=logfile.read_text(errors="replace")
            if proc.returncode: print(text[-1300:],flush=True)
            proc.check_returncode()
            name,=re.findall(r"^"+game+" "+digest+r" (run-\d{8}-\d{6})$",text,re.M)
            data["runs"].append(name)
            (folder/"series.json").write_text(json.dumps(data,indent=2)+"\n")
            print(name,arm,records(root/name)[3]["wall_ms"],flush=True)
            if i in (0,1,7): validate(folder,False)
        validate(folder)
    finally:
        check(adb,game,True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=ROUTES)
    parser.add_argument("live",type=Path)
    parser.add_argument("corpus",type=Path)
    parser.add_argument("--archive",required=True)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    series(parser.parse_args())
