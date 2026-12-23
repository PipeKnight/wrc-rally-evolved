"""Verify private CPU exclusions against a recorded zero-download window."""
import argparse
import bisect
from collections import Counter
import hashlib
import json
import mmap
from pathlib import Path
from statistics import median
import struct
import zlib
from floor_plan import WINDOWS, sections
from gs_snapshot import GS_BYTES
from pilot_manifest import file_hash
from rig_report import check_pad
from timing_report import report


def samples(path,meta,log):
    table=(path/"native.nm").read_bytes()
    if hashlib.sha256(table).hexdigest()!=meta["symbols_sha256"]: raise ValueError("wrong symbol table")
    addrs=[]
    labels=[]
    for line in table.decode(errors="replace").splitlines():
        cols=line.split()
        if len(cols)<4 or cols[2] not in ("t","T","w","W") or not int(cols[1],16): continue
        addrs.append(int(cols[0],16))
        labels.append((int(cols[1],16),cols[3]))
    if not addrs or sorted(addrs)!=addrs: raise ValueError("invalid symbols")
    def values(label):
        return [int(s,16) for line in log.splitlines() if line.startswith(f"[sample-{label}] ") for s in line.split()[1:]]
    native,interp=values("0"),values("interp")
    if not native or len(native)!=len(interp) or f"[sample] thread=0 count={len(native)}" not in log:
        raise ValueError("incomplete paired profile")
    groups=Counter()
    symbols=Counter()
    for pc,guest in zip(native,interp):
        index=bisect.bisect_right(addrs,pc)-1
        name="external"
        if index>=0 and pc-addrs[index]<labels[index][0]: name=labels[index][1]
        symbols[name]+=1
        scope,guest=divmod(guest,1<<32)
        if scope==1: label="queue_copy"
        elif scope==2: label="shadow_VIF1"
        elif scope: raise ValueError("invalid CPU profile scope")
        elif "interpret_from" in name or name.startswith((
                "_ZN3ps212_GLOBAL__N_15fetchEj","_ZN3ps212_GLOBAL__N_16simpleERNS_3CpuERKN6recomp4InsnE",
                "_ZN3ps212_GLOBAL__N_14slotERNS_3CpuERKN6recomp4InsnE",
                "_ZN3ps212_GLOBAL__N_19conditionERNS_3CpuERKN6recomp4InsnE")):
            label="forced_interp" if meta["game"]=="wrc" and 0x257220<=guest<0x257600 else "other_interp"
        elif "3gen" in name and "unit_" in name: label="EE"
        elif "3ps23iop" in name: label="IOP"
        elif "3ps24dmac" in name: label="DMA"
        elif "3ps23vif" in name: label="VIF"
        elif "mobile_gen" in name or "3ps22vu" in name: label="VU"
        elif "3ps23gif" in name: label="GIF"
        elif "3ps22gs5queue" in name: label="queue"
        elif "19loaded_atERKNS_10ModuleInfoEj" in name: label="module_validation"
        elif "memcpy" in name or "memmove" in name: label="copy"
        elif name=="external": label="external"
        else: label="other"
        groups[label]+=1
    counts,=[x for x in log.splitlines() if x.startswith("[floor-interp]")]
    return dict(n=len(native),counts=counts,groups=dict(groups),top=symbols.most_common(12))


def sample_costs(profile,cpu_ms):
    """Projected exclusive samples, not additional clocks or speedup estimates."""
    return {name:round(cpu_ms*n/profile["n"],4)
            for name,n in sorted(profile["groups"].items(),key=lambda it:-it[1])}


