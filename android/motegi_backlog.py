"""Reconstruct in-flight GPU pictures independently of the EE queue limit."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path
from statistics import median

import motegi_audit as audit
from pilot_manifest import build_inputs,file_hash
from rig_report import records,save_audit


def backlog(spans,tick,offset):
    """Bound completion at host submit return and the time to the last blit."""
    last=spans[-1]
    low,high=offset
    if (low>high or not tick>0 or not last.finished>=last.fence>=last.submitted or
            any(a.t3>b.t0 or a.submitted>b.submitted for a,b in zip(spans,spans[1:]))):
        raise ValueError("invalid calibrated Motegi sequence")
    delay=last.finished-last.fence
    def limits(delta):
        # A completion at exactly submit return is no longer pending.
        completed=[r.t3*tick+delta for r in spans]
        pending=[i-bisect_right(completed,r.submitted,0,i) for i,r in enumerate(spans,1)]
        return [median(pending),max(pending),pending[-1],len(spans)-bisect_right(completed,last.fence),
                min(delay,max(0,completed[-1]-last.fence))]
    # One timestamp tick of uncertainty at each blit endpoint.
    pairs=list(zip(limits(low-tick),limits(high+tick),strict=True))
    lo,hi=pairs.pop()
    return dict(zip(("median_pending","max_pending","final_pending","pending_at_fence"),pairs,strict=True),
                fence_ms=delay/1e6,until_last_blit_ms=[lo/1e6,hi/1e6],
                after_last_blit_ms=[(delay-hi)/1e6,(delay-lo)/1e6])


def review(folder,prefix=None):
    state=audit.load(folder/"series.json")
    root=folder.parent
    digest=state["apk"]
    apk=root/"private-controls"/digest[:12]/"rre-motegi.apk"
    sequence=list(audit.sequence())
    runs=state["runs"]
    if (state["background"] or state["reference"]!=audit.REFERENCE or file_hash(apk)!=digest or
            len(set(runs))!=len(runs) or len(runs)>len(sequence)):
        raise ValueError("unexpected Motegi controls")
    if prefix is not None:
        if not 1<=prefix<=len(runs): raise ValueError("missing trial in requested prefix")
        runs=runs[:prefix]
        sequence=sequence[:prefix]
    elif not state["complete"] or len(runs)!=len(sequence):
        raise ValueError("use an explicit diagnostic prefix for an unfinished matrix")
    ref=audit.load(root/audit.REFERENCE/"run.json")
    native=build_inputs(apk,"rre",None)["libpilot_sha256"]
    base=audit.protocol(apk,False)
    report=[]
    for name,(phase,mode,cap) in zip(runs,sequence,strict=True):
        path=root/name
        result=audit.trial(path,phase,mode,cap,digest,native,ref,base)
        if result!=audit.load(path/"motegi-audit.json"):
            raise ValueError(f"{name}: independent reconstruction failed")
        metrics=result["metrics"]
        row=dict(name=name,phase=phase,mode=mode,cap=cap,wall_ms=metrics["wall_ms"],
                 fence_ms=metrics["boundary_gpu_wait_ms"],submit_ms=metrics["submit_ms"],
                 work=result["work_sha256"],manifest=file_hash(path/"run.json"))
        if phase=="profile":
            gpu=result["gpu"]
            row.update(compute_ms=gpu["compute_ms"],aligned=gpu["continuous_offset"])
            if gpu["continuous_offset"]:
                _,fields,_,_=records(path)
                frames,_,_=audit.journal((path/"motegi.txt").read_text(),mode,cap,True,fields)
                line,=[v for v in (path/"runtime-waits.txt").read_text(errors="replace").splitlines()
                       if v.startswith("[motegi] ")]
                tick=float(dict(s.split("=") for s in line.split()[1:])["tick"])
                row["gpu"]=backlog([frames[f] for f in audit.PICTURES],tick,gpu["offset_ns"])
                if row["gpu"]["fence_ms"]!=row["fence_ms"]: raise ValueError("different final fence")
            if mode>=2: row["display"]=result["display"]["verified"]
        if mode==3: row["audio"]=result["audio"]
        report.append(row)
    return dict(apk=digest,prefix=prefix,controls=base["controls"],runs=report)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--prefix",type=int)
    args=parser.parse_args()
    report=review(args.folder.resolve(),args.prefix)
    name="gpu-backlog-v1"+(f"-first-{args.prefix}" if args.prefix else "")+".json"
    save_audit(args.folder/name,report)
    for row in report["runs"]:
        print(row["name"],row["phase"],row["mode"],row["cap"],round(row["wall_ms"],5),
              round(row["fence_ms"],5),row.get("gpu"),row.get("display"),row.get("audio",{}).get("xruns"))
