"""Reconcile live SS1 A/C/B/D, shadow and injected fallback against private worker and PGS1 evidence."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import re
from statistics import median
import struct
import subprocess
import sys
import time

from armsx2_run import connection
from device_slot import phone
from gs_audit import maps
from gs_series import receipt
from ordered_series import settings
from pilot_manifest import build_inputs,file_hash,observed
from rig_report import intervals,match_images,paired_noise,quantile,speed_gate
from run_pilot import HERE
from timing_report import report
from verify_install import check
import wrc_lineage
import wrc_matrix
import wrc_pass
import wrc_pass_run
import wrc_reader
import wrc_route
from wrc_series import METRICS
from wrc_stage import tape
import wrc_views
import wrc_wire


ROOT=HERE.parent/"local/android"
ARMS="ACBD"
EDGES=("AC","AB","AD","CD","BD")


def load(path):
    return json.loads(path.read_text())


def expected(path,refs):
    """Derive queue sizes from the original deliveries, including zero-draw strips and headers."""
    m=load(path/"run.json")
    unseen=len(refs)==1
    j=load(path/("lineage.json" if unseen else "lineage-both.json"))
    starts=(14800,) if unseen else (14320,14460)
    if (m["matrix"]["mode"]!=7 or j["oracles"]!={str(k):p.name for k,p in zip(starts,refs,strict=True)}
            or any(file_hash(path/k)!=v for k,v in m["wrc_trace"].items())):
        raise ValueError("unmatched SS1 producer")
    out={str(k):Counter() for k in starts}
    with ExitStack() as stack:
        gif=maps(stack,path/"wrc-path1.bin")
        log=(path/"runtime-waits.txt").read_text()
        stats,t=wrc_lineage.decode(maps(stack,path/"wrc-lineage.bin"),log,gif,unseen=unseen)
        if stats!=j["receipt"]: raise ValueError("different source journal")
        for kick,r in zip(t["kicks"],t["received"],strict=True):
            f,qwc,at=r[:3]
            row=out[str(f//10*10)]
            row["render_calls"]+=1
            call=t["programs"].get(kick[1])
            parent=t["programs"].get(call[1])
            if (parent[3],parent[4],call[3],call[4])!=(0x1810,0x5C820F12789286BC,0xe90,wrc_lineage.LEAF):
                continue
            n=call[11]
            if call[0]!=f or not 2<=n<=64 or qwc!=5+3*n or kick[5]!=qwc:
                raise ValueError("unaccounted SS1 kick")
            row.update(requested=1,chain=16*(qwc+1))
            a,b,tex,*tail=struct.unpack_from("<10Q",gif,at)
            if ((a,b,tex>>20&63)==(0x1000000030000003,0x3000000e,20) and
                    tail==[0x30000006,0,0x4b00004030000008,0x44,0x4b00004030000042,
                           0x302e4000ffff8000|n,0x30000512]):
                row.update(candidates=1,original=16*(qwc+1),wire=112+16*n)
    for k,row in out.items():
        chain=j["chains"][k+":1810/5C820F12789286BC->0E90/1235F1D42799E4F2"]
        if (row["requested"]!=chain["kicks"] or row["chain"]!=chain["bytes"]+16*chain["kicks"]
                or not row["candidates"]):
            raise ValueError("incomplete compact layout coverage")
    return out


def validate_bytes(d,rows):
    mode=d["mode"]
    for k,r in rows.items():
        if mode>=4 and d["cpu"][k]["render_calls"]!=r["render_calls"]:
            raise ValueError("incomplete PATH1 CPU samples")
        if mode in (0,4): continue
        s=d["spans"][k]
        if (any(s[name]!=r[name] for name in ("requested","candidates","original")) or
                mode in (1,3) and s["checked"]!=s["candidates"] or
                mode in (2,5) and (s["posted"]!=s["candidates"] or s["wire"]!=r["wire"]) or
                mode==3 and not (0<s["posted"]<s["checked"] and r["wire"]<s["wire"]<r["original"])):
            raise ValueError(f"{k}: missed submission, shadow or fallback: {s} vs {r}")


def controls(state):
    floor=ROOT/state["floor"]
    _,anchors,_=wrc_route.road(floor)
    trace=ROOT/state["trace"]
    refs=[ROOT/n for n in state["captures"]]
    sizes=expected(trace,refs)
    sources=[("straight",ref,None,sizes) for ref in refs]
    if state["views"]:
        folder=ROOT/state["views"]
        info=load(folder/"series.json")
        other,drives,geometry=wrc_views.controls(ROOT/info["drive"])
        if (not info.get("complete") or other!=floor or info["geometry"]!=geometry or
                len({v["signature"] for v in info["views"]})!=2):
            raise ValueError("unverified SS1 holdout")
        for i,(v,drive) in enumerate(zip(info["views"],drives,strict=True)):
            ref=ROOT/v["capture"]
            if drive.name!=v["reference"] or load(ref/"lineage.json")["semantic_sha256"]!=v["signature"]:
                raise ValueError("different camera or trace")
            sources.append((f"view{i}",ref,drive,expected(ref,[ref])))
    checks={}
    for i,(route,ref,drive,rows) in enumerate(sources):
        m,r,_=wrc_pass_run.reference(ref)
        oracle=(14300,14460,14800,14801)[i]
        if (r["first"]!=min(oracle,14800) or drive and int(m["command"][m["command"].index("ss1View")+1])!=i-2):
            raise ValueError("incorrect SS1 oracle order")
        if drive:
            if not wrc_route.inspect(ref,floor,drive)["moving_turn"]: raise ValueError("holdout no longer matches")
            fixed=(drive/"rig-input.txt").read_bytes()
            shots=wrc_route.read(drive)[4]
        else:
            if not load(ref/"stream-audit.json")["floor_checked"]: raise ValueError("missing floor comparison")
            fixed=tape(14600)
            shots={f.name:file_hash(f) for f in floor.glob("test-*.png")}
            if set(shots)!=set(wrc_route.FLOOR_SHOTS): raise ValueError("missing floor images")
        def clocks(p):
            return [(int(f[0]),int(f[4])) for f in map(str.split,(p/"rig-fields.txt").read_text().splitlines())]
        def polls(p):
            return [(int(f),bytes.fromhex(v)) for f,_,v in map(str.split,(p/"rig-polls.txt").read_text().splitlines())]
        if not drive and (clocks(ref)!=clocks(floor) or polls(ref)!=polls(floor)):
            raise ValueError("straight route does not match guest or SIO2 clocks")
        checks[oracle]=dict(route=route,ref=ref,meta=m,summary=r,fixed=fixed,shots=shots,rows=rows,
                            picture_source=drive or floor,anchors=anchors,clocks=clocks(ref),polls=polls(ref))
    return checks


def plan(state,checks):
    phase=state["phase"]
    scene=state["scene"]
    arms=ARMS if scene else "AB"
    if phase=="reader":
        if not state.get("reader"): raise ValueError("reader challenge needs its instrumented build")
        for policy in wrc_reader.ORDER: yield 14300,policy
        return
    if phase=="verify":
        for oracle in checks:
            for arm in ("ACSBFD" if scene else "ASBF"):
                yield oracle,arm
        return
    for oracle in checks:
        if oracle in (14460,14801) and phase!="gpu": continue
        if phase=="time":
            for _ in range(6): yield oracle,"A"
        for arm in arms+arms[::-1]+arms: yield oracle,arm


def selectors(state,oracle,arm):
    phase=state["phase"]
    if phase=="reader": return 0,0,0
    scene=state["scene"] if arm in "CD" else 0
    wire={"S":1,"F":3}.get(arm,2 if arm in "BD" else 0)
    if phase=="cpu": wire=5 if wire else 4
    clock={14300:14320,14460:14460,14800:14800,14801:14800}[oracle] if phase=="gpu" else 0
    return wire,scene,clock


def timing(path,rows,limit,*,submit_blocks=None):
    start,end=14300,14500 if limit==14600 else 14900
    acquired=match_images(rows,list(map(int,(path/"rig-images.txt").read_text().splitlines())))
    delay=[(acquired[int(f)+1]-int(t))/1e6 for f,t,_ in map(str.split,(path/"rig-polls.txt").read_text().splitlines())
           if start<=int(f)<end]
    lines=(path/"timing.log").read_text().splitlines()
    totals=report(lines,start,end)
    blocks=[report(lines,i,i+100)["compute_passes"] for i in range(start,end,100)]
    if (len(delay)!=end-start or min(delay)<0 or not totals["gpu_timestamp_supported"] or
            not totals["sampled_passes"] or min(blocks)<=0 or
            (blocks!=submit_blocks if submit_blocks is not None else limit==14600 and blocks!=[400,400]) or
            any(not rows[f][2]<=rows[f][10]<=rows[f][3] for f in range(start+1,end+1))):
        raise ValueError("incomplete live presentation or GPU records")
    result=intervals({f:r[1] for f,r in rows.items()},start,end)
    result["poll_to_next_buffer_p95_ms"]=quantile(delay,.95)
    for k in ("main_cpu_ms","render_cpu_ms","process_cpu_ms","vu1_interpreted"):
        result[k]=totals[k]
    return result,blocks


def trial(path,state,oracle,arm,c,baseline):
    verify=state["phase"]=="verify"
    wire,scene,clock=selectors(state,oracle,arm)
    m,rows,polls,samples,images,_=wrc_route.read(path)
    original=c["meta"]
    log=(path/"runtime-waits.txt").read_text(errors="replace")
    timing_log=(path/"timing.log").read_text()
    cmd=m["command"]
    if (cmd[:4]!=["shell","am","instrument","-w"] or cmd[-1]!="org.pipeknight.wrc.pilot/org.pipeknight.mobile.Probe"
            or (len(cmd)-5)%3 or set(cmd[4:-1:3])!={"-e"} or len(set(cmd[5:-1:3]))!=(len(cmd)-5)//3):
        raise ValueError("malformed live command")
    args=dict(zip(cmd[5:-1:3],cmd[6:-1:3],strict=True))
    limit=14600 if c["route"]=="straight" else 14900
    pins=dict(wrcMatrix=7,wrcWire=wire,wrcPass=scene,wrcCheck=int(verify),waits=int(verify),clean=int(not verify),
              limit=limit,drive=0,rig=1,worker=1,geometry=1,submit=0,native32=1,fastUntil=12900)
    if verify: pins["wireOracle"]=oracle
    if clock: pins["wireClock"]=clock
    upload=state.get("upload")
    submit_blocks=None
    if upload is not None:
        import wrc_upload
        if (wire or clock or state["phase"] not in ("verify","time") or not state.get("reader") or
                m.get("upload")!=dict(policy=upload,sha256=file_hash(path/"runtime-waits.txt"))):
            raise ValueError("invalid SS1 upload trial")
        pins["wrcUpload"]=upload
        ring=wrc_upload.counters(log,upload,13900,limit)
        submit_blocks=[sum(ring[f]["submits"] for f in range(i,i+100))
                       for i in range(14300,14500 if limit==14600 else 14900,100)]
    elif "upload" in m or "wrcUpload" in args or "[ss1-upload]" in log:
        raise ValueError("unexpected SS1 upload selection")
    expected=original["observed"]
    if state.get("reader"):
        pins["wireReader"]=arm if state["phase"]=="reader" else "fifo"
        expected=dict(expected,present=wrc_reader.presentation(pins["wireReader"]))
    if (any(args.get(k)!=str(v) for k,v in pins.items()) or ("wireOracle" in args)!=verify or
            ("wireReader" in args)!=bool(state.get("reader")) or ("reader" in m)!=("wireReader" in args) or
            ("wireClock" in args)!=bool(clock) or set(args)&{"gsReplay","ss1View","wrcClock","timeline"} or
            m["variant"]!="wire" or m["apk"]!=state["apk"] or m["inputs"]["libpilot_sha256"]!=state["native"] or
            m["observed"]!=observed(timing_log,log) or m["observed"]!=expected or
            any(m[k]!=original[k] for k in ("audio","surface","scale")) or
            any(m["inputs"][k]!=original["inputs"][k] for k in ("initial_state_sha256","staged_archives_sha256")) or
            m["route"]["limit"]!=limit or (path/"rig-input.txt").read_bytes()!=c["fixed"] or
            list(polls.items())!=c["polls"] or [(f,v[4]) for f,v in rows.items()]!=c["clocks"]):
        raise ValueError(f"{path.name}: unmatched executable, fixed tape, guest clock or controls")
    if (any(wrc_route.SAMPLE.pack(*samples[f])!=raw for f,raw in c["anchors"].items()
            if limit==14600 or f==14280) or limit==14900 and m["wrc_stage_sha256"]!=original["wrc_stage_sha256"]):
        raise ValueError("SS1 pose or viewing direction diverged")
    if verify:
        if receipt(log,"match")!=c["summary"] or m["matched_stream"]!=c["ref"].name:
            raise ValueError("live oracle mismatch")
        wrc_route.compare_pngs(c["picture_source"],path,c["shots"],wrc_route.EXTENT,subset=limit==14600)
    elif ("[gs-stream]" in log or "[wait-stats]" in log or images or "matched_stream" in m):
        raise ValueError("unexpected diagnostic work")
    if (wrc_matrix.joined(log)!=m["joined"] or wrc_matrix.counters(log,7,live=True,verify=verify)!=m["matrix"]
            or wrc_pass.counters(log,scene,bool(clock))!=m["scene"] or
            wrc_wire.receipt(log,wire,limit)!=m["wire"] or ("[wrc-clock]" in log)!=bool(clock)
            or ("clock_sha256" in m)!=bool(clock) or "[native-request]" in log):
        raise ValueError("inconsistent live diagnostic receipts")
    if limit==14600: wrc_matrix.straight_totals(m["joined"])
    validate_bytes(m["wire"],c["rows"])
    consumer=m["wire"].get("consumer")
    if bool(consumer)!=state.get("direct",False):
        raise ValueError("different SS1 consumer version")
    if consumer:
        if bool(consumer["oracle"])!=(verify and wire in (2,3)):
            raise ValueError("missing or unexpected direct payload oracle")
        if verify and wire in (2,3):
            window=str(14320 if oracle==14300 else min(oracle,14800))
            if consumer["oracle"]<m["wire"]["spans"][window]["posted"]:
                raise ValueError("incomplete compact oracle coverage")
    route=c["route"]
    base=baseline.setdefault(route,m)
    wrc_pass_run.coverage(m,base)
    if any(m[k]!=base[k] for k in ("route","route_id","inputs","joined","wrc_stage_sha256")):
        raise ValueError("changed lifetime GS, GIF, VIF totals or stage data")
    if verify:
        prior=baseline.setdefault(route+"-images",path)
        if prior!=path: wrc_route.compare_pngs(prior,path,images,wrc_route.EXTENT)
    if wire in (2,5):
        payload={k:v for k,v in m["wire"].items() if k not in ("mode","cpu","prep_ns","prep_calls","render_ns","render_calls","consumer")}
        if consumer: payload["consumer"]={k:v for k,v in consumer.items() if k!="oracle"}
        if payload!=baseline.setdefault(route+"-bytes",payload): raise ValueError("different compact selection")
    result=dict(name=path.name,arm=arm,oracle=oracle)
    if state.get("reader"):
        result["reader"]=wrc_reader.audit(path,m,rows,pins["wireReader"],diagnostic=state["phase"]=="reader")
    if clock:
        result["gpu"]=wrc_pass_run.clock(path,m,clock,scene,live=True)
    elif state["phase"]=="time":
        result["metrics"],blocks=timing(path,rows,limit,submit_blocks=submit_blocks)
        if blocks!=baseline.setdefault(route+"-passes",blocks): raise ValueError("changed GPU submission counts")
        result["blocks"]=blocks
    return m,result


def compare(values,arms,mode):
    if "".join(v["arm"] for v in values)!=arms+arms[::-1]+arms: raise ValueError("wrong paired order")
    rows={a:[v[mode] for v in values if v["arm"]==a] for a in arms}
    medians={a:{k:median(r[k] for r in trials) for k in trials[0]} for a,trials in rows.items()}
    effects={}
    for a,b in EDGES:
        if b not in rows or a not in rows: continue
        effects[a+b]={}
        for key in rows[a][0]:
            if key=="worst100_start" or min(r[key] for r in rows[a])<=0: continue
            savings=[100*(x[key]-y[key])/x[key] for x,y in zip(rows[a],rows[b],strict=True)]
            effects[a+b][key]=dict(savings=savings,median=median(savings))
    return dict(medians=medians,effects=effects)


def summarize(state,results,checks):
    phase=state["phase"]
    if phase=="reader":
        if tuple(r["arm"] for r in results)!=wrc_reader.ORDER: raise ValueError("incomplete reader challenge")
        return {arm:[r["reader"] for r in results if r["arm"]==arm] for arm in wrc_reader.ARMS}
    arms=ARMS if state["scene"] else "AB"
    out={}
    for o,c in checks.items():
        group=[v for v in results if v["oracle"]==o]
        if not group: continue
        label=str(o)
        if phase=="verify":
            out[label]={}
            for k,row in c["rows"].items():
                saved=row["original"]-row["wire"]
                out[label][k]=dict(row,selected_pct=100*saved/row["original"],chain_pct=100*saved/row["chain"])
        elif phase=="time":
            noise={k:paired_noise([r["metrics"][k] for r in group[:6]],k=="wall_ms") for k in METRICS}
            table=compare(group[6:],arms,"metrics")
            table["noise"]=noise
            for edge,e in table["effects"].items():
                a,b=(table["medians"][k] for k in edge)
                e["regressions"]=[k for k in METRICS[1:] if b[k]-a[k]>noise[k]]
                e["speed"]=speed_gate(50,a["wall_ms"],b["wall_ms"],e["wall_ms"]["savings"],
                                      noise["wall_ms"],e["regressions"])
                e["timing_pass"]=e["speed"]["timing_pass"]
                e["pass_5pct"]=e["speed"]["repeatable"] and e["wall_ms"]["median"]>=5
            out[label]=table
        elif phase=="cpu":
            out[label]={}
            for k in c["rows"]:
                for v in group:
                    p=v["cpu"][k]
                    v["ms"]={s+"_ms":p[s+"_ns"]/8e6 for s in ("prep","render")}
                if len({(v["cpu"][k]["prep_calls"],v["cpu"][k]["render_calls"]) for v in group})!=1:
                    raise ValueError("different CPU probe coverage")
                out[label][k]=compare(group,arms,"ms")
        else:
            if len({(v["gpu"]["descriptors"],v["gpu"]["inside"]) for v in group})!=1:
                raise ValueError("different live GPU dispatches")
            for v in group:
                fields=list(v["gpu"]["fields"].values())
                v["ms"]={k:median(r[k] for r in fields) for k in ("full_ms","tail_ms","draw_ms","consumer_ms")
                         if all(k in r for r in fields)}
            out[label]=compare(group,arms,"ms")
            out[label]["inside"]=group[0]["gpu"]["inside"]
    return out


def executable(digest):
    if not re.fullmatch("[0-9a-f]{64}",digest): raise ValueError("invalid wire APK digest")
    apk=ROOT/"wrc-wire.apk"
    if not apk.is_file() or file_hash(apk)!=digest: apk=ROOT/"private-controls"/digest[:12]/apk.name
    if file_hash(apk)!=digest: raise ValueError("changed compact executable")
    return apk


def direct_build(apk):
    import zipfile
    with zipfile.ZipFile(apk) as archive:
        return b"[ss1-direct]" in archive.read("lib/arm64-v8a/libpilot.so")


def audit(folder):
    state=load(folder/"series.json")
    checks=controls(state)
    apk=executable(state["apk"])
    if (direct_build(apk)!=state.get("direct",False) or wrc_reader.enabled(apk)!=state.get("reader",False)
            or build_inputs(apk,"wrc",None)["libpilot_sha256"]!=state["native"]
            or not state.get("complete") or len(set(state["runs"]))!=len(state["runs"])):
        raise ValueError("unverified SS1 experiment")
    baseline={}
    if state["phase"]!="verify":
        prior=ROOT/state["verified"]
        proof=load(prior/"series.json")
        if (proof["phase"]!="verify" or any(proof.get(k)!=state.get(k) for k in ("direct","reader")) or any(proof[k]!=state[k] for k in
                ("floor","trace","captures","views","scene","apk","native"))):
            raise ValueError("wrong verification series")
        replay(proof,checks,baseline)
    results=replay(state,checks,baseline)
    result=dict(apk=state["apk"],phase=state["phase"],scene=state["scene"],runs=results,
                comparison=summarize(state,results,checks))
    (folder/"wire-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print(folder.name,state["phase"],result["comparison"],flush=True)
    return result


def replay(state,checks,baseline):
    if not state.get("complete") or len(set(state["runs"]))!=len(state["runs"]):
        raise ValueError("incomplete or duplicated SS1 processes")
    results=[]
    manifests=[]
    for name,(o,a) in zip(state["runs"],plan(state,checks),strict=True):
        m,r=trial(ROOT/name,state,o,a,checks[o],baseline)
        if state["phase"]=="cpu": r["cpu"]=m["wire"]["cpu"]
        results.append(r)
        manifests.append(m)
    if state["phase"]!="verify": settings(manifests)
    return results


@phone()
def series(args):
    apk=executable(args.archive)
    digest=file_hash(apk)
    if args.archive!=digest: raise ValueError("changed compact executable")
    baseline={}
    if args.phase=="verify":
        state=dict(floor=args.floor.name,trace=args.trace.name,captures=[args.capture.name,args.second.name],direct=direct_build(apk),
                   reader=wrc_reader.enabled(apk),
                   views=args.views.name if args.views else None,scene=args.scene,apk=digest,
                   native=build_inputs(apk,"wrc",None)["libpilot_sha256"])
        checks=controls(state)
    else:
        prior=load(args.verified/"series.json")
        if (prior["phase"]!="verify" or prior["apk"]!=digest or direct_build(apk)!=prior.get("direct",False)
                or wrc_reader.enabled(apk)!=prior.get("reader",False)):
            raise ValueError("require the matching live verification")
        checks=controls(prior)
        replay(prior,checks,baseline)
        state=dict(prior,verified=args.verified.name)
    state.update(phase=args.phase,complete=False,runs=[])
    out=ROOT/time.strftime("ss1-wire-%Y%m%d-%H%M%S")
    out.mkdir()
    print(out,state,flush=True)
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    adb=connection(args)
    timed=[]
    seeds={}
    try:
        if "Success" not in adb("install","-r",apk): raise ValueError("installation failed")
        for o,a in plan(state,checks):
            c=checks[o]
            wire,scene,clock=selectors(state,o,a)
            fixed=out/(c["route"]+".txt")
            if not fixed.exists(): fixed.write_bytes(c["fixed"])
            cmd=[sys.executable,"-B","-u",HERE/"run_pilot.py","wrc","--rig","--worker","--geometry",
                 "--native32","--fast-until","12900","--end-at",str(c["meta"]["route"]["limit"]),
                 "--stage",args.stage,"--adb",args.adb,"--port",args.port,"--inputs",fixed,
                 "--wrc-stage","--wrc-matrix","7","--wrc-pass",str(scene),"--wrc-wire",str(wire)]
            cmd+=(["--waits","--wrc-check",c["ref"]] if args.phase=="verify" else ["--clean"])
            if apk.parent!=ROOT: cmd+=["--wire-archive",digest]
            if state.get("reader"): cmd+=["--wire-reader",a if args.phase=="reader" else "fifo"]
            if clock: cmd+=["--wire-clock",str(clock)]
            logfile=out/f"{len(state['runs']):02}-{o}-{a}.log"
            with logfile.open("w") as log:
                p=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
            text=logfile.read_text(errors="replace")
            if p.returncode: print(text[-2300:],flush=True)
            p.check_returncode()
            name,=re.findall(r"^wrc "+digest+r" (run-\d{8}-\d{6})$",text,re.M)
            state["runs"].append(name)
            save()
            m,r=trial(ROOT/name,state,o,a,c,baseline)
            print(name,o,a,r.get("metrics",m["wire"]["cpu"] or m["wire"]["spans"] or r.get("reader")),flush=True)
            if args.phase!="verify":
                timed.append(m)
                settings(timed)
            if args.phase=="time":
                rows=seeds.setdefault(o,[])
                rows.append(r["metrics"]["wall_ms"])
                if len(rows)==6 and paired_noise(rows,True)>=5: raise ValueError("unstable live SS1 A/A")
        state["complete"]=True
        save()
    finally:
        check(adb,"wrc",True)
    return out,audit(out)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("verify","reader","cpu","gpu","time","audit"))
    parser.add_argument("--verified",type=Path)
    parser.add_argument("--scene",type=int,choices=(0,2,3,4,5),default=0)
    for name in ("floor","trace","capture","second","views","stage"):
        parser.add_argument("--"+name,type=Path)
    parser.add_argument("--archive")
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    args=parser.parse_args()
    if args.phase=="audit": audit(args.verified.resolve())
    else: series(args)
