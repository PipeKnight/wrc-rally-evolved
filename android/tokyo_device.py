"""Verify the actual disc, interpreter counts and fixed driver input in a Tokyo pilot."""
import base64
import hashlib
import json
import math
import re
import shlex
import subprocess
import threading
import zipfile
from pathlib import Path

from pilot_manifest import file_hash,observed
from rig_report import intervals,quantile,records as rig_records,save_audit
from timing_report import report
from tokyo import image_type,installed,moving_route,pilot,select
import tokyo_vu
from wait_report import summarize


def selection(game,stage):
    core=select(game,*installed(game))
    return core,pilot(core),tokyo_vu.verify(core,stage)


def joined_apk(core,digest):
    if not re.fullmatch("[0-9a-f]{64}",digest): raise ValueError("invalid Tokyo archive")
    apk=core.output/"private-controls"/digest[:12]/(core.game+"-tokyo.apk")
    if file_hash(apk)!=digest: raise ValueError("changed Tokyo reader APK")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        if (b"rig-reader.txt" not in z.read("classes.dex") or b"rig-surface.txt" not in native or
                not all(b"[tokyo-joined] "+tag in native for tag in (b"begin",b"end"))):
            raise ValueError("missing joined Tokyo counters or FIFO reader")
    return apk


def graphics_work(stats,displays):
    from tokyo_pixel import gpu_counts
    work=gpu_counts(stats,displays=(displays,))
    vif=[s for s in stats.splitlines() if s.startswith(("[vif0]","[vif1]"))]
    if (not vif or not any(" programs started on VU1" in s for s in vif) or
            [row.split()[2] for row in work["rows"] if row.startswith("[gif] path ")]!=["1","2","3"]):
        raise ValueError("incomplete Tokyo GIF or VIF counters")
    return dict(work,vif=vif)


def joined_work(stats,displays):
    """Only post-drain totals can be compared against the single-threaded PC run."""
    lines=stats.splitlines()
    stop,=[i for i,s in enumerate(lines) if s.startswith("[ee] stopped after ")]
    begin,=[i for i,s in enumerate(lines) if s=="[tokyo-joined] begin"]
    end,=[i for i,s in enumerate(lines) if s=="[tokyo-joined] end"]
    if not stop<begin<end: raise ValueError("premature Tokyo graphics counters")
    segment="\n".join(lines[begin+1:end])
    work=graphics_work(segment,displays)
    if work!=graphics_work(stats,displays):
        raise ValueError("ambiguous joined graphics receipts")
    return work


def measure(adb,args,cmd,out,core):
    """Keep the boot and GPU calibration even if the device's log ring wraps."""
    stream=subprocess.Popen([args.adb,"-P",args.port,"-d","logcat","-T","1","-v","threadtime","-s","PS2Pilot:I"],
                            stdout=subprocess.PIPE,text=True,errors="replace")
    boot=f"{core.metadata['identity']['program']} boot {core.metadata['entry']:08x}"
    lines=[]
    done=threading.Event()
    def collect():
        pid=None
        for line in stream.stdout:
            row=re.search(r"\s(\d+)\s+\d+\s+[A-Z]\s+PS2Pilot\s*: (.*)",line)
            if not row: continue
            if row[2]==boot:
                pid=row[1]
                lines.clear()
            if row[1]!=pid: continue
            lines.append(line)
            if row[2].startswith("halt "): done.set()
    reader=threading.Thread(target=collect,daemon=True)
    reader.start()
    try:
        result=adb(*cmd,timeout=7200)
        if "INSTRUMENTATION_CODE: 0" in result: done.wait(timeout=10)
    finally:
        stream.terminate()
        stream.wait(timeout=10)
        reader.join(timeout=10)
        if reader.is_alive(): raise RuntimeError("Unclosed Tokyo log stream")
        (out/"timing.log").write_text("".join(lines))
    return result,"".join(lines)


