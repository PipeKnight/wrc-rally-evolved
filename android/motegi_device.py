"""Event-driven capture of the Motegi layer only. Keep the unfiltered layer list off disk."""
import json
from datetime import datetime
import re
import secrets
import shlex
import subprocess
import threading
import time
import zipfile

import pilot_manifest


SURFACES=("Offscreen","ImageReader","SurfaceView","SurfaceView")
LAYER="org.pipeknight.rre.pilot/org.pipeknight.mobile.Motegi"
CEILINGS=("2592000","2227200")
ACTIVITY=("Motegi created","Motegi surface 640x480 true","Motegi focus true")
KEYGUARD="dumpsys window policy | grep -E '^[[:space:]]*(showing|mIsShowing)=' || true"


def shell_launch(apk):
    with zipfile.ZipFile(apk) as z:
        return b"motegiLaunch" in z.read("classes.dex")


def protocol(apk,background):
    with zipfile.ZipFile(apk) as z:
        dex=z.read("classes.dex")
    return dict(shell_launch=not background and b"motegiLaunch" in dex,
                held=not background and b"motegiRelease" in dex)


def launch_id():
    return secrets.token_hex(12)


def foreground(adb,out=None):
    """Awake is not sufficient: MIUI can still reject the activity at the keyguard."""
    check_keyguard(adb("shell",KEYGUARD),out)


def check_keyguard(state,out=None):
    values=re.findall(r"^\s*(?:showing|mIsShowing)=(true|false)\s*$",state,re.M)
    if not values or set(values)!={"false"} or len(values)!=len(state.splitlines()):
        if out is not None:
            (out/"launch.log").write_text("Keyguard preflight failed\n"+state+"\n")
        raise RuntimeError("Motegi needs the phone awake and unlocked for the foreground matrix")


def held_snapshots(adb):
    """Keep both independent samples and their intervening keyguard check in one USB request."""
    command=pilot_manifest.device_command()
    separator="---pilot-split---"
    script=f"\necho {separator}\n".join((command,KEYGUARD,command))
    first,state,last=adb("shell",script,timeout=15).split(separator)
    check_keyguard(state.strip())
    samples=[pilot_manifest.device_values(block) for block in (first,last)]
    required=("model","android","build","low_power","thermal","wakefulness","battery_deci_c",
              "policy3_max_khz","policy7_max_khz")
    if any(not sample.get(k) for sample in samples for k in required):
        raise ValueError("incomplete held TOCA power snapshot")
    return samples


def check_preflight(text):
    """Wait out launcher boosts only before starting a trial. Never resample a trial."""
    rows=[tuple(line.split()) for line in text.splitlines()]
    if not 3<=len(rows)<=21 or any(len(row)!=2 or not all(v.isdigit() for v in row) for row in rows):
        raise ValueError("invalid Motegi preflight")
    if [i for i in range(3,len(rows)+1) if rows[i-3:i]==[CEILINGS]*3]!=[len(rows)]:
        raise ValueError("Motegi policy ceilings did not settle before instrumentation")


def preflight(adb,folder):
    foreground(adb,folder)
    text=adb("shell",f"""
        cpu=/sys/devices/system/cpu/cpufreq
        n=0
        for i in $(seq 1 21); do
            a=$(cat "$cpu/policy3/scaling_max_freq") || exit 1
            b=$(cat "$cpu/policy7/scaling_max_freq") || exit 1
            echo "$a $b"
            if [ "$a $b" = "{' '.join(CEILINGS)}" ]; then n=$((n+1)); else n=0; fi
            if [ "$n" = 3 ]; then break; fi
            sleep 0.5
        done
    """,timeout=20)
    (folder/"preflight.txt").write_text(text+"\n")
    check_preflight(text)


def aliases(name):
    """Keep the original listing and test the layer names inside Android 15's wrapper."""
    m=re.fullmatch(r"RequestedLayerState\{(SurfaceView\[.+\]\(BLAST\))#(\d+) parentId=\d+\}",name)
    if not m: return [name]
    return [name,m[1]+"#"+m[2],m[1]]


