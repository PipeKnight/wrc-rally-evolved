"""Verify vblank, SIO2 and ImageReader records, keeping presentation proxies explicit."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import median

from timing_report import report as timing_report


def quantile(values, q):
    return sorted(values)[math.ceil(len(values)*q)-1]


def intervals(ends, start, end):
    if end-start<100: raise ValueError("need at least 100 fields")
    values=[(ends[f]-ends[f-1])/1e6 for f in range(start+1,end+1)]
    if min(values)<=0: raise ValueError("non-monotonic vblank clock")
    worst,first=max(((ends[f]-ends[f-100])/1e8,f-100) for f in range(start+100,end+1))
    return dict(wall_ms=(ends[end]-ends[start])/1e6/(end-start),
                p95_ms=quantile(values,.95),p99_ms=quantile(values,.99),
                worst100_ms=worst,worst100_start=first)


def match_images(rows,images):
    # There is no frame ID on an ImageReader buffer. Only match the FIFO
    # when every presentation has one acquisition and both clocks agree.
    frames=[(f,r[10]) for f,r in rows.items() if r[10]]
    if len(images)!=len(frames) or any(t<=p for t,p in zip(images[1:],images)):
        raise ValueError(f"{len(frames)} presents, {len(images)} acquisitions; cannot match FIFO")
    if any(b<=a for (_,a),(_,b) in zip(frames,frames[1:])):
        raise ValueError("non-monotonic surface clock")
    if any(t<sent for (_,sent),t in zip(frames,images)):
        raise ValueError("acquisition precedes presentation")
    return {f:t for (f,_),t in zip(frames,images)}


def check_pad(raw,expected):
    mask,lx,ly,gas,brake=expected
    mask|=(0x4000 if gas else 0)|(0x8000 if brake else 0)
    if len(raw)<9 or raw[0]!=255 or (raw[1],len(raw)) not in ((0x73,9),(0x79,21)) or raw[2]!=0x5a:
        raise ValueError("no analog poll")
    if (int.from_bytes(raw[3:5],"little")^65535)!=mask or raw[7:9]!=bytes((lx,ly)):
        raise ValueError("pad mask or stick mismatch")
    if raw[1]==0x79 and raw[15:17]!=bytes((gas,brake)):
        raise ValueError("pedal pressure mismatch")


def records(path,*,require_mobile=True):
    meta=json.loads((path/"run.json").read_text())
    if "after" not in meta or "observed" not in meta:
        raise ValueError(f"{path.name}: incomplete run manifest")
    receipt=(path/"result.txt").read_text().splitlines()
    if "INSTRUMENTATION_CODE: 0" not in receipt or "INSTRUMENTATION_RESULT: result=frame limit reached" not in receipt:
        raise ValueError(f"{path.name}: missing successful frame-limit result")
    start,end=meta["route"]["start"],meta["route"]["limit"]
    rows={}
    for line in (path/"rig-fields.txt").read_text().splitlines():
        parts=line.split()
        f=int(parts[0])
        if len(parts)!=11 or f in rows: raise ValueError("bad or repeated rig row")
        rows[f]=[float(x) if 6<=i<=9 else int(x) for i,x in enumerate(parts)]
    if not rows or list(rows)!=list(range(min(rows),end+1)) or start not in rows:
        raise ValueError("incomplete vblank coverage")
    times=intervals({f:r[1] for f,r in rows.items()},start,end)
    images=list(map(int,(path/"rig-images.txt").read_text().splitlines()))
    if f"INSTRUMENTATION_RESULT: presented={len(images)}" not in receipt:
        raise ValueError("acquisition count differs from the app result")
    try:
        acquired=match_images(rows,images)
    except ValueError as exc:
        times["acquisition_error"]=str(exc)
        acquired={}
    inputs={}
    source=path/("rig-recorded.txt" if "recording_sha256" in meta else "rig-input.txt")
    if "rig-input.txt" in meta["route"]:
        digest=meta.get("recording_sha256",meta["route"]["rig-input.txt"])
        if hashlib.sha256(source.read_bytes()).hexdigest()!=digest:
            raise ValueError("input file does not match the manifest")
        for line in source.read_text().splitlines():
            f,*state=map(int,line.split())
            inputs[f]=state
    polls=[]
    delays=[]
    for line in (path/"rig-polls.txt").read_text().splitlines():
        frame,tick,hexdata=line.split()
        f=int(frame)
        raw=bytes.fromhex(hexdata)
        if inputs and (5100 if meta["game"]=="toca3" else 8000)<=f<end:
            try: check_pad(raw,inputs[f])
            except ValueError as exc: raise ValueError(f"field {f}: {exc}") from exc
        if not start<=f<end: continue
        if not rows[f][1]<=int(tick)<rows[f+1][1]:
            raise ValueError(f"field {f}: SIO2 timestamp outside guest interval")
        polls.append((f,hexdata))
        if f+1 in acquired:
            delays.append((acquired[f+1]-int(tick))/1e6)
    if not polls: raise ValueError("no controller reads in window")
    if delays and min(delays)<0: raise ValueError("negative poll-to-buffer time")
    times.update(polls=len(polls),poll_fields=len(set(f for f,_ in polls)),
                 mobile_batches=rows[end][5]-rows[start][5],
                 poll_to_next_buffer_samples=len(delays),
                 poll_to_next_buffer_p95_ms=quantile(delays,.95) if delays else None)
    if any(rows[f][3]<=0 or rows[f][3]<rows[f][2] for f in range(start,end+1)):
        raise ValueError("missing render worker presentation")
    if meta["observed"]["native32"] and (times["mobile_batches"]<0 or require_mobile and not times["mobile_batches"]):
        raise ValueError("no MOBILE32 work in the selected window")
    if inputs:
        if [f for f,_ in polls]!=list(range(start,end)):
            raise ValueError("expected one DTM controller response per field in order")
        if any(not data.startswith("ff79") for _,data in polls):
            raise ValueError("DTM did not poll pressure mode throughout the window")
        positions=[tuple(rows[f][6:10]) for f in range(start,end+1)]
        if not all(math.isfinite(x) for r in positions for x in r): raise ValueError("invalid pose")
        times["min_25_field_displacement"]=min(math.dist(p[:2],q[:2]) for p,q in zip(positions,positions[25:]))
        times["heading_change_deg"]=math.degrees(math.remainder(
            math.atan2(*positions[-1][2:])-math.atan2(*positions[0][2:]),2*math.pi))
    return meta,rows,polls,times


def same_route(name,reference,candidate,*,generic_bench=False):
    ref,base,control,_=reference
    meta,rows,polls,_=candidate
    for key in ("apk","route","route_id","inputs","surface","audio","scale"):
        if meta[key]!=ref[key]: raise ValueError(f"{name}: different {key}")
    expected=ref["observed"]
    if generic_bench: expected=dict(expected,native32=False)
    if meta["observed"]!=expected: raise ValueError(f"{name}: different observed settings")
    if polls!=control:
        index=next((i for i,(a,b) in enumerate(zip(polls,control)) if a!=b),min(len(polls),len(control)))
        raise ValueError(f"{name}: SIO2 divergence at poll {index}: {polls[index:index+1]} vs {control[index:index+1]}")
    for f in range(ref["route"]["start"],ref["route"]["limit"]+1):
        if rows[f][4]!=base[f][4] or rows[f][6:10]!=base[f][6:10]:
            raise ValueError(f"{name}: guest cycle or pose divergence at field {f}")


def world_tour_passes(manifest,counts):
    """Reconstruct legacy boundaries from the actual per-block deferred cuts."""
    ordered=manifest.get("ordered",{})
    mode=ordered.get("counters",{}).get("mode")
    if mode not in (36,39,42,45,47,48,50,52,54,56,57,61): return counts
    ring=ordered["ring"]
    cuts=[ring[f"f{f}"] for f in range(5400,6400,100)]
    if (manifest["game"]!="toca3" or not manifest.get("joint_vu") or
            ordered.get("epochs",{}).get("first")!=5400 or ordered["epochs"]["count"]!=1000 or
            len(counts)!=10 or min(counts)<100 or min(cuts)<0 or
            (not 0<sum(cuts)<=ring["deferred"] if mode in (36,61) else ring["deferred"]!=0 or any(cuts))):
        raise ValueError("unverified World Tour palette deferral")
    original=[n+d for n,d in zip(counts,cuts,strict=True)]
    # Fixed steering tape, excluding the diagnostic PNG readbacks. An
    # unrelated submission must not be hidden by a valid deferred cut.
    if original!=[200]*6+[127,156,156,100]:
        raise ValueError("unexpected reconstructed World Tour pass count")
    return original


def validate_runs(paths,runs):
    validate_work(paths,runs)
    ref=runs[0][0]["before"]
    for path,(manifest,*_) in zip(paths,runs,strict=True):
        for phase in ("before","after"):
            for key in ("model","android","build","low_power","thermal","wakefulness"):
                if manifest[phase].get(key) is None or manifest[phase][key]!=ref.get(key):
                    raise ValueError(f"{path.name}: changed {key} at {phase}")


def validate_work(paths,runs):
    """Reconstruct clean work even when a separate device check rejected the last trial."""
    ref=runs[0][0]
    start,end=ref["route"]["start"],ref["route"]["limit"]
    osc=ref["game"]=="toca3"
    if ref["game"] not in ("toca2","toca3") or "rig-input.txt" not in ref["route"] or end-start<800:
        raise ValueError("the steering comparison needs at least 800 TOCA fields")
    if osc and (start,end,ref["route"].get("rtc"))!=(5400,6400,1700000000):
        raise ValueError("wrong Oschersleben steering control")
    previous_end=0
    expected_passes=None
    for path,run in zip(paths,runs,strict=True):
        manifest,rows,polls,times=run
        opts=manifest["command"]
        required=dict(rig=1,dtm=1,clean=1,drive=0,waits=0,record=0,sample=0,bench=0,trace=0,rigState=2)
        if osc: required["osc"]=1
        if "timeline" in opts or "floor" in opts or any(k not in opts or opts[opts.index(k)+1]!=str(v) for k,v in required.items()) or any(path.glob("*.png")):
            raise ValueError("not a clean run")
        if rows[start][1]<=previous_end: raise ValueError("duplicated, overlapping or reordered runs")
        previous_end=rows[end][1]
        if opts!=ref["command"]: raise ValueError(f"{path.name}: different command")
        same_route(path.name,runs[0],run)
        if times["min_25_field_displacement"]<0.5:
            raise ValueError(f"{path.name}: less than 0.5 m moved over a half-second; inspect motion")
        if osc:
            headings=[math.atan2(rows[f][8],rows[f][9]) for f in range(start,end+1)]
            deviation=max(abs(math.degrees(math.remainder(h-headings[0],2*math.pi))) for h in headings)
            if deviation<30 or all(bytes.fromhex(raw)[7]==128 for _,raw in polls):
                raise ValueError(f"{path.name}: missing turn at Oschersleben")
        elif times["heading_change_deg"]<30:
            raise ValueError(f"{path.name}: missing first right turn")
        if any(not rows[f][2]<=rows[f][10]<=rows[f][3] for f in range(start+1,end+1)):
            raise ValueError("surface timestamp outside presentation")
        if times["poll_fields"]!=end-start: raise ValueError("missing SIO2 fields")
        if times["poll_to_next_buffer_samples"]!=len(polls): raise ValueError("incomplete input latency coverage")
        stats=(path/"runtime-waits.txt").read_text(errors="replace")
        if any(tag in stats for tag in ("[wait-stats]","[rig-trial]","[wgpu-time]","[queue render]","[timeline]")):
            raise ValueError("unexpected timed diagnostics")
        log=(path/"timing.log").read_text().splitlines()
        cpu=timing_report(log,start,end)
        if osc:
            # A full CLUT slot ring can force a second submit in a field.
            # Only the ring trials can replace a full-ring submit with ordered dispatches.
            counts=[timing_report(log,f,f+100)["compute_passes"] for f in range(start,end,100)]
            counts=world_tour_passes(manifest,counts)
            if expected_passes is None: expected_passes=counts
            if min(counts)<100 or counts!=expected_passes:
                raise ValueError(f"{path.name}: inconsistent World Tour pass counts {counts}")
        if (not osc and cpu["compute_passes"]!=end-start) or cpu["render_cpu_ms"] is None:
            raise ValueError("unexpected compute pass count or missing worker timing")
        if abs(cpu["wall_ms"]-times["wall_ms"])>.01:
            raise ValueError("vblank and logcat interval clocks disagree")


def paired_noise(values,relative=False):
    if len(values)!=6: raise ValueError("need three A/A pairs")
    return max(abs(a-b)*(100/a if relative else 1) for a,b in zip(values[::2],values[1::2]))


SPEED_POLICY="adaptive-v1"


def speed_gate(hz,control_ms,candidate_ms,savings,noise,regressions):
    """Use the control's guest rate to price an incremental live change.

    Compare field-time savings to field-time noise. Convert each pair to
    throughput for the promotion threshold: +1% speed saves only 0.9901% time.
    """
    if (hz not in (50,60) or len(savings)!=3 or min(control_ms,candidate_ms)<=0
            or not 0<=noise<5 or not all(map(math.isfinite,(control_ms,candidate_ms,*savings)))
            or max(savings)>=100):
        raise ValueError("invalid or unstable live speed comparison")
    control=100000/(hz*control_ms)
    candidate=100000/(hz*candidate_ms)
    def reaches(value,limit):
        return value>=limit or math.isclose(value,limit,rel_tol=1e-12)
    minimum=1 if reaches(control,90) else 2 if reaches(control,70) else 5
    gains=[100*s/(100-s) for s in savings]
    repeatable=min(savings)>0 and median(savings)>noise and not regressions
    return dict(policy=SPEED_POLICY,hz=hz,control_pct=control,candidate_pct=candidate,
                minimum_gain_pct=minimum,gains_pct=gains,median_gain_pct=median(gains),
                repeatable=repeatable,timing_pass=repeatable and reaches(median(gains),minimum))


def save_audit(path,output):
    """Never replace a past decision when the analysis or evidence changes."""
    data=json.dumps(output,indent=2)+"\n"
    if path.exists():
        if path.read_text()!=data: raise ValueError(f"{path}: audit differs from saved evidence")
    else:
        with path.open("x") as f: f.write(data)


def slow_window(clocks,start,end):
    """Choose one common 100-field interval without cherry-picking a single stall."""
    def window(f):
        return median((clock[f+100]-clock[f])/1e8 for clock in clocks)
    return max(((f,window(f)) for f in range(start,end-99)),key=lambda item:item[1])


def series_paths(folder):
    names=json.loads((folder/"trials.json").read_text())
    if not isinstance(names,list) or len(names)!=6 or not all(
            isinstance(n,str) and re.fullmatch(r"run-\d{8}-\d{6}",n) for n in names):
        raise ValueError("incomplete or invalid A/A trial list")
    return [folder.parent/name for name in names]


def compare(paths,runs=None):
    if len(paths)!=6 or len({p.resolve() for p in paths})!=6:
        raise ValueError("need three distinct A/A pairs")
    if runs is None: runs=[records(p) for p in paths]
    if len(runs)!=6: raise ValueError("incomplete trial data")
    validate_runs(paths,runs)
    for key in ("wall_ms","p95_ms","p99_ms","worst100_ms","poll_to_next_buffer_p95_ms"):
        vals=[x[3][key] for x in runs]
        noise=paired_noise(vals,relative=key=="wall_ms")
        print(key,"median",round(median(vals),4),"noise",round(noise,4),"%" if key=="wall_ms" else "ms")
        if key=="wall_ms": field_noise=noise
    if field_noise>=5: raise ValueError("A/A noise is too high; stabilize the device")
    route=runs[0][0]["route"]
    clocks=[{f:row[1] for f,row in rows.items()} for _,rows,_,_ in runs]
    start,ms=slow_window(clocks,route["start"],route["limit"])
    print("Slowest common 100-field interval",start,start+100,"median",round(ms,4),"ms/field")


def desktop_checkpoints(rows,log,offset):
    """Compare positions with the desktop QA log, printed to two decimal places."""
    for line in log.read_text(errors="replace").splitlines():
        m=re.search(r"\[qa-drive\] f(\d+) player 1 next (\d+) xz ([-.\d]+) ([-.\d]+)",line)
        if not m: continue
        f=int(m[1])+offset
        if f not in rows: continue
        x,z=rows[f][6:8]
        yield f,int(m[2]),round(x,2),round(z,2),round(math.hypot(x-float(m[3]),z-float(m[4])),3)


def bench_trials(stats):
    # Early rig builds printed a literal backslash-n between bench records.
    stats=stats.replace(r"\n[", "\n[")
    markers=re.findall(r"\[rig-bench\] vblank=(\d+) field=(\d+) capturing=(\d+) mobile=(\d+)",stats)
    if len(markers)!=2 or markers[0][2:]!=("0","0") or markers[1][2:]!=("1","0"):
        raise ValueError("unverified generic GPU replay")
    if any(int(b)!=int(a)+1 for a,b in zip(markers[0][:2],markers[1][:2])):
        raise ValueError("GPU capture did not span one render field")
    if not re.search(r"\[bench\] memory after the frame: hash [0-9a-f]{16}\b",stats):
        raise ValueError("missing final benchmark memory fingerprint")
    trials={}
    for index,ms,name in re.findall(r"\[rig-trial\] (\d+) ([.\d]+) ([^\r\n]+)",stats):
        samples=trials.setdefault(name,[])
        if int(index)!=len(samples) or float(ms)<=0:
            raise ValueError("invalid or duplicate GPU trial")
        samples.append(float(ms))
    if not {"restore only","everything","without raster","without decode","without snapshot",
            "raster, big runs only (over 8 tiles)","raster, small runs only (8 tiles or fewer)"}<=trials.keys():
        raise ValueError("incomplete GPU replay")
    if any(len(v)!=3 for v in trials.values()): raise ValueError("incomplete GPU repetitions")
    return markers[-1][:2],trials


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    parser.add_argument("--aa",action="store_true",help="Verify an aa-* directory or six ordered run directories")
    parser.add_argument("--desktop",type=Path,help="Compare the DTM poses with the laps01 runner.log")
    parser.add_argument("--bench",action="store_true",help="Report prepared generic GPU work separately")
    parser.add_argument("--reference",type=Path,help="Verify the same route, poll bytes, cycles and poses as a diagnostic run")
    args=parser.parse_args()
    if args.aa and args.bench: parser.error("prepared GPU work is not a clean run")
    reference=records(args.reference) if args.reference else None
    if args.aa and len(args.run)==1: args.run=series_paths(args.run[0])
    runs=[]
    for path in args.run:
        run=records(path)
        if args.aa: runs.append(run)
        meta,rows,_,times=run
        if reference: same_route(path.name,reference,run,generic_bench=args.bench)
        if args.bench:
            (vblank,field),trials=bench_trials((path/"runtime-waits.txt").read_text(errors="replace"))
            opts=meta["command"]
            if opts[opts.index("bench")+1]!=vblank or meta["observed"]["native32"] is not False:
                raise ValueError("unexpected GPU replay configuration")
            if meta["observed"]["state"]=="loaded frame 8000" and int(field)!=8000+int(vblank):
                raise ValueError("unexpected local vblank mapping")
            print(path.name,"local vblank",vblank,"render marker",field)
            for name,values in trials.items(): print(name,round(median(values),4),values)
            continue
        print(path.name,json.dumps(times))
        if args.desktop:
            print("field desktop_point x z distance_from_desktop")
            for row in desktop_checkpoints(rows,args.desktop,meta["route"]["offset"]): print(*row)
    if args.aa: compare(args.run,runs)