def thread_times(path,first,end,geometry):
    threads=["main","vu","render"] if geometry else ["main","render"]
    rows={k:{} for k in threads}
    for line in (path/"floor-threads.txt").read_text().splitlines():
        role,f,*vals=map(int,line.split())
        if not 0<=role<=2: raise ValueError("invalid role")
        name=("main","vu","render")[role]
        if len(vals)!=9 or name not in rows or f in rows[name]: raise ValueError("unexpected thread record")
        rows[name][f]=vals
    result={}
    keys="wall cpu core other present download state ring empty".split()
    for name,r in rows.items():
        if list(r)!=list(range(first,end+101)): raise ValueError(f"{name}: incomplete field clock")
        if any(b[0]<=a[0] or b[1]<a[1] or any(j<i for i,j in zip(a[3:],b[3:]))
               for a,b in zip(r.values(),list(r.values())[1:])): raise ValueError("non-monotonic clock")
        result[name]={k:round((b-a)/(end-first)/1e6,5) for k,a,b in zip(keys,r[first],r[end]) if k!="core"}
        result[name]["cores"]=dict(Counter(r[f][2] for f in range(first+1,end+1)))
        if r[first][5:7]!=r[end][5:7]: raise ValueError("unexpected synchronous transfer")
    return result


def placement(path,meta,first,end,main):
    requested=meta["floor_core"]
    table=path/"floor-placement.txt"
    if requested not in (-1,3,4,5,6,7) or file_hash(table)!=meta["placement_sha256"]:
        raise ValueError("unverified producer placement")
    rows=[list(map(int,l.split())) for l in table.read_text().splitlines()]
    if len(rows)!=end-first+1: raise ValueError("missing placement samples")
    freq={3:[],7:[]}
    previous=0
    for i,(f,want,core,mid,prime,wait) in enumerate(rows):
        if f!=first+i or want!=requested or core<0 or (want>=0 and core!=want) or wait<previous:
            raise ValueError(f"{f}: invalid core or wait clock")
        previous=wait
        for policy,value in ((3,mid),(7,prime)):
            if value==-1: continue
            if i%4 or value<=0: raise ValueError(f"{f}: invalid frequency sample")
            freq[policy].append(value)
    if requested>=0 and main["cores"]!={requested:end-first}:
        raise ValueError("producer migrated during pinned run")
    waits=(rows[-1][-1]-rows[0][-1])/(end-first)/1e6
    if waits>main["cpu"]: raise ValueError("wait CPU exceeds main CPU")
    main["wait_cpu"]=round(waits,5)
    main["active_cpu"]=round(main["cpu"]-waits,5)
    return {f"policy{k}_khz":dict(Counter(v)) for k,v in freq.items()}


PADDING=tuple(364+40*i+j for i in range(3) for j in (37,38,39))


