"""Screen WRC on one PGS1 oracle, then measure culling, bounds and registration separately."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time

from armsx2_run import connection,control
from android_rgb import compare_pngs
from gs_series import receipt,run
from ordered_live import check_operating_range,condition,condition_policy
from ordered_series import cooled_series,settings
from pilot_manifest import file_hash
from rig_report import intervals,paired_noise,quantile,records,match_images,speed_gate
from run_pilot import HERE
from timing_report import report
from verify_install import check
from wrc_matrix import counters,joined,straight_totals
from wrc_route import EXTENT,FLOOR_SHOTS


ARMS=(4,5,6,3,7)
ORDER=(4,)*6+ARMS+ARMS[::-1]+ARMS
EDGES={"integer":(4,5),"bounds":(4,6),"both":(4,7),
       "integer_with_bounds":(6,7),"bounds_with_integer":(5,7),"leaf":(3,7)}
METRICS=("wall_ms","p95_ms","p99_ms","worst100_ms","poll_to_next_buffer_p95_ms")


def paired(modes,metrics):
    if tuple(modes)!=ORDER: raise ValueError("incomplete or reordered WRC trials")
    noise={k:paired_noise([m[k] for m in metrics[:6]],k=="wall_ms") for k in METRICS}
    by_mode={i:[m for m,j in zip(metrics[6:],modes[6:],strict=True) if i==j] for i in ARMS}
    values={i:{k:median(r[k] for r in arm) for k in arm[0]} for i,arm in by_mode.items()}
    effects={}
    for label,(a,b) in EDGES.items():
        savings=[100*(x["wall_ms"]-y["wall_ms"])/x["wall_ms"] for x,y in zip(by_mode[a],by_mode[b],strict=True)]
        regressions=[k for k in METRICS[1:] if values[b][k]-values[a][k]>noise[k]]
        speed=speed_gate(50,values[a]["wall_ms"],values[b]["wall_ms"],savings,noise["wall_ms"],regressions)
        effects[label]=dict(arms=[a,b],savings=savings,median=median(savings),regressions=regressions,
                            repeatable=speed["repeatable"],speed=speed,timing_pass=speed["timing_pass"])
    return dict(noise=noise,medians=values,effects=effects)


def equivalent(a,b):
    # Helper scheduling can differ. The resulting raster commands and lists cannot.
    return all(a[k]==b[k] for k in a if k not in ("inline","helper","verify"))


def power(folder,state,manifests):
    """Bind the SS1 retry to all nine replays and every fresh live process."""
    order={f"{label}-{i:02}":r["name"] for label in ("headless","live") for i,r in enumerate(state[label])}
    controls=cooled_series(folder,state,"wrc",order)
    if len(manifests)!=len(order) or settings(manifests)!=controls:
        raise ValueError("different WRC device controls")
    return controls


def coverage(arms):
    a,b,c,d=[arms[i] for i in range(4)]
    for row in (b,c,d):
        if any(row[k]!=a[k] for k in ("runs","vertices","adc","shapes")):
            raise ValueError("different source strips")
    for off,on in ((a,b),(c,d)):
        if not (on["rejected"]>off["rejected"] and on["prims"]<off["prims"]):
            raise ValueError("integer culling not exercised")
    for off,on in ((a,c),(b,d)):
        if any(off[k]!=on[k] for k in ("rejected","prims","batches")) or on["entries"]>=off["entries"]:
            raise ValueError("unexpected tile bounds coverage")


def route(path,ref,original,summary,mode,verify):
    m,rows,_,_=records(path)
    log=(path/"runtime-waits.txt").read_text(errors="replace")
    if m["variant"]=="matrix": straight_totals(joined(log))
    observed=dict(m["observed"])
    if mode&4:
        if observed["vu"][-1:]!=["1 VU1 programs, 0 VU0 programs"]: raise ValueError("missing native registration")
    else:
        observed["vu"]=[*observed["vu"],"1 VU1 programs, 0 VU0 programs"]
    if (observed!=original["observed"] or m["route_id"]!=original["route_id"] or
            any(m["inputs"][k]!=original["inputs"][k] for k in ("initial_state_sha256","staged_archives_sha256"))
            or list(rows)!=list(range(13901,14601)) or counters(log,mode,live=True,verify=verify)!=m["matrix"]):
        raise ValueError("wrong workers, archives, controller or game")
    def evidence(p):
        clocks=[(int(f[0]),int(f[4])) for f in map(str.split,(p/"rig-fields.txt").read_text().splitlines())]
        polls=[(int(f),data) for f,_,data in map(str.split,(p/"rig-polls.txt").read_text().splitlines())]
        return clocks,polls
    expected=evidence(ref)
    for label,a,b in zip(("guest clocks","SIO2"),evidence(path),expected,strict=True):
        if a!=b: raise ValueError(f"{path.name}: different {label}")
    if m["variant"]!="matrix":
        # Archived lineage traces and their original producer used pre-join stats.
        prior,=[s for s in (ref/"runtime-waits.txt").read_text().splitlines() if "primitives drawn," in s]
        if [s for s in log.splitlines() if "primitives drawn," in s]!=[prior]:
            raise ValueError(f"{path.name}: different pre-join GS write totals")
    if [f for f,_ in expected[1]]!=list(range(13900,14600)): raise ValueError("incomplete SIO2")
    if verify:
        if receipt(log,"match")!=summary or m.get("matched_stream")!=ref.name:
            raise ValueError("missing live comparison")
        return m,None
    if "[gs-stream]" in log or "[wait-stats]" in log or any(path.glob("*.png")):
        raise ValueError("unexpected diagnostic work")
    acquired=match_images(rows,list(map(int,(path/"rig-images.txt").read_text().splitlines())))
    start,end=original["route"]["moving"]
    delay=[(acquired[int(f)+1]-int(t))/1e6 for f,t,_ in map(str.split,(path/"rig-polls.txt").read_text().splitlines())
           if start<=int(f)<end]
    metrics=intervals({f:r[1] for f,r in rows.items()},start,end)
    lines=(path/"timing.log").read_text().splitlines()
    raw=report(lines,start,end)
    # Four compute submissions per moving field on the PGS1 control. The
    # additional screenshot pass at 14500 belongs only to diagnostics.
    passes=[report(lines,f,f+100)["compute_passes"] for f in range(start,end,100)]
    if (len(delay)!=end-start or min(delay)<0 or not raw["gpu_timestamp_supported"] or
            passes!=[400,400] or not raw["sampled_passes"]):
        raise ValueError("unexpected input or GPU telemetry")
    metrics["poll_to_next_buffer_p95_ms"]=quantile(delay,.95)
    for key in ("main_cpu_ms","render_cpu_ms","process_cpu_ms","gpu_sample_ms_per_pass","vu1_interpreted"):
        metrics[key]=raw[key]
    return m,metrics


def series(args):
    ref=args.capture.resolve()
    root=ref.parent
    adb=connection(args)
    original,summary,_=control(ref)
    if original["game"]!="wrc" or (summary["first"],summary["end"],summary["pictures"])!=(14300,14400,104):
        raise ValueError("use WRC 14300-14400")
    base="/sdcard/Android/data/org.pipeknight.wrc.pilot/files/"
    for name,value in original["stream"].items():
        if file_hash(ref/name)!=value or adb("shell","sha256sum",base+name).split()[0]!=value:
            raise ValueError("different PGS1 input: "+name)
    apk=root/"wrc-matrix.apk"
    out=root/time.strftime("matrix-%Y%m%d-%H%M%S")
    out.mkdir()
    state=dict(apk=file_hash(apk),reference=ref.name,oracle=summary,headless=[],live=[],planned=ORDER,
               condition=condition_policy(cool_retry=True),samples={})
    manifests=[]
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    def prepare(label):
        tag=f"{label}-{len(state[label]):02}"
        digest=condition(adb,out/(tag+".condition"),state["condition"]["ready_deci_c"])
        state["samples"][tag]=dict(sensor=digest)
        save()
        return tag
    def completed(tag,folder,m):
        state["samples"][tag].update(name=folder.name,manifest=file_hash(folder/"run.json"))
        save()
        check_operating_range(m)
        manifests.append(m)
        settings(manifests)
    print(out,state["apk"],flush=True)
    save()
    try:
        if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
        exact={}
        headless=[]
        for kind,modes in (("verify",range(4)),("time",(0,1,2,3,0))):
            for mode in modes:
                tag=prepare("headless")
                folder,m=run(adb,root,"wrc",apk,ref,kind,summary,matrix=mode,preflight=state["samples"][tag]["sensor"])
                completed(tag,folder,m)
                if m["apk"]!=state["apk"] or m["observed"]["driver"]!=original["observed"]["driver"]:
                    raise ValueError("wrong device or program")
                if kind=="verify": exact[mode]=m["matrix"]
                else:
                    if not equivalent(m["matrix"],exact[mode]): raise ValueError("different timed coverage")
                    headless.append(m)
                print(mode,m["matrix"],flush=True)
                state["headless"].append(dict(name=folder.name,mode=mode,kind=kind,counters=m["matrix"],timing=m.get("timing")))
                save()
            coverage(exact)
        state["screen_controls"]=settings(headless)
        save()
        power(out,state,manifests)
        if args.headless: return
        timed=[]
        metrics=[]
        counts={}
        first_image_run=None
        for verify,modes in ((True,(7,3)),(False,ORDER)):
            for mode in modes:
                cmd=[sys.executable,"-B",HERE/"run_pilot.py","wrc","--rig","--worker","--geometry","--native32",
                     "--fast-until","12900","--end-at","14600","--stage",args.stage,"--port",args.port,
                     "--adb",args.adb,"--wrc-matrix",str(mode)]
                cmd+=(["--waits","--wrc-check",ref] if verify else ["--clean"])
                log=out/f"live-{len(state['live']):02}.log"
                tag=prepare("live")
                with log.open("w") as stream:
                    p=subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT)
                text=log.read_text(errors="replace")
                if p.returncode: print(text[-1300:],flush=True)
                p.check_returncode()
                name,=re.findall(r"^wrc "+state["apk"]+r" (run-\d{8}-\d{6})$",text,re.M)
                completed(tag,root/name,json.loads((root/name/"run.json").read_text()))
                totals=joined((root/name/"runtime-waits.txt").read_text(errors="replace"))
                if totals!=state.setdefault("joined",totals): raise ValueError("different post-join write totals")
                m,t=route(root/name,ref,original,summary,mode,verify)
                c=m["matrix"]
                if m["apk"]!=state["apk"] or not equivalent(c,counts.setdefault(mode,c)):
                    raise ValueError("unmatched live coverage")
                if verify:
                    if first_image_run is None: first_image_run=root/name
                    else: compare_pngs(first_image_run,root/name,FLOOR_SHOTS,EXTENT)
                else:
                    timed.append(m)
                    metrics.append(t)
                state["live"].append(dict(name=name,mode=mode,verify=verify,counters=c,metrics=t))
                print(name,mode,t,flush=True)
                save()
                if timed:
                    state["controls"]=settings(timed)
                    if len(timed)==6 and paired_noise([v["wall_ms"] for v in metrics],True)>=5:
                        raise ValueError("unstable WRC A/A")
        coverage({i:counts[i+4] for i in range(4)})
        if power(out,state,manifests)!=state["controls"]: raise ValueError("different SS1 controls")
        state["comparison"]=paired([v["matrix"]["mode"] for v in timed],metrics)
        save()
        print(state["comparison"],flush=True)
    finally:
        check(adb,"wrc",True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--headless",action="store_true")
    from device_slot import phone
    args=parser.parse_args()
    with phone(): series(args)
