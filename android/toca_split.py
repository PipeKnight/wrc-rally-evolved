"""Qualify a VIF1 worker on the same APK, input tape, surface and audio endpoint."""
import hashlib
import json
import re
from statistics import median

from motegi_device import check_preflight
from ordered_live import ROUTES,check_operating_range,check_sensor
from ordered_series import ORDER,differences,settings
from pilot_manifest import file_hash
from rig_report import paired_noise,speed_gate
from sound_audit import GRID_APKS,SPLIT_APKS,SAMPLE_APKS,PLACE_APKS,SERIAL,SELECTOR,MINUTE_TAPES,check_vif1
from sound_series import check_activity,load,trial_command
import toca_unpack
import toca_stream
import toca_burst
import toca_affinity
import toca_origins


HOST_RECEIPTS={
    "toca2":("dtm","5dc356a4d945ed437b379c0dbe5176a1d8fdbc7051498e5d58f88fa00edb567b",22),
    "toca3":("osc","2cc29fdb7b1e9d8e72738c3c7308f7e045f6d1582e0214c1dca0a59d60d1f4d0",0),
}
UNPACK_RECEIPTS={"toca2":"1ed63c500b97ca7bd874c8f4d16c3f01dc1555d28c06ea75e18474c64e4f21ae",
                 "toca3":"2c7adfb64b35dc1ad018c3d631ee9e91bb1ba706c4374b663dae673b151b325e"}
STREAM_RECEIPTS={"toca2":"862cb7ff2a1f20af0a1fd58e636ccd8768837329161d3f18c8c50bc63906256b",
                 "toca3":"ccdd68980f56f0448267642503afb7fc0bc798223287f72224e4c8dcbe0f243c"}
BURST_RECEIPTS={"toca2":"af504eb8ed9a22d63e8d838da9a2d215ec762475a67bf587ed895e6f740ceacf",
                "toca3":"c59a35c963cb7c56ec19248c13f152d07221e61eded9e06673077eb34442004d"}
BURST_LINKED={"toca2":"e1d2c29479806a6a6b2f66cda21d893de6df5cbac91a6b3124b45c2b8044325b",
              "toca3":"504a91343951c4e9910c83158b72ac365b529a6f671e2a926e70e1046c93fcb4"}
BURST_COUNTS={"toca2":dict(cycles=8926116,fences=22757634,starts=20846020),
              "toca3":dict(cycles=10902156,fences=8279874,starts=24635482)}
PLAN=([("oracle",2,False)]+[(phase,3,worker) for phase in ("verify","profile") for worker in (False,True)]
      +[("aa",3,False)]*6+[("paired",3,bool(arm)) for arm in ORDER])
# Price serial placement separately. Obtain each arm's diagnostic profile
# directly after verifying that arm, before the matched clean comparisons.
PLACE_PLAN=([("oracle",2,False)]+[(phase,3,prime) for prime in (False,True) for phase in ("verify","profile")]
            +PLAN[5:])
METRICS=("wall_ms","p95_ms","p99_ms","worst100_ms","sio2_to_surface_call_p95_ms")


def screen_origin(root,source,game):
    """Only this import failure preceded every foreground process, including injected loss."""
    folder=root/"toca-split-20261222-235705"
    if game!="toca3" or source.resolve()!=folder:
        raise ValueError("unmatched pre-launch graphics source")
    files={"series.json":"6cb77efdd845663a77662dd23df31afb7d02fa30146214efe35b4913aa4f3347",
           "loss.condition":"206baf15cd24560fe87534c7448c30a4c2f31d3fbce4b6e17a9a95021a4ca7b7",
           "loss.log":"79d4bc5226195154c163b1bff8b321dbef9bfedbbd64ae36bdaf66c82fd3f67a"}
    hashes=["89799b70de4e3344950c63889923b2c57bbbe171a3c5ff040f3fe66e188535eb",
            "2d35a368e723620754409b070bbf7528ea697946817736a3bf45a3d75b8ee405"]
    if any(file_hash(folder/k)!=sha for k,sha in files.items()):
        raise ValueError("changed pre-launch failure")
    state=load(folder/"series.json")
    if (state["game"]!=game or state["apk"]!=SPLIT_APKS[game] or state["geometry"]!=HOST_RECEIPTS[game][1]
            or state["runs"] or state["conditions"] or state["complete"] or "loss" in state
            or [file_hash(root/f/"series.json") for f in state["screens"]]!=hashes):
        raise ValueError("unexpected prior foreground trial or changed graphics screens")
    return dict(name=folder.name,files=files,screens=hashes),state["screens"]


