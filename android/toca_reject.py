"""Reconstruct interrupted foreground trials without promoting partial measurements."""
import hashlib
from datetime import datetime,timedelta
import re
import struct
import zipfile

from gs_series import ordered_receipt
from motegi_device import ACTIVITY,check_preflight,launch_lines
from ordered_live import ROUTES,check_operating_range,check_sensor,condition_policy
from ordered_series import settings
from pilot_manifest import build_inputs,file_hash,observed
from rig_report import paired_noise,records,save_audit
from sound_audit import CLOCK_APKS,MINUTE_APKS,MINUTE_TAPES,PLACE_APKS,SPLIT_APKS,UNPACK_APKS,surface
from sound_series import MissingSurfaceEvent,archive,check_activity,gates,load,trial,trial_command
from timing_report import report
import toca_split


ORACLES={
    "native":("toca3","214842","221916","minute-1.log",
              "7ef3814da1cae605f4bc80275977f2bd73dff942f1914a1df399fd1eef68a777",
              "cd9a211d26fb28839e7b7a79408b1df203c336d97c53b01ad25dca3e0e0fafb6",
              "f382d1801b19deedeee75754fd43ad6b13266320d309d5b3af82c7d5049a48a0"),
    "activity":("toca2","213524","214223","minute-2.log",
                "6fcb6ab49b2083b594791d14a2b90746d7a1745681e8e7149df01b86644b14b6",
                "63baf68897e22ed6d98356ec489fdb0d328e25138441d55faf47a75f9aa4bbc4",
                "3ded4cdab541c5d7baeb38d05b3735d2d1e1d1b2c2c48ab26517899e40ef6dd2"),
}


def recovered(path,game,pid,tid):
    """Match the recovered stderr to the aborting render thread, not just the package."""
    stderr,exit_hash={
        "toca2":("d9f11c19341da2c9405271681334d51f800682b0c1c724bf6cf0092e86755aa2",
                 "34d801c6f4b77f69b17d13fea91bf99d027a22f2e2257d73b359cbe459d3cf44"),
        "toca3":("2cc82543c8a1aecc83628c7aeea848a43ae310c5b354693a644f99c82c671e6c",
                 "98759188f01f189f9734344df179697821cc851945e5e08ad4fcb744cd67118e")
    }[game]
    stream=path/"recovered-stderr-v1.txt"
    info=path/"exit-info-v1.json"
    if file_hash(stream)!=stderr or file_hash(info)!=exit_hash: raise ValueError("unmatched recovery")
    text=stream.read_text(errors="replace")
    record=load(info)
    lines,=record["exit"]
    acquire=re.findall(r"^\[present\] getting the next screen picture: status (\w+) ",text,re.M)
    if (record["pid"]!=pid or not any(f" pid={pid} " in s for s in lines) or
            not any(f"process=org.pipeknight.{game}.pilot reason=5 (APP CRASH(NATIVE))" in s and
                    s.endswith("status=6") for s in lines) or
            text.count(f"thread '<unnamed>' ({tid}) panicked at src/lib.rs:605:5:")!=1 or
            text.count("Error in wgpuSurfaceConfigure: Validation Error")!=1 or
            text.count("Surface does not support the adapter's queue family")!=1 or
            acquire!=(["Lost"] if game=="toca3" else [])):
        raise ValueError("unmatched fatal reconfiguration")
    return dict(stderr=stderr,exit=exit_hash,pid=pid,tid=tid,acquire=acquire[0] if acquire else None,
                failed="wgpuSurfaceConfigure",cause="Surface does not support the adapter's queue family")


def reject_profile(folder,minute):
    """The clock APK completed both verifications, then aborted during the audio profile."""
    root=folder.parent
    game="toca2"
    digest=CLOCK_APKS[game]
    apk=archive(root,game,digest,minute=True)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    parent=apk.parent/"minute-1.log"
    later=root/"private-controls"/SPLIT_APKS[game][:12]/"split-1.log"
    stock=file_hash(root/"toca2-vk-arm64.apk")
    restored=f"{game} installed APK and original icon verified {stock}"
    state=load(folder/"series.json")
    if (file_hash(folder/"series.json")!="cc46f79a51c8bd3ea3472b7bae0cf31dd60936bfdb0b329ed63a56aadf7a8906" or
            file_hash(parent)!="3bcd0ae3bef8852a9fbc3fc014bf0b77ac11494be8309728d2e45c026fba7b9e" or
            file_hash(later)!="b6d364f7a6445ed6ee978f0fa25d3b3e4a5e1a5e70913b8adf3cf975461913c8" or
            parent.read_text().splitlines().count(restored)!=2 or restored not in later.read_text().splitlines() or
            "timed out after 420 seconds" not in parent.read_text() or state["game"]!=game or state["apk"]!=digest or
            state["complete"] or state["host"]!=minute.source or state["condition"]!=condition_policy(cool_retry=True)):
        raise ValueError("wrong interrupted clock comparison")
    controls=gates(root,state)
    shared={}
    verified={}
    names=[*state["runs"],"run-20261222-225932"]
    for i,(name,sha,phase) in enumerate(zip(names,state["conditions"],("oracle","verify","profile"),strict=True),1):
        sensor=folder/f"trial-{i:02}.condition"
        check_sensor(sensor,362)
        if (file_hash(sensor)!=sha or sensor.with_suffix(".log").read_text().splitlines().count(
                f"{game} {digest} {name}")!=1):
            raise ValueError("unmatched clock trial or conditioning")
        path=root/name
        if phase=="profile": break
        result=trial(path,phase,i+1,digest,native,controls,shared,380,minute=minute)
        if load(path/"minute-v1.json")!=result: raise ValueError("changed clock control")
        verified[name]=file_hash(path/"minute-v1.json")
    m=load(path/"run.json")
    data=load(path/"sound-display.json")
    launch=(path/"launch.log").read_text()
    text=(path/"timing.log").read_text()
    fault=load(path/"crash-buffer-v1.json")
    pid,tid=26451,26763
    token=m["command"][m["command"].index("motegiLaunch")+1]
    check_preflight((path/"preflight.txt").read_text())
    power=dict(before=m["before"],after=data["snapshots"]["before"])
    check_operating_range(power)
    prior=load(root/names[1]/"run.json")
    if (file_hash(path/"run.json")!="8e1c9ce6eaad2d4016691b28c421d8fbb7da1385714f0d7cc8739d42a176de5b" or
            file_hash(path/"crash-buffer-v1.json")!="99f64131e70944efb90e43c270da699ae9abe58041f8fdbccacdf9f9f963b7e1" or
            any(m[k]!=prior[k] for k in ("apk","game","variant","surface","audio","route","route_id","inputs")) or
            m["command"]!=trial_command(controls[2],max(minute.host),43,False,3,True,token) or
            m["sound"]!=dict(mode=3,detail=True,preflight=file_hash(path/"preflight.txt"),
                             display_sha256=file_hash(path/"sound-display.json")) or
            file_hash(path/"rig-input.txt")!=MINUTE_TAPES[game] or token in shared["tokens"] or
            "after" in m or "release" in data or (path/"minute-v1.json").exists() or
            data["pid"]!=pid or data["requested_pid"]!=pid or data["activity"]!=list(ACTIVITY) or
            data["errors"]!=["missing Motegi drain marker"] or data["launch"]!="foreground" or
            launch.splitlines()[0]!=data["observer"] or not data["observer"].endswith("observer-"+token) or
            [s for _,s in launch_lines(launch,pid)]!=["Motegi waiting "+token,*ACTIVITY,"Motegi ready 3 2 foreground"] or
            settings([power])!=shared["device"] or [f for f,_ in data["marks"]]!=list(range(8600,9501,100)) or
            (path/"result.txt").read_text().splitlines()!=["INSTRUMENTATION_RESULT: shortMsg=Process crashed.",
                                                          "INSTRUMENTATION_CODE: 0"]):
        raise ValueError("unmatched clock profile interruption")
    frames,=fault["debug"]
    signal,=fault["signal"]
    if (fault["pid"]!=pid or f" {pid} {tid} F libc" not in signal or "Fatal signal 6 (SIGABRT)" not in signal or
            not any(s.startswith(f"pid: {pid}, tid: {tid},") and ">>> org.pipeknight.toca2.pilot <<<" in s for s in frames) or
            not all(any(f"#{i} pc " in s and func in s for s in frames) for i,func in
                    ((10,"wgpuSurfaceConfigure+904"),(11,"gpu::present("),(12,"gs::present("),(14,"render_pending("))) or
            list(map(int,re.findall(rf"\s{pid}\s+{tid} I PS2Pilot: render field=(\d+) ",text)))!=list(range(8100,9501,100))):
        raise ValueError("wrong profile abort thread or stack")
    counts=[tuple(map(int,m)) for m in re.findall(r"sound field=(\d+) xruns=(\d+) delta=(-?\d+)",text)]
    race=[r for r in counts if r[0]>=8700]
    if ([r[0] for r in race]!=list(range(8700,9501,100)) or
            any(b[1]-a[1]!=b[2] for a,b in zip(race,race[1:]))):
        raise ValueError("incomplete diagnostic prefix")
    files=("run.json","timing.log","launch.log","result.txt","sound-display.json","crash-buffer-v1.json")
    out=dict(accepted=False,game=game,series=file_hash(folder/"series.json"),verified=verified,
             profile=name,sources={k:file_hash(path/k) for k in files},abort=recovered(path,game,pid,tid),
             diagnostic_prefix=report(text.splitlines(),8700,9500),prefix_xruns=race[-1][1]-race[0][1],
             restoration_timeout=file_hash(parent),later_verified_stock=stock,later_check=file_hash(later))
    target=folder/"rejected-profile-v1.json"
    save_audit(target,out)
    print(target,file_hash(target))