def timed_latency(adb,component):
    """Resolve and read the timed pilot's BLAST aliases without a second ADB startup."""
    if not re.fullmatch(r"org\.pipeknight\.toca[23]\.pilot/org\.pipeknight\.mobile\.Motegi",component):
        raise ValueError("unrelated timed pilot")
    # Pass layer names as data, never as shell commands. The host independently
    # verifies the expansion and refuses to merge two surfaces.
    command=r'''
        dump_layer() {
            printf '\nLAYER %s\n' "$1"
            dumpsys SurfaceFlinger --latency "$1" || exit 1
        }
        dumpsys SurfaceFlinger --list | grep -F 'SurfaceView[COMPONENT](BLAST)' |
        while read -r row; do
            case "$row" in
                RequestedLayerState\{SurfaceView*' parentId='*\})
                    full=${row#RequestedLayerState\{}
                    full=${full% parentId=*}
                    dump_layer "$row"
                    dump_layer "$full"
                    dump_layer "${full%#*}"
                    ;;
            esac
        done
    '''.replace("COMPONENT",component)
    text=adb("shell",command,timeout=10)
    result={}
    for line in text.splitlines():
        if line.startswith("LAYER "):
            name=line[6:]
            if name in result: return {}
            result[name]=[]
        elif line.strip():
            if not result: raise ValueError("unexpected layer data")
            result[name].append(line)
    if not result: return {}
    wrapper=next(iter(result))
    if component not in wrapper or len(result)!=3 or aliases(wrapper)!=list(result):
        return {}
    return result


def latency(adb,component=LAYER,*,challenge=False):
    package=component.split("/")[0]
    names=adb("shell",f"dumpsys SurfaceFlinger --list | grep -F '{package}' || true").splitlines()
    layers=[s.strip() for s in names if component in s and "SurfaceView" in s and
            "Background for" not in s and not s.startswith("InputSink")]
    blast=[s for s in layers if "BLAST" in s]
    queries=aliases(blast[0]) if challenge and len(blast)==1 else blast or layers
    if not queries: return {}
    if len(set(queries))!=len(queries): raise ValueError("duplicate SurfaceFlinger layer")
    # Each alias still gets its own dumpsys. Avoid spawning a Windows ADB client
    # per alias while the 128-entry history and the Activity deadline advance.
    boundary="---pilot-layer---"
    script=f"\necho {boundary}\n".join("dumpsys SurfaceFlinger --latency "+shlex.quote(name)+" || exit 1"
                                         for name in queries)
    histories=adb("shell",script).split(boundary)
    return {name:text.strip().splitlines() for name,text in zip(queries,histories,strict=True)}


def launch_lines(text,pid):
    """Keep only this process's Activity events, including the synchronization markers."""
    for line in text.splitlines():
        m=re.search(r"\s(\d+)\s+\d+\s+I\s+PS2Pilot\s*: (Motegi .*)",line)
        if m and int(m[1])==pid: yield line,m[2]


def launch_history(text,pid,token,ready,seen):
    """Recover a missing logcat line only inside this process's token-to-ready interval."""
    messages=[label for _,label in launch_lines(text,pid)]
    start="Motegi waiting "+token
    if (messages.count(start)!=1 or messages.count(ready)!=1 or
            sum(label.startswith("Motegi waiting ") for label in messages)!=1 or
            sum(label.startswith("Motegi ready ") for label in messages)!=1):
        raise ValueError("ambiguous Motegi activity history")
    history=messages[messages.index(start)+1:messages.index(ready)]
    if (history!=list(ACTIVITY) or any(messages.count(label)!=1 for label in ACTIVITY) or
            not set(seen)<set(ACTIVITY) or
            [label for label in history if label in seen]!=seen):
        raise ValueError("inconsistent Motegi activity history")
    return history