def clearance(stage,minute):
    """The Linux comparison has separate instrumentation. Never time the packet hasher."""
    game=minute.game
    key,expected,interpreted=HOST_RECEIPTS[game]
    folder=stage/"ordered-host"/f"{key}-geometry-v1-60s"
    proof=folder/"audit-v1.json"
    if file_hash(proof)!=expected: raise ValueError("unverified split VIF1 host comparison")
    receipt=load(proof)
    if (receipt["minute"]!=minute.source or receipt["game"]!=game or
            receipt["matched"]["pictures"]!=len(minute.host) or receipt["matched"]["interpreted"]!=interpreted or
            any(file_hash(folder/arm/k)!=sha for arm,files in receipt["sources"].items() for k,sha in files.items())):
        raise ValueError("changed consumer packets, guest, or PCM control")
    return expected


def unpack_clearance(stage,minute,*,stream=False,burst=False):
    """Require the serial shadow comparison as well as the original packet differential."""
    from toca_frontend import RECEIPTS
    game=minute.game
    key=HOST_RECEIPTS[game][0]
    root=stage/"ordered-host"
    if stream and burst: raise ValueError("use independent stream and burst comparisons")
    variant="burst" if burst else "stream" if stream else "unpack"
    expected=(BURST_RECEIPTS if burst else STREAM_RECEIPTS if stream else UNPACK_RECEIPTS)[game]
    folder=root/f"{key}-{variant}-v1-60s"
    path=folder/"audit-v1.json"
    control=root/f"{key}-frontend-v1-60s/audit-v1.json"
    if file_hash(path)!=expected or file_hash(control)!=RECEIPTS[key]:
        raise ValueError("unverified VIF1 shadow comparison")
    info=load(path)
    baseline=load(control)
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,game)
    check_vif1((control.parent/"host.log").read_text(errors="replace"),game)
    if stream or burst:
        arm=root/"arm-stream-v1.json"
        if (file_hash(arm)!="6a8c53a58c76ccf333f3dda166b5596662749153f8dbb33209419da94125a4c8" or
                load(arm)["stream"]!=load(folder/"launch.json")["stream"]):
            raise ValueError("unmatched ARM64 stream generator")
    if burst:
        from toca_burst_arm import linked
        sha=SERIAL["burst"][game]
        archive=toca_burst.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/sha[:12]
        arm=root/"arm-burst-v1.json"
        if (file_hash(arm)!="91807d56444e0a7907714dd8e502658bb105ca22746f9827fdefa9dc044639fc" or
                load(arm)["generator"]!=load(folder/"launch.json")["burst"] or
                file_hash(archive/"linked-burst-v1.json")!=BURST_LINKED[game] or
                any(info["fast"][k]!=v for k,v in BURST_COUNTS[game].items())):
            raise ValueError("unmatched burst generator, linked loop or VU dispatches")
        linked(stage,game,sha)
    verify=toca_burst.receipt if burst else toca_stream.receipt if stream else toca_unpack.receipt
    if (info["game"]!=game or info["geometry"]!=clearance(stage,minute) or info["census"]!=RECEIPTS[key] or
            any(info[k]!=baseline[k] for k in ("starts","unpacks","geometry","game")) or
            any(info["sources"][k]!=baseline["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            any(file_hash(folder/k)!=sha for k,sha in info["sources"].items()) or
            info["fast"]!=verify(log,game,True)):
        raise ValueError("changed VIF1 or packet differential")
    return expected


def loss_order(text,pid,token):
    """Only an acquire error on the render thread may precede this producer's halt and drain."""
    events=[]
    for line in text.splitlines():
        m=re.search(r"\s(\d+)\s+(\d+) ([IE]) PS2Pilot: (.+)$",line)
        if not m or int(m[1])!=pid: raise ValueError("foreign loss challenge event")
        tid,level,label=int(m[2]),m[3],m[4]
        if level=="E" or label.startswith(("Vulkan render worker ","Geometry worker ","TOCA ","halt ","Motegi ")):
            events.append((tid,level,label))
        if label.startswith(("timing field=","render field=")): raise ValueError("late acquire failure")
    if len(events)!=4: raise ValueError("incomplete loss challenge")
    producer,renderer=events[0][0],events[1][0]
    if (len({pid,producer,renderer})!=3 or events!=[
            (producer,"I","Vulkan render worker online"),(renderer,"E","TOCA acquisition failed status=5"),
            (producer,"I","halt TOCA presentation interrupted"),(producer,"I","Motegi drained "+token)]):
        raise ValueError("failed to drain the interrupted surface")


def loss_control(folder,game,controls,native,*,grid=None,place=False,place_v2=False,samples=False,origins=False,**serial):
    """Verify the injected acquire and native drain independently of the subsequent Java release."""
    if place and (grid or game not in PLACE_APKS): raise ValueError("unmatched placement challenge")
    if place_v2 and (not place or native!=toca_affinity.NATIVE): raise ValueError("wrong placement challenge library")
    variants=[k for k,v in serial.items() if v]
    if set(serial)-SERIAL.keys() or sum((bool(grid),place,samples,origins,len(variants)))>1:
        raise ValueError("unmatched producer challenge")
    builds=(GRID_APKS if grid else SAMPLE_APKS if samples else toca_origins.APKS if origins else
            toca_affinity.APKS if place_v2 else PLACE_APKS if place else SERIAL[variants[0]] if variants else SPLIT_APKS)
    digest=builds[game]
    log=folder/"loss.log"
    sensor=folder/"loss.condition"
    check_sensor(sensor,362)
    name,=re.findall(r"^"+game+" "+digest+r" (run-\d{8}-\d{6})$",log.read_text(errors="replace"),re.M)
    path=folder.parent/name
    m=load(path/"run.json")
    data=load(path/"sound-display.json")
    pid=data["pid"]
    token=data["release"]["token"]
    _,first,_,hz=ROUTES[game]
    live=controls[2]
    last=grid.last if grid else first+hz*60
    route=dict(live["route"],limit=last)
    route["rig-input.txt"]=grid.sha if grid else MINUTE_TAPES[game]
    route_id=hashlib.sha256(json.dumps(route,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    cmd=trial_command(live,last,0,True,2,False,token,core="auto" if place else None,
                      **({SELECTOR[variants[0]]:False} if variants else {}))
    j=cmd.index("motegiLaunch")+2
    cmd[j:j]=["-e","tocaLost","1"]
    check_preflight((path/"preflight.txt").read_text())
    check_operating_range(m)
    if (not re.fullmatch("[a-f0-9]{24}",token) or not pid or data["requested_pid"]!=pid or
            data["errors"] or data["launch"]!="foreground" or data["marks"] or data["release"]["after"]!=m["after"]
            or m["apk"]!=digest or m["command"]!=cmd or m["game"]!=game or m["audio"] or
            m["inputs"]!=dict(live["inputs"],libpilot_sha256=native) or m["surface"]!="SurfaceView" or
            m["sound"]!=dict(mode=2,detail=False,preflight=file_hash(path/"preflight.txt"),
                             display_sha256=file_hash(path/"sound-display.json")) or
            m["route"]!=route or m["route_id"]!=route_id or file_hash(path/"rig-input.txt")!=route["rig-input.txt"] or
            grid and (grid.seconds!=60 or grid.game!=game or m["route"]!=grid.route) or
            set(data["snapshots"])!={"after"} or
            settings([m,dict(before=m["before"],after=data["snapshots"]["after"])])["wakefulness"]!="Awake" or
            (path/"crash-buffer-v1.json").exists()):
        raise ValueError("unmatched surface loss control")
    text=(path/"timing.log").read_text()
    loss_order(text,pid,token)
    if place_v2:
        toca_affinity.receipt(text,pid,"auto",stopped=True)
        if text.index("affinity-v2")<text.index("TOCA acquisition failed status=5"):
            raise ValueError("placement ended before injected loss")
    elif "affinity-v2" in text: raise ValueError("unexpected placement challenge")
    return path,data


def challenge(folder,game,controls,native,*,grid=None,place=False,samples=False,**serial):
    """Require the complete launch trace and release even when native rendering stopped early."""
    path,data=loss_control(folder,game,controls,native,grid=grid,place=place,samples=samples,**serial)
    pid,token=data["pid"],data["release"]["token"]
    result=(path/"result.txt").read_text().splitlines()
    if any(s.startswith("INSTRUMENTATION_RESULT: failure=") for s in result):
        raise ValueError("Activity failed during the injected loss challenge")
    check_activity(path,data,2,callbacks=2**63)
    expected=["launch=foreground","motegiRelease="+token,f"pid={pid}","presented=0",
              "result=TOCA presentation interrupted"]
    if (result[-1:]!=["INSTRUMENTATION_CODE: 1"] or len(result)!=len(expected)+2 or
            any(result.count("INSTRUMENTATION_RESULT: "+v)!=1 for v in expected)):
        raise ValueError("failed to drain the interrupted surface")
    files=("run.json","launch.log","timing.log","sound-display.json","result.txt")
    return dict(name=path.name,pid=pid,token=token,status=5,accepted=False,condition=file_hash(folder/"loss.condition"),
                log=file_hash(folder/"loss.log"),sources={k:file_hash(path/k) for k in files})


def compare(game,results,*,place=False,unpack=False,stream=False,burst=False,leaf=False,matrix=False,clip=False,
            box=False,esum=False,path1=False,group=False,hint=False,role=False,ram=False,recip=False,normal=False,
            position=False,bundle=False,fixed=False):
    decoder=unpack or stream or burst
    packet=leaf or matrix or clip or box or esum or recip or normal or position or fixed
    alternate=place or decoder or packet or path1 or group or hint or role or ram or bundle
    flags=dict(unpack=unpack,stream=stream,burst=burst,leaf=leaf,matrix=matrix,clip=clip,box=box,path1=path1,
               group=group,hint=hint,esum=esum,role=role,ram=ram,recip=recip,normal=normal,position=position,
               bundle=bundle,fixed=fixed)
    variant=next((k for k,v in flags.items() if v),None)
    baseline,candidate=("auto","prime") if place else ("stock",variant) if variant else ("serial","worker")
    if (place+sum(flags.values())>1 or place and game not in PLACE_APKS or
            alternate and any(r["worker"] for r in results) or
            any(("prime" in r)!=place or any((k in r)!=v for k,v in flags.items()) or
                ("fast_nops" in r)!=(stream or burst) or ("fast_writes" in r)!=decoder or
                ("fast_commands" in r)!=burst or ("silent_packets" in r)!=path1 or
                ("vu_packet" in r)!=packet or ("ring" in r)!=group or ("session" in r)!=hint or
                 ("traffic" in r)!=role or ("visits" in r)!=ram or ("sequences" in r)!=bundle for r in results) or
            [(r["phase"],r["cell"],r[candidate]) for r in results]!=(PLACE_PLAN if alternate else PLAN)):
        raise ValueError("wrong producer comparison order")
    if bundle:
        from toca_bundle_device import counters
        if any(r["sequences"]!=counters(game,r[candidate]) or
               any(type(n)!=int for n in r["sequences"].values()) for r in results):
            raise ValueError("unverified VIF1 bundle counts")
    if ram:
        import toca_ram_device
        for r in results: toca_ram_device.validate(r["visits"],game,r["ram"])
    if role:
        import toca_role_device
        for r in results: toca_role_device.validate(r["traffic"],game,r["role"])
    if group:
        import toca_group_device
        for r in results: toca_group_device.validate(r["ring"],game,r["group"])
    if hint:
        import toca_hint
        for r in results:
            toca_hint.validate(game,r["hint"],r["session"])
            if sum(b["wall_ns"] for b in r["session"]["blocks"])!=r["minute"]["timer"]["wall_ns"]:
                raise ValueError("unmatched hint clock")
        if len({r["session"]["preferred_ns"] for r in results if r["hint"]})!=1:
            raise ValueError("different hint update rates")
    if path1:
        import toca_scan
        if any(type(r["path1"])!=bool or r["silent_packets"]!=toca_scan.HOST[game][2]*r["path1"] for r in results):
            raise ValueError("unverified PATH1 arm")
    if fixed:
        from toca_fixed_device import counters
        if any(r["vu_packet"]!=counters(game,r[candidate]) or
               any(type(n)!=int for n in r["vu_packet"]["visits"].values()) for r in results):
            raise ValueError("unverified VU1 fixed-point arm")
    elif position:
        from toca_position_device import counters
        if any(r["vu_packet"]!=counters(game,r[candidate]) for r in results):
            raise ValueError("unverified VU1 position arm")
    elif normal:
        from toca_normal_device import counters
        if any(r["vu_packet"]!=counters(game,r[candidate]) for r in results):
            raise ValueError("unverified VU1 cleanup arm")
    elif recip:
        from toca_recip_device import counters
        if any(r["vu_packet"]!=counters(game,r[candidate]) for r in results):
            raise ValueError("unverified VU1 reciprocal arm")
    elif box:
        from toca_box_device import counters
        if any(r["vu_packet"]!=counters(game,r[candidate]) for r in results):
            raise ValueError("unverified VU0 arm")
    elif packet:
        from toca_leaf_device import counters
        if any(r["vu_packet"]!=counters(game,r[candidate],matrix=matrix,clip=clip,esum=esum) for r in results):
            raise ValueError("unverified VU1 leaf arm")
    if decoder:
        for r in results:
            counts=toca_unpack.COUNTS[game] if r[candidate] else [0]*4
            if (type(r[candidate])!=bool or r.get("fast_writes")!=dict(zip(toca_unpack.OPS,counts)) or
                    (stream or burst) and r["fast_nops"]!=(67200112 if game=="toca2" else 77109565)*r[candidate] or
                    burst and r["fast_commands"]!={k:v*r[candidate] for k,v in BURST_COUNTS[game].items()}):
                raise ValueError("unverified serial decoder arm")
    aa,ab=results[5:11],results[11:]
    noise={k:paired_noise([r["metrics"][k] for r in aa],k=="wall_ms") for k in METRICS}
    savings=differences([r["metrics"]["wall_ms"] for r in ab])
    a,b=[{k:median(r["metrics"][k] for r in ab if r[candidate]==arm) for k in METRICS} for arm in (False,True)]
    regressions=[k for k in METRICS[1:] if b[k]-a[k]>noise[k]]
    speed=speed_gate(ROUTES[game][-1],a["wall_ms"],b["wall_ms"],savings,noise["wall_ms"],regressions)
    audio={}
    for arm,label in enumerate((baseline,candidate)):
        trials=[r["audio"]["race"] for r in ab if r[candidate]==bool(arm)]
        audio[label]=[r["xruns"] for r in trials]
    return dict({baseline:a,candidate:b},noise=noise,savings=savings,regressions=regressions,speed=speed,
                xruns=audio,continuous=not any(audio[candidate]),
                improved=speed["timing_pass"] and median(audio[candidate])<=median(audio[baseline]))


def decision(game,results,*,place=False,**serial):
    """Price CPU separately from elapsed time and require the complete audio workload."""
    timing=compare(game,results,place=place,**serial)
    baseline,candidate=timing["xruns"]
    aa,ab=results[5:11],results[11:]
    regressions=timing["regressions"].copy()
    cpu={}
    for metric in ("main_cpu_ms","render_cpu_ms","process_cpu_ms"):
        noise=paired_noise([r["profile"][metric] for r in aa])
        a,b=[median(r["profile"][metric] for r in ab if r[candidate]==arm) for arm in (False,True)]
        cpu[metric]={baseline:a,candidate:b,"noise":noise}
        if b-a>noise: regressions.append(metric)
    for r in results[1:]:
        race=r["audio"]["race"]
        timer=r["minute"]["timer"]
        if (timer["wall_ns"]!=race["wall_ns"] or timer["steps"]!=60*ROUTES[game][-1] or
                r["profile"]["vu1_interpreted"]!=(12 if game=="toca2" else 0) or
                race["frames"]!=2880000 or race["calls"]!=90000 or race["active"]!=90000):
            raise ValueError("different minute clock, VU fallback or SPU2 signal")
    if any(r["audio"]["race"]["accepted"]!=2880000 or r["audio"]["race"]["errors"] or
           r["audio"]["race"]["shorts"] for r in results[5:]):
        regressions.append("audio_delivery")
    xruns=timing["xruns"]
    if median(xruns[candidate])>median(xruns[baseline]): regressions.append("xruns")
    return dict(timing=timing,cpu=cpu,regressions=regressions,promote=timing["improved"] and not regressions)