def validate_log(lines,pid,limit,fast_until=0):
    fields={"timing":[],"render":[]}
    threads={"timing":set(),"render":set()}
    for line in lines:
        row=re.search(r"\s(\d+)\s+(\d+)\s+[A-Z]\s+PS2Pilot\s*: (.*)",line)
        if not row or row[1]!=pid: raise ValueError("Different pilot process")
        block=re.match(r"(timing|render) field=(\d+)\s",row[3])
        if block:
            fields[block[1]].append(int(block[2]))
            threads[block[1]].add(row[2])
    expected=list(range(100,limit+1,100))
    # Fast-forward only produces sparse presentation callbacks. Never use
    # their deltas as paced samples; require all workers from fastUntil on.
    rendered=set(fields["render"])
    missing=[f for f in expected if f not in rendered]
    if (fields["timing"]!=expected or fields["render"]!=[f for f in expected if f in rendered]
            or any(f>=fast_until for f in missing) or any(len(ids)!=1 for ids in threads.values())
            or threads["timing"]==threads["render"] or sum("gpu_tick_ns=" in s for s in lines)!=1
            or sum("halt " in s for s in lines)!=1 or not lines[-1].endswith("halt frame limit reached")):
        raise ValueError("Incomplete Tokyo timing, calibration or render log")
    return missing


def sectors(args,path,sector,count):
    """Keep sector bytes intact even when Windows adb expands LF to CRLF."""
    cmd=shlex.join(["dd","if="+path,"bs=2048",f"skip={sector}",f"count={count}"])
    # Encode on the device. Never strip CRs from a binary stream: original
    # CR/LF pairs occur in the ELF too. Propagate failure of either command.
    result=subprocess.run([args.adb,"-P",args.port,"-d","shell","-T","set -o pipefail && "+cmd+" | base64"],
                          capture_output=True,timeout=60)
    data=base64.b64decode(b"".join(result.stdout.splitlines()),validate=True) if not result.returncode else b""
    if result.returncode or len(data)!=2048*count:
        raise ValueError(f"DVD read at LBA {sector}: exit {result.returncode}, "
                         f"{len(data)}/{2048*count} bytes; {result.stderr[:256]!r}")
    return data


