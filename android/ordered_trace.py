"""Reconcile both steering timelines with the queue, device ticks and archived build."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from ordered_live import steering_reference,verify_gate,verify_reference
from ordered_series import settings
from pilot_manifest import build_inputs,file_hash
from rig_report import records
from timeline_report import analyze,load,POST,PASS,BATCH,Submit


def pass_costs(path,meta,data):
    """Partition one GPU time span into disjoint intervals, including idle gaps."""
    first,end=data["first"],data["last"]
    queries=[Submit(*r) for r in load(path,meta,"pass",PASS) if first<=r[11]<end]
    batches=list(load(path,meta,"batch",BATCH))
    tick=float(data["settings"]["tick"])
    ticks=Counter()
    counts=Counter()
    previous=queries[0].t0
    after_present=True
    by_field=[]
    idx=0
    for row in data["fields"]:
        elapsed=0
        by_field.append([])
        for i in range(row["passes"]):
            part=queries[idx]
            idx+=1
            present=bool(part.t3)
            gap=part.t0-previous
            duration=part.t1-part.t0
            if gap<0 or part.field!=row["field"] or present!=(i+1==row["passes"]):
                raise ValueError("invalid device interval")
            ops=batches[part.offset:part.offset+part.commands]
            loads=sum(b[6] for b in ops if b[1]==3)
            if not present and loads!=2046: raise ValueError("wrong palette boundary")
            label="final" if present else "early"
            ticks["field_gap" if after_present else "pass_gap"]+=gap
            ticks[label]+=duration
            if present:
                ticks["blit"]+=part.t3-part.t2
                ticks["blit_gap"]+=part.t2-part.t1
            counts[label]+=1
            counts[label+"_loads"]+=loads
            counts[label+"_raster"]+=sum(b[1]==5 for b in ops)
            elapsed+=duration
            by_field[-1].append((part.packet,loads))
            after_present=present
            previous=part.t3 or part.t1
        if abs(row["compute_ms"]-elapsed*tick/1e6)>1e-8: raise ValueError("wrong per-field compute time")
    if (idx!=len(queries) or counts["final"]!=end-first or sum(ticks.values())!=queries[-1].t3-queries[0].t0
            or counts["early_loads"]+counts["final_loads"]!=data["total"]["palettes"]):
        raise ValueError("unaccounted GPU interval or palette")
    scale=tick/1e6/(end-first)
    ms={k:round(v*scale,6) for k,v in ticks.items()}
    return dict(counts=counts,ms=ms,span_ms=round(sum(ticks.values())*scale,6)),by_field


def audit(folder):
    root=folder.parent
    series=json.loads((folder/"series.json").read_text())
    game=series.get("game","toca2")
    digest,mode=series["apk"],series["candidate"]
    apk=root/"private-controls"/digest[:12]/(game+"-ordered-trace.apk")
    if file_hash(apk)!=digest or mode!=12 or [r["mode"] for r in series["runs"]]!=[0,12]:
        raise ValueError("expected one control and one mode 12 trace in a verified build")
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    capture=verify_gate(root,root/series["screen"],digest,mode,game)
    reference=root/series.get("reference","run-20261221-021837")
    control=steering_reference(reference,game,capture)
    checked=[]
    reports=[]
    identity=None
    for trial in series["runs"]:
        path=root/trial["name"]
        run=records(path)
        m=run[0]
        verify_reference(path,run,reference,control)
        cmd=m["command"].copy()
        if (m["apk"]!=digest or m["inputs"]["libpilot_sha256"]!=native or not trial["diagnostic"]
                or cmd.count("ordered")!=1 or cmd[cmd.index("ordered")+1]!=str(trial["mode"])
                or trial["metrics"]!=run[3]):
            raise ValueError("unexpected build or variant")
        cmd[cmd.index("ordered")+1]="0"
        data=analyze(path)
        gpu,submissions=pass_costs(path,m,data)
        shape=hashlib.sha256()
        pack=struct.Struct("<5I")
        n=0
        for post in load(path,m,"post",POST):
            if data["first"]<=post[6]<data["last"]:
                shape.update(pack.pack(*post[6:11]))
                n+=1
        if n!=data["total"]["packets"]: raise ValueError("wrong packet count")
        same=("field","passes","packets","path1","path2","path3","images","image_bytes","palettes")
        key=(cmd,shape.hexdigest(),submissions,[[r[k] for k in same] for r in data["fields"]])
        if identity is not None and key!=identity: raise ValueError("different source work or submission boundaries")
        identity=key
        checked.append(m)
        reports.append(dict(name=path.name,mode=trial["mode"],gpu=gpu,**{k:data[k] for k in
                     ("first","last","avg","total","timing","cores","packet_age_p95_ms")}))
    result=dict(game=game,apk=digest,native=native,controls=settings(checked),reference=reference.name,
                queue_shape_sha256=identity[1],runs=reports)
    (folder/"trace-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print(game,reference.name,identity[1],flush=True)
    for row in reports:
        print(row["name"],row["gpu"],row["avg"],row["timing"],row["total"],row["cores"],row["packet_age_p95_ms"])
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    audit(parser.parse_args().folder)