def focus_history(adb,component,data):
    """After an interrupted probe, retain only lifecycle event types for this Activity."""
    stamp=data["observer"][:18]
    if not re.fullmatch(r"\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}",stamp):
        return []
    tags=("wm_pause_activity","wm_resume_activity","wm_stop_activity","wm_destroy_activity",
          "wm_finish_activity","wm_relaunch_activity","wm_set_resumed_activity","input_focus")
    spec=" ".join(tag+":I" for tag in tags)
    command=(f"logcat -b events -d -v threadtime -T {shlex.quote(stamp)} -s {spec} "
             f"| grep -F {shlex.quote(component)} || true")
    try:
        lines=adb("shell",command,timeout=8).splitlines()
    except subprocess.SubprocessError:
        return []
    result=[]
    for line in lines:
        match=re.match(r"(.{18})\s+\d+\s+\d+\s+I\s+(\w+)\s*: (.*)",line)
        if not match or match[2] not in tags or component not in match[3]: continue
        kind=match[2]
        if kind=="input_focus":
            kind+=":"+next((s for s in ("entering","leaving","request") if s in match[3]),"other")
        result.append([match[1],kind])
    return result


def launch_source(line,component):
    """Keep only the caller class and timestamp, never another Activity's name or intent."""
    m=re.fullmatch(r"(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})\s+\d+\s+\d+ I ActivityTaskManager\s*: "
                   r"START u\d+ \{.*\} with \S+ from uid (\d+) from pid \d+ (.*) result code=0\s*",line)
    if not m or component in line: return None
    try: stamp=datetime.strptime("2000-"+m[1],"%Y-%m-%d %H:%M:%S.%f")
    except ValueError: return None
    uid=int(m[2])
    shell=uid==2000 and re.search(r"\bcallingPackage com\.android\.shell(?:\s|$)",m[3])
    return stamp,"shell" if shell else "app" if uid>=10000 else "system-or-unknown"


def adjacent_launch(history,sources):
    """A nearby launch is evidence of overlap, not proof of who initiated it."""
    pauses=[s for s,k in history if k=="wm_pause_activity"]
    if len(pauses)!=1: return []
    try: pause=datetime.strptime("2000-"+pauses[0],"%Y-%m-%d %H:%M:%S.%f")
    except ValueError: return []
    candidates=[]
    for when,source in sources:
        delta=round((when-pause).total_seconds()*1000)
        if -250<=delta<=250: candidates.append(dict(offset_ms=delta,source=source))
    return candidates


def waiting_request(text,observer,token):
    """Only recover a unique live process's request after this reader's barrier."""
    pid,*history=text.splitlines()
    if not re.fullmatch("[1-9][0-9]*",pid) or history.count(observer)!=1:
        raise ValueError("unmatched launch process or observer")
    events=list(launch_lines("\n".join(history[history.index(observer)+1:]),int(pid)))
    if len(events)!=1 or events[0][1]!="Motegi waiting "+token:
        raise ValueError("missing or ambiguous launch request")
    return int(pid),events[0][0]