def media(core,adb,args,base):
    path=base+"Disc.iso"
    if args.install:
        adb("shell","mkdir","-p",base)
        if adb("shell",f"if test -e {path}; then echo present; fi")!="present":
            free=int(adb("shell","df","-k",base).splitlines()[-1].split()[3])*1024
            if free<core.disc.stat().st_size+8*1024**3: raise ValueError("Insufficient free space on the phone")
            partial=path+".stage"
            adb("shell","test","!","-e",partial)
            adb("push",core.disc,partial,timeout=900)
            if adb("shell","sha256sum",partial,timeout=600).split()[0]!=file_hash(core.disc):
                raise ValueError("Incorrect ISO transfer")
            adb("shell","mv","-n",partial,path)
    if int(adb("shell","stat","-c","%s",path))!=core.metadata["disc_bytes"]:
        raise ValueError("Different staged DVD size")
    image=image_type(core.runner.parents[2])(core.disc)
    names={"SYSTEM.CNF",core.metadata["boot"],core.metadata["identity"]["program"]}
    checked={}
    with image.file:
        files={row[0].upper():row for row in image.files()}
        for name in sorted(names):
            _,_,sector,n=files[name]
            image.file.seek(2048*sector)
            local=image.file.read(n)
            if name==core.metadata["identity"]["program"] and local!=core.executable.read_bytes():
                raise ValueError("Cached runner changed")
            actual=sectors(args,path,sector,(n+2047)//2048)
            if actual[:n]!=local or len(local)!=n: raise ValueError(f"Different DVD content: {name}")
            checked[name]=dict(lba=sector,bytes=n,sha256=hashlib.sha256(actual[:n]).hexdigest())
    print("Matched phone and desktop",sorted(names),flush=True)
    return checked


def media_reference(core):
    """Reconstruct the extents independently from the selected local disc."""
    image=image_type(core.runner.parents[2])(core.disc)
    hashes={"SYSTEM.CNF":core.metadata["config_sha256"],core.metadata["boot"]:core.metadata["boot_sha256"],
            core.metadata["identity"]["program"]:core.metadata["elf_sha256"]}
    with image.file:
        files={row[0].upper():row for row in image.files()}
    return {name:dict(lba=files[name][2],bytes=files[name][3],sha256=value) for name,value in hashes.items()}


def moving_input(route,pad):
    """Every hold must be observed on the wire, including short LX corrections."""
    first,end=route["moving"]
    steering={}
    modes=set()
    samples=0
    for f,raw in pad:
        if not first<=f<end: continue
        data=bytes.fromhex(raw)
        mask=0
        for a,n,b in route["steps"]:
            if a<=f<a+n: mask|=b
        lx=128
        for a,n,axis,v in route["axis"]:
            if a<=f<a+n and axis==2: lx=v
        if (len(data)<9 or data[0]!=255 or data[1] not in (0x73,0x79) or data[2]!=0x5a or
            int.from_bytes(data[3:5],"little")^65535!=mask or data[5:9]!=bytes((128,128,lx,128))):
            raise ValueError(f"SIO2 mismatch at {f}: {data.hex()}")
        size=21 if data[1]==0x79 else 9
        if len(data)<size or data[size:]!=b"\xff"*(len(data)-size):
            raise ValueError(f"Invalid SIO2 length or padding at {f}")
        if size==21:
            order=(5,7,4,6,12,13,14,15,10,11,8,9)
            if data[9:21]!=bytes(255 if mask&(1<<i) else 0 for i in order):
                raise ValueError(f"Pressure mismatch at {f}")
        modes.add(data[1])
        steering[f]=lx
        samples+=1
    if sorted(steering)!=list(range(first,end)):
        raise ValueError("Incomplete moving controller coverage")
    lo,hi=min(steering.values()),max(steering.values())
    if not lo<128<hi: raise ValueError("Missing either steering direction")
    return dict(polls=samples,poll_fields=len(steering),stick=[lo,hi],modes=sorted(modes),
                nonneutral=sum(v!=128 for v in steering.values()))


def moving_profile(route,rows,lines,block):
    first,end=route["moving"]
    limit=route["limit"]
    if (list(rows)!=list(range(1,limit+1)) or end-first<600 or
            any(rows[f][1]<=rows[f-1][1] or rows[f][4]<=rows[f-1][4] for f in range(2,limit+1))):
        raise ValueError("Incomplete or reordered cold Tokyo route")
    hz=route["hz"]
    period=294912000//hz
    if any(not period*.99<rows[f][4]-rows[f-1][4]<period*1.01 for f in range(first+1,end+1)):
        raise ValueError("Unexpected guest cadence")
    if any(not 0<rows[f][2]<=rows[f][10]<=rows[f][3] for f in range(first,end+1)):
        raise ValueError("Missing moving render-worker handoff")
    times=intervals({f:row[1] for f,row in rows.items()},first,end)
    times["p50_ms"]=quantile([(rows[f][1]-rows[f-1][1])/1e6 for f in range(first+1,end+1)],.5)
    timing=report(lines,first,end)
    blocks=[report(lines,f,f+100) for f in range(first,end,100)]
    for part in blocks:
        f=part["first"]
        part["rig_wall_ms"]=(rows[f+100][1]-rows[f][1])/1e8
        part["sample_delta_ms"]=part["wall_ms"]-part["rig_wall_ms"]
        if (not part["gpu_timestamp_supported"] or not 0<part["sampled_passes"]<=part["compute_passes"]
                or not all(v and math.isfinite(v) and v>0 for v in
                           (part["gpu_tick_ns"],part["gpu_sample_ms_per_pass"],part["main_cpu_ms"],
                            part["render_cpu_ms"],part["process_cpu_ms"],part["wall_ms"]))
                or abs(part["sample_delta_ms"])>.01 or part["vu1_interpreted"]!=block[f+100][2]-block[f][2]):
            raise ValueError(f"Missing GPU, CPU or inconsistent block at {f}: {part}")
    cycles=rows[end][4]-rows[first][4]
    return dict(fields=end-first,timing=timing,measured=times,blocks=blocks,
                guest_cycles=cycles,guest_s=cycles/294912000,endpoint_cycles=rows[limit][4],
                budget_ms=1000/hz,gap_ms=times["wall_ms"]-1000/hz,
                speed_pct=100000/hz/times["wall_ms"],
                guest_speed_pct=cycles/294912000*100000/(end-first)/times["wall_ms"])


def generic_dispatch(stats,rows,shapes,shots):
    """Prove an all-generic route from the joined GS and actual surface work."""
    dispatch=re.findall(r"^\[gpu\] (\d+) submits, dispatches: (.+)$",stats,re.M)
    primitives=re.findall(r"^\[gs\] (\d+) primitives drawn, register writes: .+$",stats,re.M)
    if (len(dispatch)!=1 or len(primitives)!=1 or any(r[5] for r in rows.values()) or "[mobile32]" in stats or
            stats.splitlines().count("[gpu] native-scale 32-bit color with Z24/Z32")!=1):
        raise ValueError("unverified generic Tokyo pipeline")
    values=dispatch[0][1].split()
    keys="upload copy_read copy_write load_clut display raster resolve snapshot decode".split()
    if values[::2]!=keys or len(values)!=2*len(keys) or not all(n.isdecimal() for n in values[1::2]):
        raise ValueError("invalid generic Tokyo dispatch receipt")
    counts=dict(zip(keys,map(int,values[1::2])))
    presents=sum(bool(r[10]) for r in rows.values())
    if (not 0<presents<=int(dispatch[0][0]) or counts["display"]!=presents+shots or
            not 0<counts["raster"]<=int(primitives[0]) or not counts["upload"] or not counts["decode"] or
            not shapes or not 0<shapes[0][1]<shapes[-1][1]<=int(primitives[0])):
        raise ValueError("inconsistent generic Tokyo graphics work")
    return dict(submits=int(dispatch[0][0]),primitives=int(primitives[0]),presents=presents,dispatches=counts)


def records(path):
    """Some games only use a CT32/Z24 target during startup, or never use one."""
    meta,rows,pad,metrics=rig_records(path,require_mobile=False)
    if meta["variant"]!="tokyo" or not meta["observed"]["native32"]:
        raise ValueError("Expected the Tokyo native renderer")
    first,end=meta["route"]["moving"]
    counts=[rows[f][5] for f in range(first-300,meta["route"]["limit"]+1)]
    if any(b<a for a,b in zip(counts,counts[1:])):
        raise ValueError("MOBILE32 reset during paced rendering")
    if rows[end][5]==rows[first][5]:
        # A constant selector count is not evidence that the worker drew
        # anything. Check the independent renderer and GS receipts instead.
        stats=(path/"runtime-waits.txt").read_text()
        selectors=re.findall(r"^\[mobile32\] field=(\d+) batches=(\d+) z=(48|49)$",stats,re.M)
        shapes=[(int(f),int(n)) for f,n in re.findall(
            r"PS2Pilot\s*: frame (\d+) shapes (\d+)$",(path/"timing.log").read_text(),re.M) if first<=int(f)<=end]
        if (rows[first][5] and (not selectors or int(selectors[0][0])>=first) or
                stats.count("[mobile32]")!=len(selectors) or
                [int(n) for _,n,_ in selectors]!=list(range(1,counts[-1]+1,4096)) or
                [f for f,n in shapes]!=list(range(first,end+1,100)) or
                any(b<=a for (_,a),(_,b) in zip(shapes,shapes[1:])) or
                not all(0<rows[f][2]<=rows[f][10]<=rows[f][3] for f in range(first,end+1))):
            raise ValueError("Unverified generic Tokyo raster work")
        metrics["generic_window"]=dict(mobile_at_start=rows[first][5],shape_samples=shapes)
        if not rows[first][5]:
            images=0 if meta.get("tokyo_moving") else len(meta["route"]["shots"])
            metrics["generic_window"]["route"]=generic_dispatch(stats,rows,shapes,images)
    return meta,rows,pad,metrics


def trace_route(core):
    if core.game=="txrz": return pilot(core)
    if core.game!="txrd2": raise ValueError("no watchpoints for this Tokyo route")
    route=moving_route(core)
    return dict(route,shots=[f for f in pilot(core)["shots"] if f<route["limit"]])


def verify(path,core):
    meta,rows,pad,metrics=records(path)
    route=meta["route"]
    stats=(path/"runtime-waits.txt").read_text(errors="replace")
    first,end=route["moving"]
    inputs=meta["inputs"]["staged_archives_sha256"]
    game=core.game
    info=core.metadata
    name=info["identity"]["program"]
    ee=inputs[f"arm64-v8a-{game}/libps2game.a"]
    vu=inputs[f"arm64-v8a-{game}-vu.a"]
    signature=(f"[tokyo] boot={info['boot']} program={name} pal={int(route['hz']==50)} rtc={route['rtc']} "
               f"buttons={len(route['steps'])} axes={len(pilot(core)['axis'])} ee={ee} vu={vu}")
    vectors=meta["tokyo_vu"]["vectors"]
    obs=meta["observed"]
    log=(path/"timing.log").read_text()
    cmd=meta["command"]
    moving=meta.get("tokyo_moving",False)
    clean=cmd[cmd.index("waits")+1]=="0"
    expected_route=moving_route(core) if moving else pilot(core)
    if "tokyo_trace" in meta:
        if moving or clean or meta["tokyo_trace"]!=meta["apk"]:
            raise ValueError("a shader trace requires a dedicated diagnostic build with PNGs")
        expected_route=trace_route(core)
    no_images=clean or moving
    expected=dict(rig=1,worker=1,dtm=0,rigState=0,drive=0,record=0,sample=0,bench=0,
                  raster=0,trace=0,tile=0,strips=-1,point=0,quad=0,geometry=0,submit=0,fastUntil=first-300,
                  limit=route["limit"],waits=int(not clean),clean=int(no_images),native32=int(obs["native32"]),
                  pad=",".join(str(i) for t in route["steps"] for i in t))
    digest=hashlib.sha256(json.dumps(route,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    if (meta["core"]!=info or route!=expected_route or vu!=meta["tokyo_vu"]["archive"] or
            meta["game"]!=game or meta["variant"]!="tokyo" or meta["surface"]!="ImageReader" or
            meta["audio"] or meta["scale"]!=1 or meta["route_id"]!=digest or obs!=observed(log,stats) or
            cmd[:4]!=["shell","am","instrument","-w"] or cmd[-1]!=f"org.pipeknight.{game}.pilot/org.pipeknight.mobile.Probe" or
            len(cmd)!=5+3*len(expected) or set(cmd[4:-1:3])!={"-e"} or
            dict(zip(cmd[5:-1:3],cmd[6:-1:3],strict=True))!={k:str(v) for k,v in expected.items()} or
            {p.name for p in path.glob("test-*.png")}!=({f"test-{f}.png" for f in route["shots"]} if not no_images else set()) or
            obs["boot"]!=f"{name} boot {info['entry']:08x}" or
            obs["renderer"]!="Vulkan" or obs["dimensions"]!="640x480" or not obs["render_worker"] or
            obs["vu_worker"] or obs["submit_worker"] or not obs["driver"] or
            obs["vu"][-1:]!=[f"{vectors['vu1']} VU1 programs, {vectors['vu0']} VU0 programs"] or
            [v for v in stats.splitlines() if v.startswith("[tokyo] ")]!=[signature] or
            re.search(r"\[(?:ee|vu)-live|missing code at|unmapped entry|bad entry",stats)):
        raise ValueError("Unverified Tokyo executable, input or archives")
    block={}
    for line in stats.splitlines():
        if "[tokyo-interp]" not in line: continue
        # The render thread prints wgpu-time in several calls. The EE's
        # single complete record can land between two comma-separated items.
        match=re.fullmatch(r"(?:\[wgpu-time\] \d+ vblanks: [^][]+,)?"
                           r"\[tokyo-interp\] f=(\d+) ee=(\d+) vu0=(\d+) vu1=(\d+)",line)
        if not match: raise ValueError("Malformed Tokyo interpreter counters")
        f,*v=match.groups()
        counts=list(map(int,v))
        if int(f)!=100*(len(block)+1) or any(b<a for a,b in zip(block.get(int(f)-100,[]),counts)):
            raise ValueError("Missing or reset interpreter counters")
        block[int(f)]=counts
    if len(block)*100!=route["limit"]: raise ValueError("Incomplete interpreter reporting")
    calls=dict(zip(("ee","vu0","vu1"),[b-a for a,b in zip(block[first],block[end])]))
    lines=log.splitlines()
    pid,=re.findall(r"INSTRUMENTATION_RESULT: pid=(\d+)",(path/"result.txt").read_text())
    missing=validate_log(lines,pid,route["limit"],expected["fastUntil"])
    result=dict(**moving_profile(route,rows,lines,block),**moving_input(route,pad),clean=clean,
                calls=calls,cumulative=block[route["limit"]],mobile_batches=rows[end][5]-rows[first][5],
                missing_fast_render=missing)
    if "generic_window" in metrics: result["generic_window"]=metrics["generic_window"]
    if "acquisition_error" in metrics: result["acquisition_error"]=metrics["acquisition_error"]
    if "tokyo_joined" in meta:
        import wrc_reader
        if meta["tokyo_joined"]!=meta["apk"] or obs["submit_worker"]:
            raise ValueError("unmatched Tokyo reader")
        joined_apk(core,meta["apk"])
        result["reader"]=wrc_reader.audit(path,meta,rows,"fifo")
        result["joined"]=joined_work(stats,result["reader"]["presents"]+len(route["shots"]))
    elif "reader" in meta or "[tokyo-joined]" in stats:
        raise ValueError("unexpected Tokyo reader instrumentation")
    if not clean:
        result["diagnostic_waits"]=summarize(stats.splitlines(),first,end)
    elif any(tag in stats for tag in ("[wait-stats]","[wgpu-time]","[queue render]","[rig-trial]")):
        raise ValueError("Unexpected clean-run diagnostics")
    save_audit(path/"tokyo-audit.json",result)
    print("Tokyo coverage",{k:v for k,v in result.items() if k!="blocks"},flush=True)
    return result