def register_bytes(raw):
    """Keep fog, all float bit patterns, unused slots and the full CLUT."""
    if not raw or len(raw)%GS_BYTES: raise ValueError("partial GS registers")
    values=bytearray(raw)
    zeros=bytes(len(raw)//GS_BYTES)
    for pos in PADDING: values[pos::GS_BYTES]=zeros
    return values


def check_registers(path,reference):
    data=(path/"floor-gs.bin").read_bytes()
    values=register_bytes(data)
    if path==reference:
        with (path/"floor-plan.bin").open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as plan:
            a,b=sections(plan)["draws"]
            hashes=[v for _,v in struct.iter_unpack("<QQ",plan[a:b])]
        if [zlib.crc32(values[i:i+GS_BYTES]) for i in range(0,len(data),GS_BYTES)]!=hashes:
            raise ValueError("register snapshots disagree with plan")
        return
    control=(reference/"floor-gs.bin").read_bytes()
    expected=register_bytes(control)
    if values!=expected:
        offset=next((i for i,(a,b) in enumerate(zip(values,expected)) if a!=b),min(len(values),len(expected)))
        raise ValueError(f"{path.name}: GS registers diverged at row/byte {divmod(offset,GS_BYTES)}")
    changed=Counter(pos for pos in PADDING for a,b in zip(control[pos::GS_BYTES],data[pos::GS_BYTES]) if a!=b)
    print(path.name,"all register fields match; padding deltas by offset",dict(changed))


def motegi_route(path,meta):
    """Anchor a cold start to the complete ImageReader control, including all menu reads."""
    if (meta["game"]!="rre" or meta["route_id"]!="69f4b1590f95facdf535f1aa23b6af73f173195fa39cd57c649f635b2c43eb77"
            or hashlib.sha256(json.dumps(meta["route"],sort_keys=True,separators=(",",":")).encode()).hexdigest()!=meta["route_id"]
            or meta["observed"]["state"] is not None or meta["observed"]["boot"]!="SLUS_207.21 boot 00100008"
            or "initial_state_sha256" in meta["inputs"]):
        raise ValueError("use the cold Motegi control")
    def trace(name,index,count,expected):
        lines=[s.split() for s in (path/name).read_text().splitlines()]
        raw="".join(f"{line[0]} {line[index]}\n" for line in lines)
        if len(lines)!=count or hashlib.sha256(raw.encode()).hexdigest()!=expected:
            raise ValueError(f"{path.name}: different Motegi {name}")
        return lines
    fields=trace("rig-fields.txt",4,7000,"c7c7e95b39e83be708ed5e711d75a7e8273e33024a7b5c1ee1fc07f88682e24b")
    polls=trace("rig-polls.txt",2,6939,"3bab36c9d5ad8eba7aad16db4375a7e2b12aba688b23554e7f82455c1b569f2e")
    measured=[(int(f),int(t),bytes.fromhex(raw)) for f,t,raw in polls if int(f)>=6300]
    if [f for f,_,_ in measured]!=list(range(6300,7000)):
        raise ValueError("missing Motegi poll")
    for f,t,raw in measured:
        if not int(fields[f-1][1])<=t<int(fields[f][1]) or raw[1]!=0x79:
            raise ValueError(f"{f}: invalid pressure receipt or SIO2 timestamp")
        lx=168 if 6551<=f<6563 else 88 if 6601<=f<6613 else 128
        check_pad(raw,(0,lx,128,255 if f<=6550 else 0,0))


def inspect(path):
    meta=json.loads((path/"run.json").read_text())
    receipt=(path/"result.txt").read_text().splitlines()
    wrc=meta["game"]=="wrc"
    motegi=meta["game"]=="rre"
    pictures={"wrc":(14000,14500,14599),"rre":(6000,6500,6999)}
    expected={f"test-{f}.png" for f in pictures.get(meta["game"],())} if meta["floor"]=="record" else set()
    if ("INSTRUMENTATION_CODE: 0" not in receipt or "INSTRUMENTATION_RESULT: result=frame limit reached" not in receipt
        or "after" not in meta or {p.name for p in path.glob("*.png")}!=expected):
        raise ValueError("incomplete floor run or unexpected readback")
    first,end=WINDOWS[meta["game"]]
    state=0 if motegi else 13900 if wrc else 8000
    obs=meta["observed"]
    if (obs["state"]!=(None if motegi else f"loaded frame {state}") or not obs["native32"] or not obs["render_worker"]
        or obs["vu_worker"]!=wrc or obs["submit_worker"] or obs["dimensions"]!="640x480"):
        raise ValueError("wrong renderer, checkpoint or workers")
    stats=(path/"runtime-waits.txt").read_text(errors="replace")
    if "[floor-error]" in stats or "[wait-stats]" in stats: raise ValueError("divergence or wrong instrumentation")
    if wrc and ("0x00257220..0x00257600" not in stats or "[native-strip]" not in stats or "[native-diff]" in stats):
        raise ValueError("missing WRC controls")
    line,=[x for x in stats.splitlines() if x.startswith("[floor] ")]
    s={k:int(v) for k,v in (it.split("=") for it in line.split()[1:])}
    mode=meta["floor"]
    n=end+100-first+30
    if "gs_bytes" in s:
        gs=path/"floor-gs.bin"
        if s["gs_bytes"]!=GS_BYTES*n or gs.stat().st_size!=s["gs_bytes"] or file_hash(gs)!=meta["gs_sha256"]:
            raise ValueError("incomplete register capture")
    if (s["mode"]!=("record","normal","sink","parsed").index(mode)+1 or s["first"]!=first
        or s["last"]!=end+100 or s["fields"]!=n or s["invalid"] or s["fifo"] or not s["bytes"]
        or s["guest"]!=6*n or s["snapshots"]<=68<<20 or s["draws"]!=2*n or not s["wire"]
        or bool(s["ops"])!=(mode in ("record","parsed"))):
        raise ValueError("incomplete floor coverage")
    t=thread_times(path,first,end,wrc)
    if "floor_core" in meta:
        meta["frequencies"]=placement(path,meta,first,end,t["main"])
    clock=report((path/"timing.log").read_text().splitlines(),first,end)
    # WRC 162551, 201338 and 020143 each have 400+401 passes. The extra
    # pass at 14500 is the diagnostic readback. TOCA uses one per field.
    passes=(4 if wrc else 1)*(end-first) if mode in ("normal","record") else 0
    if wrc and mode=="record": passes+=1
    if clock["compute_passes"]!=passes: raise ValueError(f"expected {passes} passes: {clock}")
    # The record pass serializes samples and may force a screenshot at the end.
    if mode!="record" and (abs(t["main"]["wall"]-clock["wall_ms"])>.03 or abs(t["main"]["cpu"]-clock["main_cpu_ms"])>.03
        or abs(t["render"]["cpu"]-clock["render_cpu_ms"])>.03):
        raise ValueError("unexpected timing boundary")
    fields=[line.split() for line in (path/"rig-fields.txt").read_text().splitlines()]
    if any(len(v)!=11 for v in fields) or [int(v[0]) for v in fields]!=list(range(state+1,end+101)):
        raise ValueError("missing clock or pose")
    pose=[v[4:5]+v[6:10] for v in fields]
    polls=[line.split()[::2] for line in (path/"rig-polls.txt").read_text().splitlines()]
    if not polls: raise ValueError("empty controller trace")
    if motegi:
        motegi_route(path,meta)
    elif wrc:
        if [int(f) for f,_ in polls]!=list(range(state,end+100)) or any(not raw.startswith("ff79") for f,raw in polls):
            raise ValueError("incomplete WRC pressure polls")
        # The WRC control holds Cross continuously from 13600 through 14599.
        if meta["route"]["steps"][-1]!=[13600,1000,0x4000]: raise ValueError("different throttle window")
        for _,raw in polls: check_pad(bytes.fromhex(raw),(0,128,128,255,0))
        kernel=[line for line in stats.splitlines() if line.startswith("[native-strip]")][-1]
        counters={k:int(v) for k,v in (it.split("=") for it in kernel.split()[1:])}
        if counters["failed"] or counters["checked"] or not all(counters[k] for k in ("hits","eligible","vertices")):
            raise ValueError("unexpected kernel coverage")
    else:
        data=(path/"rig-input.txt").read_bytes()
        if hashlib.sha256(data).hexdigest()!=meta["route"]["rig-input.txt"]:
            raise ValueError("different input recording")
        inputs={int(f):list(map(int,pad)) for f,*pad in (line.split() for line in data.splitlines())}
        if [int(f) for f,_ in polls]!=list(range(state,end+100)):
            raise ValueError("incomplete TOCA 2 input coverage")
        for f,raw in polls:
            if not raw.startswith("ff79"): raise ValueError("missing pressure poll")
            check_pad(bytes.fromhex(raw),inputs[int(f)])
    if mode=="record":
        if file_hash(path/"floor-plan.bin")!=meta["plan_sha256"]:
            raise ValueError("plan digest mismatch")
        profile=samples(path,meta,stats)
    else: profile=None
    return meta,s,t,pose,polls,profile


def check_reference(record_path,reference):
    """Anchor a shortened plan to the visually inspected control."""
    meta,_,_,pose,polls,profile=inspect(record_path)
    if not profile: raise ValueError("use the record pass")
    base=json.loads((reference/"run.json").read_text())
    for k in ("game","surface","audio","scale","observed"):
        if meta[k]!=base[k]: raise ValueError(f"reference differs in {k}")
    vu=f"arm64-v8a-{meta['game']}-vu.a"
    if meta["inputs"]["staged_archives_sha256"][vu]!=base["inputs"]["staged_archives_sha256"][vu]:
        raise ValueError("reference VU mismatch")
    if meta["game"]=="rre":
        motegi_route(reference,base)
        if (base["variant"]!="motegi" or base["motegi"]["mode"]!=1 or base["motegi"]["depth"]!=2
                or meta["inputs"]["staged_archives_sha256"]!=base["inputs"]["staged_archives_sha256"]
                or meta["route"]!=base["route"] or any(file_hash(record_path/p.name)!=file_hash(p)
                    for p in (reference/f"test-{f}.png" for f in (6000,6500,6999)))):
            raise ValueError("different Motegi producer or pictures")
        return
    if meta["inputs"]["initial_state_sha256"]!=base["inputs"]["initial_state_sha256"]:
        raise ValueError("reference checkpoint mismatch")
    if meta["game"]=="wrc":
        if meta["route"]!=base["route"]: raise ValueError("WRC control route mismatch")
        for field in (14000,14500,14599):
            name=f"test-{field}.png"
            if (reference/name).read_bytes()!=(record_path/name).read_bytes():
                raise ValueError(f"field {field}: different PNG; inspect decoded pixels")
        return
    limit=meta["route"]["limit"]
    if meta["route"]["rig-seed.ps2"]!=base["route"]["rig-seed.ps2"]:
        raise ValueError("reference QA card mismatch")
    lines=(reference/"rig-input.txt").read_bytes().splitlines(keepends=True)
    if hashlib.sha256(b"".join(lines[:limit])).hexdigest()!=meta["route"]["rig-input.txt"]:
        raise ValueError("not a prefix of the verified TOCA recording")
    expected=[l.split() for l in (reference/"rig-fields.txt").read_text().splitlines()]
    wire=[l.split()[::2] for l in (reference/"rig-polls.txt").read_text().splitlines()]
    if pose!=[v[4:5]+v[6:10] for v in expected if int(v[0])<=limit] or polls!=[v for v in wire if int(v[0])<limit]:
        raise ValueError("control pose, clock or SIO2 differs")


def compare(paths):
    ref=None
    builds={}
    previous=0
    trials=[]
    for path in paths:
        meta,s,t,pose,polls,profile=inspect(path)
        prefix="placement-" if "floor_core" in meta else "floor-"
        variants=("floor-stock",) if meta["game"]=="rre" else (prefix+"O1",prefix+"O3")
        if meta["variant"] not in variants: raise ValueError("unexpected build")
        level=meta["variant"].split("-")[-1]
        signature=(meta["apk"],meta["symbols_sha256"],meta["inputs"])
        if builds.setdefault(meta["variant"],signature)!=signature: raise ValueError("different builds for one EE level")
        main=[int(line.split()[2]) for line in (path/"floor-threads.txt").read_text().splitlines() if line.startswith("0 ")]
        if main[0]<=previous: raise ValueError("overlapping or reordered trials")
        previous=main[-1]
        if ref is None:
            if meta["floor"]!="record": raise ValueError("start with the capture")
            ref,control,poses,wire=meta,s,pose,polls
        else:
            if profile: raise ValueError("unexpected second capture")
            if s.get("gs_bytes")!=control.get("gs_bytes"): raise ValueError("different GS verification formats")
            if trials and meta.get("floor_core")!=trials[0][-1].get("floor_core"):
                raise ValueError("mixed producer placements")
            if any(meta[k]!=ref[k] for k in ("game","route","route_id","plan_sha256","observed","scale","audio","surface")):
                raise ValueError("different route, plan or backend")
            for k in ("messages","bytes","reads","wire","draws","guest","snapshots"):
                if s[k]!=control[k]: raise ValueError(f"different {k}")
            if meta["floor"]=="parsed" and s["ops"]!=control["ops"]: raise ValueError("incomplete GIF plan")
            if pose!=poses or wire!=polls: raise ValueError("different guest clock, pose or SIO2")
            if meta["game"]!="rre" and meta["inputs"]["initial_state_sha256"]!=ref["inputs"]["initial_state_sha256"]:
                raise ValueError("different initial state")
            vu=f"arm64-v8a-{meta['game']}-vu.a"
            if meta["inputs"]["staged_archives_sha256"][vu]!=ref["inputs"]["staged_archives_sha256"][vu]:
                raise ValueError("different VU archive")
            trials.append((level,meta["floor"],path.name,t,meta))
        if "gs_bytes" in s: check_registers(path,paths[0])
        print(path.name,meta["variant"],meta["apk"][:12],meta["floor"],s)
        if "frequencies" in meta: print("frequency counts",meta["frequencies"])
        for name,values in t.items(): print(name,values)
        if profile:
            print("record only",profile)
            print("record main sampled ms/field",sample_costs(profile,t["main"]["cpu"]))
    return trials


def summarize(trials):
    """Bounds assume the measured non-GS threads keep the same work and clocks."""
    modes=("normal","sink","parsed")
    result={}
    for level in ("O1","O3","stock"):
        groups={mode:[t for l,m,_,t,_ in trials if l==level and m==mode] for mode in modes}
        if not any(groups.values()): continue
        if not all(groups.values()): raise ValueError(f"{level}: missing CPU mode")
        rows={}
        for mode,measurements in groups.items():
            row={"n":len(measurements)}
            for name in measurements[0]:
                row[name]={k:round(median(t[name][k] for t in measurements),5)
                           for k in measurements[0][name] if k!="cores"}
            rows[mode]=row
        normal,sink,parsed=(rows[mode] for mode in modes)
        # A faster replacement could bypass even the render worker. Do not
        # subtract its CPU time again from an overlapping main or VU clock.
        # Without a separate wait CPU clock, all CPU used in a wait is at
        # most that wait's elapsed duration. Use the conservative endpoint.
        keep=[]
        for name in ("main","vu"):
            if name not in parsed: continue
            thread=parsed[name]
            blocked=sum(thread.get(k,0) for k in ("empty","ring","other","present","download","state"))
            keep.append(thread.get("active_cpu",max(0,thread["cpu"]-blocked)))
        floor=round(max(keep),5)
        target=1000/trials[0][-1]["route"]["hz"]
        result[level]=dict(modes=rows,retained_cpu_ms=floor,cpu_gap_ms=round(floor-target,5),
                           gs_ceiling_ms=round(normal["main"]["wall"]-floor,5),
                            sink_wall_gap_ms=round(sink["main"]["wall"]-target,5),
                           walk_render_delta_ms=round(sink["render"]["cpu"]-parsed["render"]["cpu"],5))
    return result


def paired(trials):
    """Validate acquisition order and expose per-pair diagnostic deltas."""
    modes=("normal","sink","parsed")
    pair=[(level,mode) for level in ("O1","O3") for mode in modes]
    if [(level,mode) for level,mode,*_ in trials]!=pair+pair[::-1]+pair:
        raise ValueError("use --level O1 --matrix for three ordered pairs")
    ref=trials[0][-1]["before"]
    for _,_,name,_,meta in trials:
        for side in ("before","after"):
            for key in ("model","android","build","low_power","thermal","wakefulness",
                        "policy3_max_khz","policy7_max_khz"):
                if ref.get(key) is None or ref[key]!=meta[side].get(key):
                    raise ValueError(f"{name}: different {key} {side}")
    pairs=[{(level,m):t for level,m,_,t,_ in trials[i:i+6]} for i in range(0,18,6)]
    result={}
    for mode in modes:
        row={}
        for metric in ("cpu","wall"):
            times=[(p["O1",mode]["main"][metric],p["O3",mode]["main"][metric]) for p in pairs]
            row[metric+"_delta_ms"]=[round(a-b,5) for a,b in times]
            row[metric+"_savings_pct"]=[round(100*(a-b)/a,4) for a,b in times]
        result[mode]=row
    for level in ("O1","O3"):
        result[level]={
            "normal_to_sink_wall_ms":[round(p[level,"normal"]["main"]["wall"]-p[level,"sink"]["main"]["wall"],5) for p in pairs],
            "walk_render_cpu_ms":[round(p[level,"sink"]["render"]["cpu"]-p[level,"parsed"]["render"]["cpu"],5) for p in pairs]}
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    parser.add_argument("--summary",action="store_true",help="Report medians and conditional GS bounds")
    parser.add_argument("--paired",action="store_true",help="Require the O1/O3 matrix and report all paired deltas")
    parser.add_argument("--reference",type=Path,help="Visually inspected Stage 0 control directory")
    args=parser.parse_args()
    paths=args.run
    if len(paths)==1 and (paths[0]/"runs.json").is_file():
        series=paths[0]
        paths=[series.parent/name for name in json.loads((series/"runs.json").read_text())]
    if args.reference:
        check_reference(paths[0],args.reference)
        print("Verified against",args.reference.name)
    trials=compare(paths)
    if args.summary: print(json.dumps(summarize(trials),indent=2))
    if args.paired: print(json.dumps(paired(trials),indent=2))