def measure(adb,args,cmd,out,manifest):
    """Collect overlapping histories before the 128-entry SurfaceFlinger ring wraps."""
    launch="background" if args.motegi_background else "foreground"
    if not args.motegi_background: foreground(adb,out)
    token=cmd[cmd.index("motegiLaunch")+1] if "motegiLaunch" in cmd else None
    if token and (args.motegi_background or not re.fullmatch("[0-9a-f]{24}",token)):
        raise ValueError("invalid Motegi foreground launch")
    data=dict(marks=[],snapshots={},errors=[],launch=launch)
    sound="tocaSound" in cmd
    callbacks=False
    if sound:
        from sound_audit import TIMED
        callbacks=manifest.get("apk") in TIMED
    key="sound" if sound else "motegi"
    component=f"org.pipeknight.{manifest['game']}.pilot/org.pipeknight.mobile.Motegi" if sound else LAYER
    start,end=(manifest["route"]["start"],manifest["route"]["limit"]) if sound else (6300,7000)
    cell=args.toca_sound if sound else args.motegi
    path=out/(key+"-display.json")
    layer=args.sound_detail if sound else cell>=2 and args.motegi_detail
    def layer_history():
        return timed_latency(adb,component) if callbacks else latency(adb,component,challenge=True)
    grid=sound and "tocaEndurance" in cmd
    endurance=grid and end-start>=60000
    # Exercise the observer on the actual game PID during audible grid
    # verification. Keep the three clean entry minutes free of mid-run ADB.
    sensors=endurance or (grid and cell==3 and args.waits)
    if sensors: data["power"]=[]
    # Do not start a short-lived instrumentation process until this exact logcat
    # reader has received a round trip. Ignore the backlog before the marker.
    barrier="observer-"+token if sound and token else None
    listening=threading.Event()
    if not barrier: listening.set()
    log=subprocess.Popen([args.adb,"-P",args.port,"-d","logcat","-T","100" if barrier else "1","-v","threadtime",
                          "-s","PS2Pilot:I","ActivityStarterImpl:D","ActivityTaskManager:I"],
                         stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace")
    lines=[]
    launch_log=[]
    sources=[]
    drained=threading.Event()
    requested=threading.Event()
    request_lock=threading.Lock()
    def request(pid,line,*,replay=False):
        with request_lock:
            if "requested_pid" in data:
                # The streaming reader may receive the exact same record late.
                if data.get("waiting_replay")==line and not replay and not data.get("waiting_echo"):
                    data["waiting_echo"]=True
                    return
                if replay and data.get("requested_pid")==pid and line+"\n" in launch_log: return
                raise ValueError("duplicate Motegi launcher request")
            if replay and requested.is_set(): return
            data["requested_pid"]=pid
            if replay: data["waiting_replay"]=line
            launch_log.append(line+"\n")
            requested.set()
        foreground(adb)
        reply=adb("shell","am","start","-n",component,"--es","motegiLaunch",token,timeout=10)
        launch_log.append(reply+"\n")
        if "Error" in reply or "Exception" in reply:
            raise RuntimeError("ADB could not launch Motegi")
    def recover_request():
        # A dropped waiting line otherwise consumes the entire 20 s Java
        # deadline. Look once, before launch, without restarting instrumentation.
        if requested.wait(3): return
        package=component.split("/")[0]
        try:
            text=adb("shell",f"pidof {shlex.quote(package)} && logcat -b main -d -v threadtime -s PS2Pilot:I",
                     timeout=5)
            pid,line=waiting_request(text,data["observer"],token)
        except (ValueError,subprocess.SubprocessError):
            return
        try: request(pid,line,replay=True)
        except Exception as exc: data["errors"].append(str(exc))
    def observe():
        pid=None
        try:
            for line in log.stdout:
                if not listening.is_set():
                    if re.search(r"\s\d+\s+\d+\s+I\s+PS2Pilot\s*: "+barrier+r"$",line):
                        data["observer"]=line.rstrip("\n")
                        launch_log.append(line)
                        listening.set()
                    continue
                if component in line and ("Permission Denied Activity" in line or "result code=" in line):
                    launch_log.append(line)
                    continue
                if sound and pid and "ActivityTaskManager" in line and "START " in line:
                    source=launch_source(line,component)
                    if source: sources.append(source)
                    continue
                # The native acquire failure is an ERROR. Retain it for
                # this probe only; never treat it as an Activity marker.
                if sound and pid and re.search(rf"\s{pid}\s+\d+\s+E\s+PS2Pilot\s*: TOCA acquisition failed status=\d+$",line):
                    lines.append(line)
                    continue
                m=re.search(r"\s(\d+)\s+\d+\s+I\s+PS2Pilot\s*: (.*)",line)
                if not m: continue
                label=m[2]
                if barrier and label==barrier:
                    raise ValueError("duplicate TOCA observer marker")
                if token and label=="Motegi waiting "+token:
                    request(int(m[1]),line.rstrip("\n"))
                    continue
                if token and data.get("requested_pid")==int(m[1]) and label.startswith("Motegi "):
                    launch_log.append(line)
                    if label in ACTIVITY:
                        data.setdefault("activity",[]).append(label)
                if label==f"Motegi ready {cell} {args.flight} {launch}":
                    if token and data.get("requested_pid")!=int(m[1]):
                        raise ValueError("wrong Motegi activity process")
                    data["pid"]=pid=int(m[1])
                    if sound and token and not callbacks and set(data.get("activity",[]))!=set(ACTIVITY):
                        # Fetch before the history wraps; keep only this test's launch events.
                        try:
                            history=adb("logcat","-d","--pid="+str(pid),"-v","threadtime","-s","PS2Pilot:I",timeout=5)
                            seen=data.get("activity",[])
                            data["replay"]=[line for line,_ in launch_lines(history,pid)]
                            data["activity"]=launch_history(history,pid,token,label,seen)
                            data["activity_source"]="logcat-replay"
                            launch_log.extend("PID "+str(pid)+" replay: "+s+"\n" for s in data["activity"])
                        except (ValueError,subprocess.SubprocessError) as exc:
                            data["errors"].append(str(exc))
                    lines.clear()
                    continue
                if pid!=int(m[1]): continue
                lines.append(line)
                marker=re.match(r"render field=(\d+) ",label)
                if marker:
                    f=int(marker[1])
                    if f==start-200: data["snapshots"]["before"]=pilot_manifest.device(adb)
                    if layer and start-100<=f<=end:
                        data["marks"].append([f,layer_history()])
                    if sensors and start<=f<end and (f-start)%(30*manifest["route"]["hz"])==0:
                        data["power"].append(dict(field=f,pid=pid,sample=pilot_manifest.device(adb,pilot_pid=pid)))
                held=token and label=="Motegi drained "+token
                if label=="Motegi drained" or held:
                    start_ns=time.monotonic_ns()
                    if layer: data["marks"].append([end+1,layer_history()])
                    sampled_ns=time.monotonic_ns()
                    if held and callbacks:
                        data["snapshots"]["after"],manifest["after"]=held_snapshots(adb)
                    else:
                        data["snapshots"]["after"]=pilot_manifest.device(adb)
                        if held:
                            foreground(adb)
                            manifest["after"]=pilot_manifest.device(adb)
                    if held:
                        data["release"]=dict(token=token,after=manifest["after"])
                        package=component.split("/")[0]
                        release_ns=time.monotonic_ns()
                        reply=adb("shell","am","broadcast","-a",package+".MOTEGI_RELEASE",
                                  "-p",package,"--es","motegiRelease",token,timeout=10)
                        if callbacks:
                            data["drain_host_ns"]=dict(layer=sampled_ns-start_ns,sensors=release_ns-sampled_ns,
                                                       broadcast=time.monotonic_ns()-release_ns)
                        launch_log.append(reply+"\n")
                        if "Broadcast completed: result=0" not in reply:
                            raise RuntimeError("ADB could not release Motegi")
                    drained.set()
                    return
        except Exception as exc:
            data["errors"].append(str(exc))
    thread=threading.Thread(target=observe,daemon=True)
    thread.start()
    backup=None
    try:
        if barrier:
            adb("shell","log","-p","i","-t","PS2Pilot",barrier,timeout=5)
            if not listening.wait(timeout=10) or not thread.is_alive():
                raise RuntimeError("no live TOCA launch observer before instrumentation")
            if callbacks:
                backup=threading.Thread(target=recover_request,daemon=True)
                backup.start()
        result=adb(*cmd,timeout=3600 if endurance else 1800)
        if sound and "INSTRUMENTATION_RESULT: shortMsg=Process crashed." in result.splitlines() and "pid" in data:
            capture_crash(adb,out,data["pid"],component.split("/")[0])
            capture_panic(adb,out)
        if sound and "observer" in data and "TOCA lost focus" in result:
            data["focus_history"]=focus_history(adb,component,data)
        if "INSTRUMENTATION_CODE: 0" in result.splitlines():
            if not drained.wait(timeout=10): data["errors"].append("missing Motegi drain marker")
    finally:
        if backup:
            requested.set()
            backup.join(timeout=30)
        log.terminate()
        log.wait(timeout=10)
        thread.join(timeout=90)
        if thread.is_alive() or backup and backup.is_alive(): raise RuntimeError("unclosed Motegi log stream")
        if "focus_history" in data:
            data["adjacent_launches"]=adjacent_launch(data["focus_history"],sources)
        if launch_log: (out/"launch.log").write_text("".join(launch_log))
        (out/"timing.log").write_text("".join(lines))
        path.write_text(json.dumps(data,indent=2)+"\n")
        manifest[key]["display_sha256"]=pilot_manifest.file_hash(path)
    return result,"".join(lines)


def capture_crash(adb,out,pid,package):
    """Keep the probe's fatal signal and debugger block before the buffer wraps."""
    report=dict(pid=pid,package=package)
    try:
        text=adb("logcat","-b","crash","-d","-v","threadtime","-s","libc:F","DEBUG:F",timeout=12)
        lines=text.splitlines()
        report["signal"]=[s for s in lines if re.search(rf"\s{pid}\s+\d+\s+F\s+libc\s*: Fatal signal",s)]
        blocks={}
        for line in lines:
            m=re.search(r"\s(\d+)\s+(\d+)\s+F\s+DEBUG\s*: (.*)",line)
            if not m: continue
            blocks.setdefault((m[1],m[2]),[]).append(m[3])
        report["debug"]=[block for block in blocks.values() if
                         sum(s.startswith("pid: ") for s in block)==1 and
                         any(s.startswith(f"pid: {pid},") and f">>> {package} <<<" in s for s in block)]
    except subprocess.SubprocessError as exc:
        report["error"]=type(exc).__name__
    (out/"crash-buffer-v1.json").write_text(json.dumps(report,indent=2)+"\n")


def capture_panic(adb,out):
    """Keep stderr before another instrumented process can truncate it."""
    fault=json.loads((out/"crash-buffer-v1.json").read_text())
    pid=fault["pid"]
    tids=[m[1] for line in fault.get("signal",[]) if
          (m:=re.search(rf"\s{pid}\s+(\d+) F libc\s*: Fatal signal 6 \(SIGABRT\)",line))]
    if len(tids)!=1 or not re.fullmatch(r"org\.pipeknight\.toca[23]\.pilot",fault["package"]): return
    remote="/sdcard/Android/data/"+fault["package"]+"/files/runtime-waits.txt"
    local=out/"panic-stderr.part"
    receipt=dict(pid=pid,tid=int(tids[0]),verified=False)
    try:
        receipt["modified"]=adb("shell","stat","-c","%y",remote,timeout=10)
        before=adb("shell","sha256sum",remote,timeout=10).split()[0]
        adb("pull",remote,local,timeout=30)
        after=adb("shell","sha256sum",remote,timeout=10).split()[0]
        text=local.read_text(errors="replace")
        if (before!=after or before!=pilot_manifest.file_hash(local) or
                text.count(f"thread '<unnamed>' ({tids[0]}) panicked at ")!=1):
            raise ValueError("unassociated or changing stderr")
        local.replace(out/"recovered-stderr-v1.txt")
        receipt.update(verified=True,sha256=before)
    except (OSError,ValueError,IndexError,subprocess.SubprocessError) as exc:
        receipt["error"]=type(exc).__name__
    finally:
        local.unlink(missing_ok=True)
    (out/"panic-recovery-v1.json").write_text(json.dumps(receipt,indent=2)+"\n")