def crash(path,stage,apk,pid,timing):
    debugger=path/"crash-buffer-v1.json"
    proof=stage/"ordered-host/osc-249865e4bb7c-symbols-v1.json"
    if (file_hash(debugger)!="22508e0127a3d55908ce35b02f7b7b779ce838e3d7158bd277ea975c69a54aa7" or
            file_hash(proof)!="152c9adc9c7f20f0aba4f4b7ccabd65efce1907623fa5f55d4eb6c22fb8f2308"):
        raise ValueError("unmatched debugger or symbol map")
    symbols=load(proof)
    with zipfile.ZipFile(apk) as z: module=z.read("lib/arm64-v8a/libpilot.so")
    code,=[module[offset:offset+size] for i in range(struct.unpack_from("<H",module,56)[0])
           for kind,flags,offset,_,_,size,*rest in [struct.unpack_from("<II6Q",module,64+i*56)]
           if kind==1 and flags&1]
    log=load(debugger)
    fatal,=log["signal"]
    block,=log["debug"]
    hit=re.search(rf"\s{pid}\s+(\d+) F libc\s*: Fatal signal 6 \(SIGABRT\).* in tid (\d+) .* pid {pid} ",fatal)
    frames=[(int(m[1]),format(int(m[2],16),"x")) for s in block if
            (m:=re.search(r"#(\d+) pc ([0-9a-f]+) .*?/libpilot.so",s))]
    if (not hit or hit[1]!=hit[2] or log["pid"]!=pid or log["package"]!="org.pipeknight.toca3.pilot" or
            not any(s.startswith(f"pid: {pid}, tid: {hit[1]},") and f">>> {log['package']} <<<" in s for s in block) or
            symbols["native"]!=hashlib.sha256(module).hexdigest() or symbols["apk"]!=file_hash(apk) or
            symbols["executable"]!=hashlib.sha256(code).hexdigest() or
            frames!=list(enumerate(symbols["frames"],1)) or "wgpuSurfaceConfigure@plt" not in symbols["call"] or
            "handle_error_fatal" not in symbols["frames"]["225b7cc"] or
            list(map(int,re.findall(rf"\s{pid}\s+{hit[1]} I PS2Pilot: render field=(\d+) ",timing)))!=list(range(5200,7101,100))):
        raise ValueError("unmatched renderer abort")
    return dict(last_marker=7100,signal=6,tid=int(hit[1]),debugger=file_hash(debugger),
                symbol_map=file_hash(proof),call=symbols["call"],frames=symbols["frames"])


def focus_drain(text,pid,token,worker):
    """Distinguish a real focus callback from injection and from an aborted render thread."""
    messages=[]
    for line in text.splitlines():
        match=re.search(r"\s(\d+)\s+(\d+) I PS2Pilot: (.+)$",line)
        if not match or int(match[1])!=pid:
            raise ValueError("foreign or non-INFO focus evidence")
        if match[3].startswith(("Geometry worker ","Motegi ","halt ")):
            messages.append((int(match[2]),match[3]))
    producer=messages[-1][0] if messages else None
    expected=([(producer,"Geometry worker online")] if worker else [])+[(pid,"Motegi focus false")]
    if worker: expected.append((producer,"Geometry worker joined"))
    expected.extend([(producer,"halt TOCA presentation interrupted"),(producer,"Motegi drained "+token)])
    if messages!=expected or producer==pid or "TOCA acquisition failed" in text:
        raise ValueError("invalid focus loss or drain order")
    return producer


def stamp(value):
    return datetime.strptime("2000-"+value,"%Y-%m-%d %H:%M:%S.%f")


def focus_events(history):
    events={}
    previous=None
    for when,kind in history:
        t=stamp(when)
        if previous and t<previous: raise ValueError("unordered Activity history")
        previous=t
        if kind in ("input_focus:entering","wm_pause_activity","input_focus:leaving","wm_stop_activity"):
            if kind in events: raise ValueError("ambiguous Activity transition")
            events[kind]=t
    if list(events)!=["input_focus:entering","wm_pause_activity","input_focus:leaving","wm_stop_activity"]:
        raise ValueError("missing Android pause before focus loss")
    return events.values()


