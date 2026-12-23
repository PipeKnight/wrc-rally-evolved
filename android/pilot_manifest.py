"""Reproduction data for private USB runs. Do not query unrelated apps or user files."""
import hashlib
import gzip
import json
import re
import subprocess
import zipfile


def stream_hash(f):
    digest=hashlib.sha256()
    for block in iter(lambda: f.read(1024*1024),b""):
        digest.update(block)
    return digest.hexdigest()


def file_hash(path):
    with path.open("rb") as f:
        return stream_hash(f)


def staged_hashes(stage,paths):
    # Hash inside the distribution. A sleeping WSL instance can return
    # EINVAL on the first UNC open after a long device-only replay.
    unc=re.fullmatch(r"\\\\(?:wsl\.localhost|wsl\$)\\([\w.-]+)",stage.drive,re.I)
    if not unc:
        return {name:file_hash(stage/name) for name in paths}
    folder="/"+"/".join(stage.parts[1:])
    command=["wsl.exe","-d",unc[1],"--cd",folder,"--exec","/usr/bin/sha256sum","--",*paths]
    lines=subprocess.check_output(command,timeout=120,text=True).splitlines()
    result={}
    for name,line in zip(paths,lines,strict=True):
        digest,sep,actual=line.partition("  ")
        if not sep or actual!=name or not re.fullmatch("[0-9a-f]{64}",digest):
            raise ValueError("unverified WSL archive digest: "+name)
        result[name]=digest
    return result


def build_inputs(apk, game, stage, ee_level=None, joint_vu=False):
    # Keep manifest generation bounded even for large generated EE modules.
    with zipfile.ZipFile(apk) as z, z.open("lib/arm64-v8a/libpilot.so") as lib:
        native = stream_hash(lib)
    result = {"libpilot_sha256": native}
    if stage is None:
        return result
    # Use the same archive selection as link.sh. The digest of the .so above
    # identifies the actual executable even for a patched runtime variant.
    ee = {"wrc": "arm64-v8a-pinned", "rre": "arm", "sega": "arm64-opt-sega"}.get(
        game, "arm64-v8a-" + game)
    paths = [ee + "/libps2game.a", f"arm64-v8a-{game}-vu.a"]
    if joint_vu:
        if game!="toca3": raise ValueError("joint P/Q archive is for TOCA 3 only")
        paths[1]="arm64-v8a-toca3-vu-joint.a"
    if game == "wrc":
        paths.append("arm64-v8a-overlay/libps2game.a")
    if ee_level and not (game=="rre" and ee_level=="stock"):
        paths[0]=f"ee-{ee_level}-{game}/libps2game.a"
        if game=="wrc": paths[-1]=f"ee-{ee_level}-wrc-offline/libps2game.a"
    else:
        result["staged_archives_sha256"]=staged_hashes(stage,paths)
        return result
    result["staged_archives_sha256"] = {}
    for path in paths:
        archive=stage/path
        if ee_level and path.startswith("ee-") and not archive.exists():
            with gzip.open(str(archive)+".gz","rb") as source:
                digest=hashlib.sha256()
                for block in iter(lambda:source.read(1024*1024),b""): digest.update(block)
                result["staged_archives_sha256"][path]=digest.hexdigest()
        else:
            result["staged_archives_sha256"][path]=file_hash(archive)
    return result


def device_command(*,pilot_pid=None):
    # Speed comparisons use only the ordinary before/after snapshots. The
    # separate endurance observer also records charging and this probe's RSS.
    command = """
        echo model=$(getprop ro.product.model)
        echo android=$(getprop ro.build.version.release)
        echo build=$(getprop ro.build.display.id)
        echo low_power=$(settings get global low_power)
        echo wakefulness=$(dumpsys power | grep 'mWakefulness=' | cut -d= -f2)
        echo thermal=$(dumpsys thermalservice | grep 'Thermal Status:' | cut -d: -f2)
        echo battery_deci_c=$(dumpsys battery | grep 'temperature:' | cut -d: -f2)
        for p in /sys/devices/system/cpu/cpufreq/policy*; do
            echo ${p##*/}_khz=$(cat "$p/scaling_cur_freq" 2>/dev/null)
            echo ${p##*/}_max_khz=$(cat "$p/scaling_max_freq" 2>/dev/null)
        done
        echo gpu_hz=$(cat /sys/class/kgsl/kgsl-3d0/devfreq/cur_freq 2>/dev/null)
    """
    if pilot_pid is not None:
        if type(pilot_pid)!=int or pilot_pid<=0: raise ValueError("invalid pilot process")
        command=f"echo begin_s=$(cut -d' ' -f1 /proc/uptime)\n"+command+f"""
            echo charging=$(dumpsys battery | awk '/^[ ]*status:/ {{ print $NF }}')
            echo rss_kib=$(ps -p {pilot_pid} -o PID,RSS | awk '$1 == {pilot_pid} {{ print $2 }}')
            echo available_kib=$(awk '/^MemAvailable:/ {{ print $2 }}' /proc/meminfo)
            echo end_s=$(cut -d' ' -f1 /proc/uptime)
        """
    return command


def device_values(text):
    return {k: v.strip() or None for k, v in (line.split("=", 1) for line in text.splitlines() if "=" in line)}


def device(adb,*,pilot_pid=None):
    return device_values(adb("shell",device_command(pilot_pid=pilot_pid)))


def start(adb, apk, stage, game, route, base, replay, ee_level=None, joint_vu=False):
    inputs = build_inputs(apk, game, stage, ee_level, joint_vu)
    if replay:
        frame = {"wrc": 13900, "sega": 9400, "toca2": 5900, "toca3": 4900, "rre": 5900}[game]
        path = base + f"qa-{game}-benchmark-{frame}-v1.state"
        inputs["initial_state_sha256"] = (adb("shell", "if test -s " + path + "; then sha256sum " + path + "; fi")
                                           .split() or [None])[0]
    return dict(game=game, route=route, route_id=hashlib.sha256(json.dumps(
        route, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        inputs=inputs, before=device(adb), surface="ImageReader", audio=False, scale=1)


def observed(log, stats):
    def find(pattern, text):
        m = re.search(pattern, text)
        return m[1].strip() if m else None
    return dict(boot=find(r"PS2Pilot\s*: (\S+ boot \w+)", log),
                renderer=find(r"renderer (\w+) requested", log),
                dimensions=find(r"Android surface (\d+x\d+) direct=1", log),
                render_worker="Vulkan render worker online" in log,
                vu_worker="Geometry worker online" in log and "Geometry worker joined" in log,
                submit_worker="on the submit thread" in stats,
                driver=find(r"\[gpu\] ([^\n]+Driver Build:[\s\S]*?\) on Vulkan)", stats),
                vu=re.findall(r"\[vu\] compiled in: (.+)", stats),
                native32=("[gpu] native-scale 32-bit color" in stats) if stats else None,
                state=find(r"\[state\] ((?:saved|loaded) frame \d+)", stats),
                present=find(r"\[gpu\] presenting with (.+)", stats))
