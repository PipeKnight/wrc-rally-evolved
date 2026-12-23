"""Reconstruct the failed Racer 3 cold boot and compare a post-join reader on its exact tape."""
import argparse
import json
from pathlib import Path
import re

from android_rgb import POLICY,compare_pngs
from ordered_live import check_operating_range
from ordered_series import settings
from pilot_manifest import file_hash,observed
from rig_report import records,save_audit
from tokyo_audit import cold,compare_images,package,pair,selection
from tokyo_device import graphics_work,moving_input,moving_profile,validate_log
from tokyo_series import wire
from wrc_reader import presentation


SOURCE="run-20261221-161000"
CONTROL="fabf2060fda4f185c19b220bda034c57fe27c6fbfdfc8eb9b775545a41a2ba69"
JOINED="a402e1bfbcbea9940ee87d3494d79289fe0674ecf98c6899cef7e88adb2616f3"
LOGS=("run.json","runtime-waits.txt","timing.log","rig-fields.txt","rig-polls.txt","rig-images.txt","result.txt")


def independent(stats):
    keys=("[pace]","[ipu]","[dma]","[spin]","[ee] stopped after ")
    lines=stats.splitlines()
    result={}
    for key in keys:
        result[key],=[s for s in lines if s.startswith(key)]
    return result


def schedule(rows,route):
    first=route["start"]-300
    expected=set(range(100,first,100))|set(range(first,route["limit"]+1))|set(route["shots"])
    fields=[f for f,r in rows.items() if r[10]]
    if fields!=sorted(expected) or any(not 0<rows[f][2]<=rows[f][10]<=rows[f][3] for f in fields):
        raise ValueError("different Racer 3 surface attempt schedule")
    return fields


def reject(core,stage,stamp,ref):
    path=core.output/SOURCE
    hashes={k:file_hash(path/k) for k in LOGS}
    if hashes["run.json"]!="459d06c1f391d53827c166631d9f77a6120cb835df45cfad5eabc056f107e116":
        raise ValueError("changed pre-join controls")
    m,rows,pad,metrics=records(path,require_mobile=False)
    build=package(core,stage,stamp)
    route=ref["route"]
    stats=(path/"runtime-waits.txt").read_text()
    timing=(path/"timing.log").read_text()
    if (m["apk"]!=CONTROL or any(m[k]!=v for k,v in build.items()) or m["route"]!=route or
            m["observed"]!=observed(timing,stats) or m["observed"]["present"]!=presentation("mailbox") or
            rows[route["limit"]][4]!=ref["cycles"] or any(row[5] for row in rows.values())):
        raise ValueError("different pre-join Racer 3 producer")
    check_operating_range(m)
    controls=settings([m])
    pid,=re.findall(r"^INSTRUMENTATION_RESULT: pid=(\d+)$",(path/"result.txt").read_text(),re.M)
    validate_log(timing.splitlines(),pid,route["limit"],route["start"]-300)
    blocks=re.findall(r"\[tokyo-interp\] f=(\d+) ee=(\d+) vu0=(\d+) vu1=(\d+)$",stats,re.M)
    if [tuple(map(int,b)) for b in blocks]!=[(f,0,0,0) for f in range(100,route["limit"]+1,100)]:
        raise ValueError("different pre-join interpreter work")
    profile=moving_profile(route,rows,timing.splitlines(),dict.fromkeys(range(100,route["limit"]+1,100),[0,0,0]))
    polls=len(wire(path,route["limit"]))
    fields=schedule(rows,route)
    images=list(map(int,(path/"rig-images.txt").read_text().splitlines()))
    displays,=map(int,re.findall(r"^\[gpu\] \d+ submits, dispatches: .* display (\d+) ",stats,re.M))
    expected=len(fields)+len(ref["shots"])
    required=independent(stats)
    actual=graphics_work(stats,displays)
    peers=[]
    for name in ref["desktop"]:
        pc=(core.output/name/"run.log").read_text()
        peers.append(graphics_work(pc,len(ref["shots"])))
        if independent(pc)!=required or peers[-1]["vif"]!=actual["vif"]:
            raise ValueError("independent engine counters differ")
    pc=peers[0]
    late={str(f):rows[f][10]-rows[route["limit"]][1] for f in fields if rows[f][10]>rows[route["limit"]][1]}
    if (pc!=peers[1] or pc["rows"]==actual["rows"] or pc["dispatches"]==actual["dispatches"] or
            polls!=25669 or len(fields)!=8982 or displays!=expected-2 or len(images)!=len(fields)-1 or
            any(b<=a for a,b in zip(images,images[1:])) or list(late)!=["25699","25700"] or
            metrics.get("acquisition_error")!="8982 presents, 8981 acquisitions; cannot match FIFO" or
            not stats.index(" submits, dispatches: ")<stats.index("[ee] stopped after ")<stats.rindex("[wgpu-time]")):
        raise ValueError("the original independent failures did not reproduce")
    visual=compare_images(core,path,ref)["visual"]
    data=dict(accepted=False,source=SOURCE,apk=CONTROL,hashes=hashes,desktop=ref["desktop"],controls=controls,
              fields=len(rows),cycles=profile["endpoint_cycles"],polls=polls,moving=moving_input(route,pad),
              interpreter_blocks=len(blocks),independent=required,visual_policy=POLICY,
              visual=file_hash(path/f"{POLICY}-{ref['desktop'][0]}.json"),pictures=len(visual["pictures"]),
              worst_outside=visual["worst_outside"],fifo=metrics["acquisition_error"],attempts=len(fields),
              acquisitions=len(images),after_final_field_ns=late,display_expected=expected,display_actual=displays,
              desktop_work=pc,pre_join_work=actual)
    save_audit(path/"rejected-v1.json",data)
    print(SOURCE,"rejected",data["fifo"],"display",displays,expected,"late",late,
          "RGB",data["pictures"],data["worst_outside"],file_hash(path/"rejected-v1.json"))
    return path,rows,required


def check(stage,trial):
    core,plan,stamp=selection("txr3",stage)
    ref=pair(core,stamp,[core.output/("pc-20261221-"+n) for n in ("083721","084057")])
    path,original,counts=reject(core,stage,stamp,ref)
    if trial is None: return
    target=trial.resolve(strict=True)
    if target.parent!=core.output or target==path: raise ValueError("use a new Racer 3 cold diagnostic")
    outcome=cold(core,target,ref,package(core,stage,stamp,joined=JOINED))
    meta,rows,_,_=records(target,require_mobile=False)
    check_operating_range(meta)
    if (any(r[4]!=original[f][4] for f,r in rows.items()) or wire(target,plan["limit"])!=wire(path,plan["limit"]) or
            independent((target/"runtime-waits.txt").read_text())!=counts or
            outcome["reader"]["presents"]!=len(schedule(rows,plan)) or outcome["reader"]["missing"]):
        raise ValueError("different cold tape, independent counters or incomplete joined reader")
    visual=compare_pngs(path,target,[f"test-{f}.png" for f in plan["shots"]],(640,448))
    proof=dict(control=file_hash(path/"rejected-v1.json"),joined=file_hash(target/"tokyo-audit.json"),
               fields=len(rows),polls=len(wire(target,plan["limit"])),reader=outcome["reader"],
               pictures=len(visual["pictures"]),worst_outside=visual["worst_outside"])
    save_audit(target/"joined-replay-v1.json",proof)
    print(proof)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--trial",type=Path)
    args=parser.parse_args()
    check(args.stage,args.trial)