def pause_order(history,text):
    """Relate the pilot's lifecycle events to its own callbacks, in device log time."""
    focus,=[stamp(s[:18]) for s in text.splitlines() if s.endswith(" Motegi focus false")]
    drain,=[stamp(s[:18]) for s in text.splitlines() if " Motegi drained " in s]
    enter,pause,leave,stop=focus_events(history)
    if not enter<pause<=leave<=focus<=drain<=stop:
        raise ValueError("pause does not precede the protected halt")
    ms=timedelta(milliseconds=1)
    return dict(pause_to_callback_ms=(focus-pause)//ms,callback_to_drain_ms=(drain-focus)//ms)


def late_pause(history,text):
    """A pause after a successful native drain can still invalidate the Java handshake."""
    enter,pause,leave,stop=focus_events(history)
    failure,=[stamp(s[:18]) for s in text.splitlines() if s.endswith(" TOCA acquisition failed status=5")]
    drain,=[stamp(s[:18]) for s in text.splitlines() if " Motegi drained " in s]
    if not enter<failure<=drain<pause<=leave<=stop:
        raise ValueError("not a post-drain pause")
    ms=timedelta(milliseconds=1)
    return dict(acquire_to_drain_ms=(drain-failure)//ms,drain_to_pause_ms=(pause-drain)//ms,
                pause_to_leave_ms=(leave-pause)//ms)


def reject_placement(folder,minute):
    root=folder.parent
    game="toca2"
    digest=PLACE_APKS[game]
    apk=archive(root,game,digest,minute=True)
    parent=apk.parent/"place-1.log"
    stock=file_hash(root/"toca2-vk-arm64.apk")
    state=load(folder/"series.json")
    if (minute.game!=game or state["game"]!=game or state["apk"]!=digest or state["host"]!=minute.source or
            state["placement"]!=["auto","7"] or state["runs"] or state["conditions"] or "loss" in state or
            state["complete"] or state["condition"]!=condition_policy(cool_retry=True) or
            file_hash(folder/"series.json")!="e62b9911fd55f3308a8e5c61fb30d0d200350abc544955041bcf006d2bca7071" or
            file_hash(parent)!="ed250f7fb0b25f8a05c304198307fb2aecbdca649b8eabddc10178fa2f431e26" or
            parent.read_text().splitlines().count(f"{game} installed APK and original icon verified {stock}")!=3 or
            any(folder.glob("trial-*")) or any((folder/f).exists() for f in
                    ("loss-v1.json","audit-v1.json","placement-decision-v1.json"))):
        raise ValueError("unmatched placement interruption")
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    path,data=toca_split.loss_control(folder,game,gates(root,state),native,place=True)
    pid,token=data["pid"],data["release"]["token"]
    text=(path/"timing.log").read_text()
    launch=(path/"launch.log").read_text()
    check_activity(path,data,2)
    if (path.name!="run-20261223-005256" or pid!=325 or
            file_hash(path/"run.json")!="1f6c1d22ff79ab158714952fc9aca7488baa1fabc78516cff6b7bf8aff475232" or
            file_hash(path/"timing.log")!="9adfeb25f921e77041b4fe52fe8f44cbe156d39958170a90d903b40ab78a46a0" or
            file_hash(path/"launch.log")!="e810c3d69811ad86d547237cc6d54492e4c0f6f08cd1e8debb146df7571a7cc2" or
            file_hash(folder/"loss.condition")!="35d7b8efd04ce781bc87248d69a8bc5977a0d0e99ec5b10d6743319a2015851e" or
            file_hash(folder/"loss.log")!="f7374354d1fc4f87db7b8e2ced75d31abcaf035df06ef6aec559ae0ffd5edf77" or
            not launch.rstrip().endswith("Broadcast completed: result=0") or
            (path/"result.txt").read_text().splitlines()!=[
                "INSTRUMENTATION_RESULT: failure=java.lang.IllegalStateException: TOCA lost focus",
                "INSTRUMENTATION_RESULT: launch=foreground",f"INSTRUMENTATION_RESULT: pid={pid}",
                "INSTRUMENTATION_RESULT: result=TOCA presentation interrupted","INSTRUMENTATION_CODE: 1"]):
        raise ValueError("unexpected loss result or release")
    target=folder/"rejected-focus-v1.json"
    files=("run.json","timing.log","launch.log","result.txt","sound-display.json","preflight.txt")
    save_audit(target,dict(accepted=False,game=game,series=file_hash(folder/"series.json"),name=path.name,
                           pid=pid,token=token,stock=stock,restoration=file_hash(parent),status=5,
                           condition=file_hash(folder/"loss.condition"),log=file_hash(folder/"loss.log"),
                           sources={k:file_hash(path/k) for k in files},history=late_pause(data["focus_history"],text)))
    print(target,file_hash(target))


def reject_focus(folder,stage,minute):
    """Recheck real interruptions separately from injected acquire failures."""
    if folder.name=="toca-place-20261223-004244": return reject_placement(folder,minute)
    root=folder.parent
    game=minute.game
    serial=folder.name=="toca-entry-20261223-001728"
    osc=folder.name=="toca-split-20261223-003033"
    dtm_verify=folder.name=="toca-split-20261223-015426"
    if game!=("toca3" if osc else "toca2"): raise ValueError("unmatched interruption game")
    if serial:
        failed="run-20261223-002851"
        count=1
        hashes=("0db886ae9fdb9559c852476b0be67a9b049e0b8726c94a916b508c8322a52225",
                "ccc7015a05f13ad1716968301d68e99f85fad32c771be540139f64d03a12b0bf",
                "300689cf015c826eb250c4b09df86a01ad831f7311626c216ed8b9f19bbce47c",
                "15749271313d67781007a682a8a777f58ed2af30b2033a1b14eb30adffc173bb",
                "c9132d79b750d22a64fa18f1c12194777d14b1c4881b777036e95253dff858a4")
    elif osc:
        failed="run-20261223-004101"
        count=2
        hashes=("4c31fdaabf1eb0fd7f4d9046fb13d033881aae1033eee334a992fe9c40a4e01b",
                "9fcc2c38b04061b4677824d3f2ed22aedb8443535d8812387e1e40563dbf96fa",
                "b52dfc46779519be7b60b0e0c1dafa84c0a9d0fbf492db4a6ceb6cb3bce71228",
                "ba3e24e991fd843541d0230513b1fb6e1d23d92a55ddf12d89618a0780a70b0f",
                "7749abce788be1aedd6aaebc022842c907e1246a39a0bbd97258460c178398c3")
    elif dtm_verify:
        failed="run-20261223-021013"
        count=2
        hashes=("5c31f4515178f4320e507a01589837291fd4feec1cec625b822bf8e7be9b0a06",
                "0726056910961cafdaa2110aec978538cca410b724d2765e356f816490bbdce3",
                "d6882cb17250b1fc6f0a78cec6ce89f1a5e72b10b9f44f209beab6da7409f4c0",
                "bc2c465d1206b32282ddc5ec1fd70ab69352f18f64af16f942866190785d56e1",
                "7641ac74364ba88c898f8979543365ca2b77093f5eb45bad333e1419c33fb8d9")
    elif folder.name=="toca-split-20261222-232217":
        failed="run-20261222-235506"
        count=3
        hashes=("3efa8cb8baf9b2b2619390c885e26b49f02587f9dd465e5f730daf81bf1cda68",
                "aff185a29e446529e9707f838b51411bf092aa33f50af0dad4bb780373c6aa62",
                "27d099898746ebb21364459149f6fdc56a9e82b12c07cc6e8f8be7ffdb6aaff9",
                "92d01e89fa677f5f0adafb06dd1bfe7e2e4242240787b1de74f493b1f4845ee3",
                "a29e850c499f231c31487220a90217049231eaab7afe9de534719124addb6d82")
    else: raise ValueError("unrecognized interrupted comparison")
    digest=SPLIT_APKS[game]
    apk=archive(root,game,digest,minute=True)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    parent=apk.parent/("entry-1.log" if serial else "split-3.log" if dtm_verify else "split-2.log")
    series=folder/"series.json"
    state=load(series)
    stock=file_hash(root/f"{game}-vk-arm64.apk")
    if (file_hash(series)!=hashes[0] or file_hash(parent)!=hashes[1] or
            parent.read_text().splitlines().count(f"{game} installed APK and original icon verified {stock}")!=(1 if osc else 3) or
            state["game"]!=game or state["complete"] or state["apk"]!=digest or state["host"]!=minute.source or
            state["geometry"]!=toca_split.clearance(stage,minute) or state["condition"]!=condition_policy(cool_retry=True) or
            (folder/"audit-v1.json").exists() or (folder/"worker-decision-v1.json").exists()):
        raise ValueError("unmatched interrupted worker comparison")
    if osc:
        origin=state["screen_origin"]
        if (origin,state["screens"])!=toca_split.screen_origin(root,root/origin["name"],game):
            raise ValueError("changed World Tour screen origin")
    controls=gates(root,state)
    loss=toca_split.challenge(folder,game,controls,native)
    if state["loss"]!=loss: raise ValueError("changed synthetic surface challenge")
    wrapper=dict(apk=digest,screens=state["screens"],native=native,challenge=loss)
    # The serial process started before the wrapper was persisted by the runner.
    if serial: save_audit(folder/"loss-v1.json",wrapper)
    elif load(folder/"loss-v1.json")!=wrapper: raise ValueError("changed loss receipt")
    shared=dict(tokens={loss["token"]})
    verified={}
    names=[*state["runs"],failed]
    plan=toca_split.PLAN[:count]
    for i,(name,sha,(phase,cell,worker)) in enumerate(zip(names,state["conditions"],plan,strict=True),1):
        sensor=folder/f"trial-{i:02}.condition"
        check_sensor(sensor,362)
        if (file_hash(sensor)!=sha or sensor.with_suffix(".log").read_text().splitlines().count(
                f"{game} {digest} {name}")!=1):
            raise ValueError("unmatched worker trial or conditioning")
        path=root/name
        if i==len(names): break
        result=trial(path,phase,cell,digest,native,controls,shared,380,minute=minute)
        if load(path/"minute-v1.json")!=result: raise ValueError("changed serial control")
        verified[name]=file_hash(path/"minute-v1.json")
    m=load(path/"run.json")
    data=load(path/"sound-display.json")
    launch=(path/"launch.log").read_text()
    text=(path/"timing.log").read_text()
    pid=data["pid"]
    token=data["release"]["token"]
    prior=load(root/(loss["name"] if serial else names[-2])/"run.json")
    if serial: shared["device"]=settings([prior])
    check_preflight((path/"preflight.txt").read_text())
    check_operating_range(m)
    if (tuple(file_hash(path/k) for k in ("run.json","timing.log","launch.log"))!=hashes[2:] or
            any(m[k]!=prior[k] for k in ("apk","game","variant","surface","route","route_id","inputs")) or
            m["audio"]!=(cell==3) or m.get("joint_vu",False)!=osc or
            m["command"]!=trial_command(controls[2],max(minute.host),0 if serial else controls[0],True,cell,False,token,worker=worker) or
            m["sound"]!=dict(mode=cell,detail=False,preflight=file_hash(path/"preflight.txt"),
                             display_sha256=file_hash(path/"sound-display.json")) or
            file_hash(path/"rig-input.txt")!=MINUTE_TAPES[game] or token in shared["tokens"] or
            data["release"]["after"]!=m["after"] or data["requested_pid"]!=pid or data["activity"]!=list(ACTIVITY) or
            data["errors"] or data["marks"] or data["launch"]!="foreground" or settings([m,data["snapshots"]])!=shared["device"] or
            launch.splitlines()[0]!=data["observer"] or not data["observer"].endswith("observer-"+token) or
            [s for _,s in launch_lines(launch,pid)]!=["Motegi waiting "+token,*ACTIVITY,f"Motegi ready {cell} 2 foreground",
                                                      "Motegi focus false","Motegi drained "+token] or
            launch.splitlines()[-1]!="Broadcast completed: result=0" or
            any((path/k).exists() for k in ("minute-v1.json","crash-buffer-v1.json","rig-fields.txt","toca-sound.txt")) or
            (path/"result.txt").read_text().splitlines()!=[
                "INSTRUMENTATION_RESULT: failure=java.lang.IllegalStateException: TOCA lost focus",
                "INSTRUMENTATION_RESULT: launch=foreground",f"INSTRUMENTATION_RESULT: pid={pid}",
                "INSTRUMENTATION_RESULT: result=TOCA presentation interrupted","INSTRUMENTATION_CODE: 1"]):
        raise ValueError("invalid focus interruption")
    producer=focus_drain(text,pid,token,worker)
    files=("run.json","timing.log","launch.log","result.txt","sound-display.json","preflight.txt")
    target=folder/"rejected-focus-v1.json"
    if serial:
        markers=list(map(int,re.findall(r"render field=(\d+) ",text)))
        if markers!=list(range(8100,8501,100)): raise ValueError("changed lead-in")
        interrupted=dict(stock=stock,restoration=file_hash(parent),oracle=name,last_render_marker=markers[-1],
                         history=pause_order(data["focus_history"],text))
    elif osc or dtm_verify:
        checkpoint,first,_,_=minute.window
        end,passes=(6000,202) if osc else (9600,102)
        markers=list(map(int,re.findall(r"render field=(\d+) ",text)))
        counts=[tuple(map(int,m)) for m in re.findall(
            rf"\s{pid}\s+{producer} I PS2Pilot: sound field=(\d+) xruns=(\d+) delta=(-?\d+)$",text,re.M)]
        prefix=report(text.splitlines(),first,end,blocks=True)
        if (markers!=list(range(checkpoint+100,end+1,100)) or prefix["pass_blocks"]!=[passes]*((end-first)//100) or
                [r[0] for r in counts]!=[checkpoint+1,*markers] or counts[0][1:]!=(0,-1) or
                any(b[1]-a[1]!=b[2] or b[2]<0 for a,b in zip(counts,counts[1:]))):
            raise ValueError("incomplete serial verification prefix")
        interrupted=dict(verify=name,diagnostic_prefix=prefix,prefix_xruns=counts[-1][1]-counts[(first-checkpoint)//100][1],
                         stock=stock,restoration=file_hash(parent),history=pause_order(data["focus_history"],text))
    else:
        interrupted=dict(diagnostic_prefix=report(text.splitlines(),8700,9700),stock=stock,restoration=file_hash(parent))
    save_audit(target,dict(accepted=False,game=game,series=file_hash(series),verified=verified,
                           challenge=file_hash(folder/"loss-v1.json"),**(dict(worker=name) if worker else {}),
                           pid=pid,producer=producer,sources={k:file_hash(path/k) for k in files},**interrupted))
    print(target,file_hash(target))


def reject_start(folder,minute):
    """A changed launch snapshot can invalidate a conditioned oracle before instrumentation."""
    root=folder.parent
    game=minute.game
    if game!="toca2" or folder.name!="toca-place-20261223-014358":
        raise ValueError("unrecognized pre-launch range change")
    digest=PLACE_APKS[game]
    apk=archive(root,game,digest,minute=True)
    parent=apk.parent/"place-2.log"
    stock=file_hash(root/"toca2-vk-arm64.apk")
    state=load(folder/"series.json")
    sensor=folder/"trial-01.condition"
    log=sensor.with_suffix(".log")
    path=root/"run-20261223-015216"
    check_sensor(sensor,362)
    if (file_hash(folder/"series.json")!="14a2581a88b02321ddfa71d90e96dceb50916373df17ec2a4d93607828ab1f42" or
            file_hash(parent)!="e9dee194cee8ab2601db0483e5a87f9fa0a3945c2cd39022ea4120cf2a8d8f70" or
            file_hash(path/"run.json")!="828d2362a4c7016753f420fd02ff25cba397e233f51277d116d02031cb305b71" or
            state["game"]!=game or state["apk"]!=digest or state["host"]!=minute.source or state["runs"] or
            state["complete"] or state["condition"]!=condition_policy(cool_retry=True) or
            state["conditions"]!=[file_hash(sensor)] or state["placement"]!=["auto","7"] or
            set(folder.glob("trial-*"))!={sensor,log} or (folder/"audit-v1.json").exists() or
            (folder/"placement-decision-v1.json").exists() or
            parent.read_text().splitlines().count(f"{game} installed APK and original icon verified {stock}")!=3 or
            log.read_text().splitlines()[0]!=f"{game} {digest} {path.name}" or
            log.read_text().splitlines()[-1]!="ValueError: TOCA operating range changed after conditioning"):
        raise ValueError("different pre-launch failure or restoration")
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    controls=gates(root,state)
    loss=toca_split.challenge(folder,game,controls,native,place=True)
    if (state["loss"]!=loss or load(folder/"loss-v1.json")!=
            dict(apk=digest,screens=state["screens"],native=native,challenge=loss)):
        raise ValueError("unmatched acquisition challenge")
    m=load(path/"run.json")
    prior=load(root/loss["name"]/"run.json")
    token=m["command"][m["command"].index("motegiLaunch")+1]
    check_preflight((path/"preflight.txt").read_text())
    before=m["before"]
    if (any(m[k]!=prior[k] for k in ("apk","game","variant","surface","audio","route","route_id","inputs")) or
            token==loss["token"] or m["command"]!=trial_command(controls[2],max(minute.host),0,True,2,False,token,core="auto") or
            m["sound"]!=dict(mode=2,detail=False,preflight=file_hash(path/"preflight.txt")) or
            file_hash(path/"rig-input.txt")!=MINUTE_TAPES[game] or "after" in m or
            {p.name for p in path.iterdir()}!={"run.json","rig-input.txt","preflight.txt"} or
            before["policy7_max_khz"]!="2841600" or before["wakefulness"]!="Awake"):
        raise ValueError("unexpected pre-launch oracle or device state")
    try:
        check_operating_range(dict(before=before,after=before))
    except ValueError as exc:
        if str(exc)!="TOCA operating range changed after conditioning": raise
    else:
        raise ValueError("the saved pre-launch snapshot passed")
    target=folder/"rejected-range-v1.json"
    save_audit(target,dict(accepted=False,game=game,series=file_hash(folder/"series.json"),name=path.name,
                           challenge=file_hash(folder/"loss-v1.json"),started=False,stock=stock,restoration=file_hash(parent),
                           condition=file_hash(sensor),trial=file_hash(log),manifest=file_hash(path/"run.json"),before=before))
    print(target,file_hash(target))


def reject_timeout(folder,stage,minute):
    """Reconstruct the successful observer round trip and the missing launch request separately."""
    root=folder.parent
    game=minute.game
    if game!="toca2" or folder.name!="toca-unpack-20261223-021152":
        raise ValueError("unrecognized launch timeout")
    digest=UNPACK_APKS[game]
    apk=archive(root,game,digest,minute=True)
    parent=apk.parent/"unpack-1.log"
    stock=file_hash(root/"toca2-vk-arm64.apk")
    state=load(folder/"series.json")
    names=[*state["runs"],"run-20261223-024128"]
    if (file_hash(folder/"series.json")!="42591583b41ac42e6dbaa6e648f36aad5f3e2f47938f0f5f22743448b5782e9b" or
            file_hash(parent)!="8ab285a7857853355a1f51824013e9d1e677ea7c51149f12a5dc7b0e72829edd" or
            parent.read_text().splitlines().count(f"{game} installed APK and original icon verified {stock}")!=3 or
            state["game"]!=game or state["apk"]!=digest or state["complete"] or state["host"]!=minute.source or
            state["unpack"]!=toca_split.unpack_clearance(stage,minute) or len(set(names))!=len(names) or
            state["condition"]!=condition_policy(cool_retry=True) or
            {p.name for p in folder.glob("trial-*")}!={f"trial-{i:02}.{ext}" for i in range(1,10)
                                                        for ext in ("condition","log")} or
            any((folder/k).exists() for k in ("audit-v1.json","unpack-decision-v1.json"))):
        raise ValueError("changed UNPACK series or restoration")
    controls=gates(root,state)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    loss=toca_split.challenge(folder,game,controls,native,unpack=True)
    if (state["loss"]!=loss or loss["name"] in names or load(folder/"loss-v1.json")!=
            dict(apk=digest,screens=state["screens"],native=native,challenge=loss)):
        raise ValueError("unmatched acquisition challenge")
    shared=dict(tokens={loss["token"]})
    verified={}
    for i,(name,sha,(phase,cell,fast)) in enumerate(zip(names,state["conditions"],toca_split.PLACE_PLAN[:9],strict=True),1):
        sensor=folder/f"trial-{i:02}.condition"
        log=sensor.with_suffix(".log")
        check_sensor(sensor,362)
        if file_hash(sensor)!=sha or log.read_text().splitlines().count(f"{game} {digest} {name}")!=1:
            raise ValueError("unmatched UNPACK launch or conditioning")
        path=root/name
        if i==9: break
        result=trial(path,phase,cell,digest,native,controls,shared,380,minute=minute,unpack=fast)
        if load(path/"minute-v1.json")!=result: raise ValueError("changed UNPACK control")
        verified[name]=file_hash(path/"minute-v1.json")
    m=load(path/"run.json")
    prior=load(root/names[-2]/"run.json")
    data=load(path/"sound-display.json")
    token=m["command"][m["command"].index("motegiLaunch")+1]
    check_preflight((path/"preflight.txt").read_text())
    check_operating_range(dict(m,after=m["before"]),380)
    files=("run.json","sound-display.json","launch.log","timing.log","rig-input.txt","preflight.txt","result.txt")
    if (file_hash(path/"run.json")!="8f7922071346c4eb896a7c8ee7cd7033a6fa3043e60efa3ba0ce30ada63bcde9" or
            file_hash(log)!="3291b5b096f882713632baa4acf3aa2f52253ae59c02a3113e7a90b038089a10" or
            any(m[k]!=prior[k] for k in ("audio","game","variant","surface","route","route_id","inputs","apk")) or
            set(p.name for p in path.iterdir())!=set(files) or "after" in m or token in shared["tokens"] or
            m["command"]!=trial_command(controls[2],max(minute.host),43,False,3,False,token,unpack=False) or
            m["sound"]!=dict(mode=3,detail=False,preflight=file_hash(path/"preflight.txt"),
                             display_sha256=file_hash(path/"sound-display.json")) or
            file_hash(path/"rig-input.txt")!=MINUTE_TAPES[game] or (path/"timing.log").stat().st_size or
            data!=dict(observer=data["observer"],marks=[],snapshots={},errors=[],launch="foreground") or
            (path/"launch.log").read_text().splitlines()!=[data["observer"]] or
            not data["observer"].endswith(" I PS2Pilot: observer-"+token) or
            (path/"result.txt").read_text().splitlines()!=[
                "INSTRUMENTATION_RESULT: failure=java.lang.IllegalStateException: Motegi launch, focus or 640x480 surface timed out",
                "INSTRUMENTATION_RESULT: pid=9672","INSTRUMENTATION_CODE: 1"]):
        raise ValueError("unmatched observer or launch timeout")
    target=folder/"rejected-timeout-v1.json"
    save_audit(target,dict(accepted=False,game=game,series=file_hash(folder/"series.json"),verified=verified,
                           challenge=file_hash(folder/"loss-v1.json"),stock=stock,restoration=file_hash(parent),
                           name=name,pid=9672,observer=data["observer"],request_seen=False,trial=file_hash(log),
                           sources={k:file_hash(path/k) for k in files}))
    print(target,file_hash(target))


GUARDED={
    "toca-normal-20261223-084453":("toca3","normal",12,13,1928,18862,
        "a82280f4fa2de0aed8fc46bdf4b6740494aa014ac8b89ea93d000bfcb4685d19",
        "8672df0b1d4208e35588cabc09090b2440df840d2cc895dd04bac75223d501f5"),
    "toca-origins-20261223-092119":("toca2","origins",1,1,1937,10931,
        "9468cc33c6e0e88a25c8552eb03aca5f02f282d6bc2bac2ccd4a78f54c553eb7",
        "f2cd47465ff8a6c71954deb69b52cf18d83c74132d402b4bb5c00033bfed12f1"),
    "toca-origins-20261223-093221":("toca3","origins",0,0,1069,10795,
        "587d73fc45733466f8e7b43c97fddc3980c1fff87ce03180b6e515ac776a7f77",
        "9b7ea9fda727f147533a2cbd687ef56a7f976cb7f105a01ff8a8607d1bbe2407"),
}


def reject_guard(folder,stage,minute):
    """Validate all completed trials before the host declined the next launch."""
    from sound_audit import NORMAL_APKS
    from toca_normal_device import clearance
    import toca_origins
    game,variant,done,sensors,free,commit,series_hash,runner_hash=GUARDED[folder.name]
    if minute.game!=game or free>=2048 and commit>=8192 or sensors not in (done,done+1):
        raise ValueError("unrecognized guarded launch")
    root=folder.parent
    diagnostic=variant=="origins"
    digest=(toca_origins.APKS if diagnostic else NORMAL_APKS)[game]
    apk=archive(root,game,digest,minute=True)
    runner=apk.parent/f"{variant}-1.log"
    series=folder/"series.json"
    state=load(series)
    stock=file_hash(root/f"{game}-vk-arm64.apk")
    restored=f"{game} installed APK and original icon verified {stock}"
    lines=runner.read_text().splitlines()
    markers=[line.split()[0] for line in lines if re.match(r"^run-\d{8}-\d{6} (oracle|verify|profile|aa|paired) ",line)]
    expected={f"trial-{i:02}.log" for i in range(1,done+1)}
    expected.update(f"trial-{i:02}.condition" for i in range(1,sensors+1))
    memory=dict(physical_mib=free,commit_mib=commit)
    road_only=folder.name=="toca-origins-20261223-093221"
    last="Restored and verified run-20261221-064220" if road_only else restored
    if (file_hash(series)!=series_hash or file_hash(runner)!=runner_hash or
            lines[0]!=str(folder) or lines.count(restored)!=(1 if road_only else 3) or
            lines[lines.index("Traceback (most recent call last):")-1]!=last or
            lines[-1]!=f"RuntimeError: insufficient host memory for a new phone trial: {memory}" or
            state["game"]!=game or state["apk"]!=digest or state["complete"] is not False or
            state["host"]!=minute.source or state[variant]!=(toca_origins.MAPS[game] if diagnostic else clearance(stage,minute)) or
            state["condition"]!=condition_policy(cool_retry=True) or state["runs"]!=markers or len(set(markers))!=done or
            len(markers)!=done or len(state["conditions"])!=sensors or
            {p.name for p in folder.glob("trial-*")}!=expected or
            (folder/"audit-v1.json").exists() or any(folder.glob("*-decision-*.json"))):
        raise ValueError("unmatched guard, series or stock restoration")
    if diagnostic: toca_origins.module(apk,digest,state[variant])
    target=folder/"rejected-guard-v1.json"
    if road_only:
        from sound_series import screen_audit,verify_gate
        screen,=state["screens"]
        path=root/screen
        source=file_hash(path/"series.json")
        if (screen!="ordered-gs-20261223-093327" or "loss" in state or any(folder.glob("loss*")) or
                source!="560b0dfb3f38428dfa02426362d3bd56d42b2f53eb5894159b145e457f5dda8a" or
                lines.index(restored)>=lines.index(last) or lines.count(last)!=1 or
                "verify(refs[-1])" not in [line.strip() for line in lines]):
            raise ValueError("unmatched road-only interruption")
        screen_audit(path)
        verify_gate(root,path,digest,47,game,road_marking=True)
        proof=dict(accepted=False,game=game,apk=digest,series=series_hash,stock=stock,reason="memory",
                   road=source,restoration=runner_hash,error=lines[-1],refused_screen=2,started=False,results=[])
        save_audit(target,proof)
        print(target,file_hash(target))
        return proof
    controls=gates(root,state)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    loss=toca_split.challenge(folder,game,controls,native,**{variant:True})
    if (state["loss"]!=loss or load(folder/"loss-v1.json")!=
            dict(apk=digest,screens=state["screens"],native=native,challenge=loss)):
        raise ValueError("changed guarded loss challenge")
    shared=dict(tokens={loss["token"]})
    results=[]
    for i,sha in enumerate(state["conditions"],1):
        sensor=folder/f"trial-{i:02}.condition"
        check_sensor(sensor,362)
        if file_hash(sensor)!=sha: raise ValueError("changed conditioning")
        if i>done: break
        phase,cell,fast=toca_split.PLACE_PLAN[i-1]
        name=markers[i-1]
        if sensor.with_suffix(".log").read_text().splitlines().count(f"{game} {digest} {name}")!=1:
            raise ValueError("different guarded launch")
        result=trial(root/name,phase,cell,digest,native,controls,shared,380,minute=minute,leaf=None if diagnostic else fast)
        if load(root/name/"minute-v1.json")!=result: raise ValueError("changed guarded trial")
        results.append(result)
    proof=dict(accepted=False,game=game,apk=digest,series=file_hash(series),stock=stock,reason="memory",
               challenge=file_hash(folder/"loss-v1.json"),restoration=file_hash(runner),error=lines[-1],
               refused_trial=done+1,started=False,condition=sha if sensors>done else None,results=results)
    if not diagnostic:
        proof["noise_pct"]=paired_noise([r["metrics"]["wall_ms"] for r in results[5:11]],True)
        if not proof["noise_pct"]<5: raise ValueError("unexpected A/A noise")
    save_audit(target,proof)
    print(target,file_hash(target),proof.get("noise_pct"))
    return proof


def reject_memory(folder,stage,minute):
    """Rebuild the nine World Tour trials before the host ran out of commit."""
    if folder.name in GUARDED: return reject_guard(folder,stage,minute)
    from sound_audit import HINT_APKS
    from toca_hint_device import clearance
    game=minute.game
    if (game,folder.name)!=("toca3","toca-hint-20261223-072016"):
        raise ValueError("unknown memory interruption")
    root=folder.parent
    digest=HINT_APKS[game]
    apk=archive(root,game,digest,minute=True)
    runner=apk.parent/"hint-1.log"
    recovery=folder/"recovery-v1.log"
    failed=folder/"trial-10.log"
    path=root/"run-20261223-075212"
    series=folder/"series.json"
    state=load(series)
    stock=file_hash(root/"toca3-vk-arm64.apk")
    restored=f"{game} installed APK and original icon verified {stock}"
    lines=runner.read_text().splitlines()
    error="MemoryError: Unable to allocate output buffer."
    if (file_hash(series)!="42b80fe82498d08be2155d95d3aa32b566a5fdf5c2b26d065728ef3cc5fb966a" or
            file_hash(runner)!="1ca1b23ccbf9c9251716028b8c226edc4bdb7e673f8dfed91fbc3358ff986288" or
            file_hash(recovery)!="c4643478c1687cd86990def0f299cba8dc3138ad4a5b8621cebeaed73ed884e7" or
            file_hash(failed)!="00fff97bd8b238b357e5d5a953ac31eb9efd024082c91c0220b51f5b7a2f7133" or
            lines.count(restored)!=2 or not lines[-1].endswith("returned non-zero exit status 3221225773.") or
            "'install', '-r'" not in lines[-1] or "toca3-vk-arm64.apk" not in lines[-1] or
            recovery.read_text().splitlines()[1:5]!=["series "+file_hash(series),"runner "+file_hash(runner),
                                                     "before "+digest,restored] or
            failed.read_text().splitlines()[-1]!=error or "in build_inputs" not in failed.read_text() or
            {p.name for p in path.iterdir()}!={"preflight.txt","rig-input.txt"} or
            file_hash(path/"rig-input.txt")!=MINUTE_TAPES[game] or
            file_hash(path/"preflight.txt")!="7220c97f9dcb268bb313fd0d608fb473a52d43aea5d51d7788666158130437c3" or
            state["game"]!=game or state["apk"]!=digest or state["complete"] is not False or
            state["host"]!=minute.source or state["hint"]!=clearance(stage,minute) or
            state["condition"]!=condition_policy(cool_retry=True) or len(set(state["runs"]))!=9 or
            {p.name for p in folder.glob("trial-*")}!={f"trial-{i:02}.{ext}" for i in range(1,11)
                                                        for ext in ("condition","log")} or
            (folder/"audit-v1.json").exists() or any(folder.glob("*-decision-*.json"))):
        raise ValueError("changed pre-launch failure or later stock recovery")
    check_preflight((path/"preflight.txt").read_text())
    controls=gates(root,state)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    loss=toca_split.challenge(folder,game,controls,native,hint=True)
    if (state["loss"]!=loss or load(folder/"loss-v1.json")!=
            dict(apk=digest,screens=state["screens"],native=native,challenge=loss)):
        raise ValueError("changed producer hint loss control")
    shared=dict(tokens={loss["token"]})
    results=[]
    names=[*state["runs"],path.name]
    for i,(name,sha,(phase,cell,fast)) in enumerate(zip(names,state["conditions"],toca_split.PLACE_PLAN[:10],strict=True),1):
        sensor=folder/f"trial-{i:02}.condition"
        check_sensor(sensor,362)
        if (file_hash(sensor)!=sha or sensor.with_suffix(".log").read_text().splitlines().count(
                f"{game} {digest} {name}")!=1):
            raise ValueError("different hint trial or conditioning")
        if i==10: break
        result=trial(root/name,phase,cell,digest,native,controls,shared,380,minute=minute,hint=fast)
        if load(root/name/"minute-v1.json")!=result: raise ValueError("changed hint prefix")
        results.append(result)
    proof=dict(accepted=False,game=game,apk=digest,series=file_hash(series),stock=stock,
               challenge=file_hash(folder/"loss-v1.json"),runner=file_hash(runner),restoration=file_hash(recovery),
               results=results,trial=file_hash(failed),name=path.name,phase=phase,instrumented=False,error=error,
               restoration_exit=3221225773,sources={p.name:file_hash(p) for p in sorted(path.iterdir())})
    target=folder/"rejected-memory-v1.json"
    save_audit(target,proof)
    print(target,file_hash(target))
    return proof


def reject_runner(folder,stage,minute):
    """Recheck only the evidence completed before each launcher's exception."""
    from toca_group_device import clearance
    from sound_audit import GROUP_APKS
    root=folder.parent
    game=minute.game
    if (game,folder.name) not in (("toca2","toca-group-20261223-060831"),("toca3","toca-group-20261223-062627")):
        raise ValueError("unknown runner interruption")
    digest=GROUP_APKS[game]
    apk=archive(root,game,digest,minute=True)
    parent=apk.parent/"group-1.log"
    stock=file_hash(root/f"{game}-vk-arm64.apk")
    restored=f"{game} installed APK and original icon verified {stock}"
    lines=parent.read_text().splitlines()
    state=load(folder/"series.json")
    if game=="toca3":
        why="ValueError: unmatched producer challenge"
        if (file_hash(folder/"series.json")!="8cb6af6ae70206956fa3b2e4a858543f9cac546e7223d0f856904a9221c8bef3" or
                file_hash(parent)!="ed63163cef0834c4dbc51008d25e3dc9e9ded9d8a423c20db745e70093dc1f84" or
                lines[-1]!=why or lines.count(restored)!=3 or lines.count("Restored and verified run-20261221-064220")!=1 or
                lines[lines.index("Traceback (most recent call last):")-1]!=restored or
                state["game"]!=game or state["apk"]!=digest or state["complete"] or state["host"]!=minute.source or
                state["group"]!=clearance(stage,minute) or state["condition"]!=condition_policy(cool_retry=True) or
                state["runs"] or state["conditions"] or "loss" in state or any(folder.glob("trial-*")) or
                any((folder/f).exists() for f in ("audit-v1.json","loss-v1.json","group-decision-v1.json"))):
            raise ValueError("changed World Tour challenge interruption")
        controls=gates(root,state)
        native=build_inputs(apk,game,None)["libpilot_sha256"]
        loss=toca_split.challenge(folder,game,controls,native,group=True)
        if (loss["name"]!="run-20261223-063553" or loss["pid"]!=1872 or
                loss["sources"]["run.json"]!="a1a61eec91562d0fa03eb534dc1e2f740e6c56ccdd0fe74e8902b3f95a636f35" or
                loss["log"]!="b423038d9534d7af4ed2bf21a1b7de9a017428d2dd33486057a42ca6c387d6be"):
            raise ValueError("different World Tour loss control")
        proof=dict(accepted=False,game=game,apk=digest,series=file_hash(folder/"series.json"),
                   challenge=loss,stock=stock,restoration=file_hash(parent),results=[],error=why,
                   phase="challenge",instrumented=True)
        target=folder/"rejected-runner-v1.json"
        save_audit(target,proof)
        print(target,file_hash(target))
        return proof
    failed=folder/"trial-06.log"
    why="NameError: name 'sound_audit' is not defined"
    if (file_hash(folder/"series.json")!="307629f1feabe7d49feb917ca52b731fee7ae2a93eabe7828c86b923586dac10" or
            file_hash(parent)!="5b015143f0d585db6faeb6178e775671ec36dcd2721be330a832bf49605986e7" or
            file_hash(failed)!="1231ee8a62d8b8aa8bcc745de4028630bf894dbec9b8bc631a2a572ba87eecc0" or
            failed.read_text().splitlines()[-1]!=why or lines.count(restored)!=3 or
            lines[lines.index("Traceback (most recent call last):")-1]!=restored or
            not lines[-1].endswith("'--toca-group', '0', '--toca-minute']' returned non-zero exit status 1.") or
            state["game"]!=game or state["apk"]!=digest or state["complete"] or state["host"]!=minute.source or
            state["group"]!=clearance(stage,minute) or state["condition"]!=condition_policy(cool_retry=True) or
            len(state["runs"])!=5 or len(state["conditions"])!=6 or
            {p.name for p in folder.glob("trial-*")}!={f"trial-{i:02}.{ext}" for i in range(1,7)
                                                        for ext in ("condition","log")} or
            (folder/"audit-v1.json").exists() or any(folder.glob("*-decision-*.json"))):
        raise ValueError("changed group interruption or restoration")
    controls=gates(root,state)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    loss=toca_split.challenge(folder,game,controls,native,group=True)
    if state["loss"]!=loss or load(folder/"loss-v1.json")!=dict(apk=digest,screens=state["screens"],native=native,challenge=loss):
        raise ValueError("changed acquisition challenge")
    shared=dict(tokens={loss["token"]})
    verified=[]
    for i,sha in enumerate(state["conditions"],1):
        sensor=folder/f"trial-{i:02}.condition"
        check_sensor(sensor,362)
        if file_hash(sensor)!=sha: raise ValueError("unmatched group conditioning")
        if i==6: break
        name=state["runs"][i-1]
        if sensor.with_suffix(".log").read_text().splitlines().count(f"{game} {digest} {name}")!=1:
            raise ValueError("different group launch")
        phase,cell,fast=toca_split.PLACE_PLAN[i-1]
        result=trial(root/name,phase,cell,digest,native,controls,shared,380,minute=minute,group=fast)
        if load(root/name/"minute-v1.json")!=result: raise ValueError("changed serial ring trial")
        verified.append(result)
    proof=dict(accepted=False,game=game,apk=digest,series=file_hash(folder/"series.json"),
               challenge=file_hash(folder/"loss-v1.json"),stock=stock,restoration=file_hash(parent),
               results=verified,trial=file_hash(failed),error=why,phase="aa",instrumented=False)
    target=folder/"rejected-runner-v1.json"
    save_audit(target,proof)
    print(target,file_hash(target))
    return proof


def reject_affinity(folder,minute):
    """Rebuild the three default-arm trials before the first failed core-7 verification."""
    root=folder.parent
    game=minute.game
    if game!="toca2" or folder.name!="toca-place-20261223-055003": raise ValueError("unknown affinity failure")
    digest=PLACE_APKS[game]
    apk=archive(root,game,digest,minute=True)
    parent=apk.parent/"place-3.log"
    stock=file_hash(root/"toca2-vk-arm64.apk")
    state=load(folder/"series.json")
    restored=f"{game} installed APK and original icon verified {stock}"
    lines=parent.read_text().splitlines()
    if (file_hash(folder/"series.json")!="b24b9ef0b6b311c455d77bb357fb17a7cc08568baa964971d0642192450d4121" or
            file_hash(parent)!="84938dfe044bf62c941db16b6d8edb50fa7ace772874cfb35122f22553a4a8a2" or
            lines.count(restored)!=3 or lines[-1]!=restored or state["game"]!=game or state["apk"]!=digest or
            state["placement"]!=["auto","7"] or state["complete"] or state["host"]!=minute.source or
            state["condition"]!=condition_policy(cool_retry=True) or len(state["runs"])!=3 or
            {p.name for p in folder.glob("trial-*")}!={f"trial-{i:02}.{ext}" for i in range(1,5)
                                                        for ext in ("condition","log")} or
            any((folder/k).exists() for k in ("audit-v1.json","placement-decision-v1.json"))):
        raise ValueError("changed placement trial or stock restoration")
    controls=gates(root,state)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    loss=toca_split.challenge(folder,game,controls,native,place=True)
    if state["loss"]!=loss or load(folder/"loss-v1.json")!=dict(apk=digest,screens=state["screens"],native=native,challenge=loss):
        raise ValueError("changed placement loss control")
    shared=dict(tokens={loss["token"]})
    verified={}
    names=[*state["runs"],"run-20261223-060613"]
    for i,(name,sha,(phase,cell,prime)) in enumerate(zip(names,state["conditions"],toca_split.PLACE_PLAN[:4],strict=True),1):
        sensor=folder/f"trial-{i:02}.condition"
        log=sensor.with_suffix(".log")
        check_sensor(sensor,362)
        if file_hash(sensor)!=sha or log.read_text().splitlines().count(f"{game} {digest} {name}")!=1:
            raise ValueError("unmatched placement launch")
        path=root/name
        if prime: break
        row=trial(path,phase,cell,digest,native,controls,shared,380,minute=minute,core="auto")
        if load(path/"minute-v1.json")!=row: raise ValueError("changed default placement")
        verified[name]=file_hash(path/"minute-v1.json")
    m=load(path/"run.json")
    prior=load(root/names[1]/"run.json")
    data=load(path/"sound-display.json")
    pid,token=data["pid"],data["release"]["token"]
    files=("run.json","timing.log","launch.log","result.txt","sound-display.json","preflight.txt","rig-input.txt")
    check_preflight((path/"preflight.txt").read_text())
    check_activity(path,data,3,callbacks=2**63)
    check_operating_range(m,380)
    error="Invalid TOCA producer placement"
    result=(path/"result.txt").read_text().splitlines()
    if (file_hash(path/"run.json")!="d20c37691ab8425e1d4fcde7b1cfea98d309254835c7fb145b26c765aac1aa4b" or
            file_hash(log)!="78cda38b6216503dcc3709c8229451b03dadad07f127ad062d4e96dc1d303a17" or
            file_hash(path/"timing.log")!="952bbe77c2623dab95fbcc955f93ec34b02b991fe9ce00074f0f209463d033e1" or
            any(m[k]!=prior[k] for k in ("apk","game","variant","surface","audio","route","route_id","inputs")) or
            m["command"]!=trial_command(controls[2],max(minute.host),43,True,3,False,token,core="7") or
            m["sound"]!=dict(mode=3,detail=False,preflight=file_hash(path/"preflight.txt"),
                             display_sha256=file_hash(path/"sound-display.json")) or
            file_hash(path/"rig-input.txt")!=MINUTE_TAPES[game] or set(p.name for p in path.iterdir())!=set(files) or
            data["release"]["after"]!=m["after"] or token in shared["tokens"] or pid!=21524 or data["requested_pid"]!=pid or
            data["errors"] or data["marks"] or data["launch"]!="foreground" or settings([m,data["snapshots"]])!=shared["device"] or
            data["activity"]!=list(ACTIVITY) or result[-1:]!=["INSTRUMENTATION_CODE: 1"] or len(result)!=7 or
            any(result.count("INSTRUMENTATION_RESULT: "+v)!=1 for v in
                ("launch=foreground",f"motegiRelease={token}",f"pid={pid}","presented=0","result="+error))):
        raise ValueError("unmatched core-7 verification")
    text=(path/"timing.log").read_text()
    prefix=rf"\s{pid}\s+21545 I PS2Pilot: "
    counts=[tuple(map(int,m)) for m in re.findall(prefix+r"sound field=(\d+) xruns=(\d+) delta=(-?\d+)",text)]
    timing=report(text.splitlines(),8700,11700)
    if ([f for f,_,_ in counts]!=[8001,*range(8100,11701,100)] or
            any(n-a!=delta or delta<0 for (_,a,_),(_,n,delta) in zip(counts,counts[1:])) or
            re.findall(prefix+r"halt (.+)",text)!=[error] or re.findall(prefix+r"Motegi drained (.+)",text)!=[token] or
            timing["compute_passes"]!=3060 or timing["vu1_interpreted"]!=12):
        raise ValueError("incomplete failed placement trace")
    target=folder/"rejected-affinity-v1.json"
    save_audit(target,dict(accepted=False,game=game,series=file_hash(folder/"series.json"),verified=verified,
                           challenge=file_hash(folder/"loss-v1.json"),stock=stock,restoration=file_hash(parent),
                           name=name,pid=pid,trial=file_hash(log),sources={k:file_hash(path/k) for k in files},
                           error=error,requested_core=7,observed_core=None,diagnostic_verify=timing,
                           logcat_race_xruns=counts[-1][1]-dict((f,n) for f,n,_ in counts)[8700]))
    print(target,file_hash(target))


def noise(folder,apk,game,verified):
    """Only called after reconstructing the challenge and all eleven pre-pair trials."""
    aa=verified["results"][5:]
    times=[r["metrics"]["wall_ms"] for r in aa]
    n=paired_noise(times,True)
    if not n>=5 or any(r["phase"]!="aa" or r["cell"]!=3 for r in aa):
        raise ValueError("wrong serial A/A verdict")
    stock=file_hash(folder.parent/f"{game}-vk-arm64.apk")
    restored=f"{game} installed APK and original icon verified {stock}"
    kind=folder.name.split("-")[1]
    parent,=[p for p in apk.parent.glob(kind+"-*.log")
             if p.read_text(errors="replace").splitlines()[:1]==[str(folder)]]
    lines=parent.read_text(errors="replace").splitlines()
    markers=[(i,line.split()[0]) for i,line in enumerate(lines) if re.match(r"^run-\d{8}-\d{6} aa ",line)]
    if ([name for _,name in markers]!=[r["name"] for r in aa] or lines.count(restored)!=3 or
            lines[markers[-1][0]+1:].count(restored)!=1 or
            any(" paired " in line and line.startswith("run-") for line in lines)):
        raise ValueError("unmatched A/A launch record or stock restoration")
    target=folder/"rejected-noise-v1.json"
    proof=dict(accepted=False,game=game,reason="noise",apk=file_hash(apk),challenge=file_hash(folder/"loss-v1.json"),
               stock=stock,restoration=file_hash(parent),aa_ms=times,noise_pct=n,**verified)
    save_audit(target,proof)
    print(target,file_hash(target),n,flush=True)
    return proof


def reject(folder,stage,reason,minute):
    if reason=="memory": return reject_memory(folder,stage,minute)
    if reason=="runner": return reject_runner(folder,stage,minute)
    if reason=="affinity": return reject_affinity(folder,minute)
    if reason=="timeout": return reject_timeout(folder,stage,minute)
    if reason=="range": return reject_start(folder,minute)
    if reason=="focus": return reject_focus(folder,stage,minute)
    if reason=="profile": return reject_profile(folder,minute)
    game,series,stamp,logname,series_sha,run_sha,log_sha=ORACLES[reason]
    root=folder.parent
    digest=MINUTE_APKS[game]
    apk=archive(root,game,digest,minute=True)
    native=build_inputs(apk,game,None)["libpilot_sha256"]
    name="run-20261222-"+stamp
    path=root/name
    state=load(folder/"series.json")
    sensor=folder/"trial-01.condition"
    check_sensor(sensor,362)
    parent=apk.parent/logname
    stock=file_hash(root/f"{game}-vk-arm64.apk")
    trial=folder/"trial-01.log"
    aborted=reason=="native"
    if (folder.name!="toca-minute-20261222-"+series or file_hash(folder/"series.json")!=series_sha or
            state["game"]!=game or state["complete"] or state["apk"]!=digest or state["host"]!=minute.source or
            state["runs"]!=([] if aborted else [name]) or state["conditions"]!=[file_hash(sensor)] or
            state["condition"]!=condition_policy(cool_retry=True) or file_hash(path/"run.json")!=run_sha or
            file_hash(parent)!=log_sha or parent.read_text().splitlines().count(
                f"{game} installed APK and original icon verified {stock}")!=3 or
            trial.read_text().splitlines().count(f"{game} {digest} {name}")!=1 or
            (path/"minute-v1.json").exists() or (folder/"audit-v1.json").exists()):
        raise ValueError("unmatched interrupted series or restoration")
    _,ref,live,base=gates(root,state)
    m=load(path/"run.json")
    data=load(path/"sound-display.json")
    pid=data["pid"]
    token=m["command"][m["command"].index("motegiLaunch")+1]
    launch=(path/"launch.log").read_text()
    events=[label for _,label in launch_lines(launch,pid)]
    timing=(path/"timing.log").read_text()
    check_preflight((path/"preflight.txt").read_text())
    power=dict(before=m["before"],after=data["snapshots"]["before"])
    check_operating_range(power)
    last=max(minute.host)
    route=dict(live["route"],limit=last)
    route["rig-input.txt"]=MINUTE_TAPES[game]
    cfg=dict(mode=2,detail=False,preflight=file_hash(path/"preflight.txt"),display_sha256=file_hash(path/"sound-display.json"))
    if not aborted: cfg["surface_sha256"]=file_hash(path/"rig-surface.txt")
    if (m["command"]!=trial_command(live,last,0,True,2,False,token) or not re.fullmatch("[a-f0-9]{24}",token) or
            m["inputs"]!=dict(live["inputs"],libpilot_sha256=native) or m["route"]!=route or
            m["audio"] or m["variant"]!="ordered" or m["surface"]!="SurfaceView" or m["sound"]!=cfg or
            file_hash(path/"rig-input.txt")!=MINUTE_TAPES[game] or data["launch"]!="foreground" or
            data["marks"] or data["requested_pid"]!=pid or data["activity"]!=[ACTIVITY[0],ACTIVITY[2]] or
            data["errors"]!=["inconsistent Motegi activity history"]+["missing Motegi drain marker"]*aborted or
            launch.splitlines()[0]!=data["observer"] or not data["observer"].endswith("observer-"+token) or
            events!=["Motegi waiting "+token,*data["activity"],"Motegi ready 2 2 foreground",
                     "Motegi focus false" if aborted else "Motegi drained "+token] or
            settings([power])["wakefulness"]!="Awake" or timing.count("Android surface 640x480 direct=1")!=1):
        raise ValueError("different pre-clock oracle")
    files=("launch.log","timing.log","result.txt","sound-display.json","preflight.txt")
    out=dict(accepted=False,game=game,reason=reason,name=name,pid=pid,series=series_sha,manifest=run_sha,
             stock=stock,restoration=log_sha,trial=file_hash(trial),sources={k:file_hash(path/k) for k in files})
    if aborted:
        if ("after" in m or "release" in data or (path/"result.txt").read_text().splitlines()!=
                ["INSTRUMENTATION_RESULT: shortMsg=Process crashed.","INSTRUMENTATION_CODE: 0"] or
                [s for _,s in launch_lines("\n".join(data["replay"]),pid)]!=events[:-1]):
            raise ValueError("unmatched native interruption")
        out["crash"]=crash(path,stage,apk,pid,timing)
    else:
        check_operating_range(m)
        run=records(path)
        raw=(path/"runtime-waits.txt").read_text(errors="replace")
        if (data["release"]!=dict(token=token,after=m["after"]) or m["ordered"]!=ordered_receipt(raw,0) or
                m["observed"]!=observed(timing,raw) or settings([m,data["snapshots"]])!=settings([power]) or
                f"INSTRUMENTATION_RESULT: motegiRelease={token}" not in (path/"result.txt").read_text().splitlines()):
            raise ValueError("unmatched completed guest")
        try: check_activity(path,data,2)
        except MissingSurfaceEvent: pass
        else: raise ValueError("expected missing surface event")
        out["presents"]=len(surface((path/"rig-surface.txt").read_text(),run[1]))
        original=dict(base[0],observed=dict(base[0]["observed"],present=m["observed"]["present"]))
        out["oracle"]=minute.verify(path,run,original,ref,"oracle",0,{},timing)
    target=folder/f"rejected-{reason}-v1.json"
    save_audit(target,out)
    print(target,file_hash(target))
    if aborted:
        extra=folder/"recovered-native-v1.json"
        save_audit(extra,dict(rejection=file_hash(target),**recovered(path,game,pid,out["crash"]["tid"])))
        print(extra,file_hash(extra))
