"""Paired race trials on the phone: one bench APK, one recorded drive, several host settings.

  py -3 -B bench.py GAME APK --plan plan.json [--out DIR]

plan.json: {"common": {key: value}, "arms": {name: {key: value}}, "order": [name, ...],
            "files": {"name on phone": "local path"}}
The keys are those of bench.hpp. "env NAME" sets an environment variable of the runtime.
An arm may name its own APK with "apk". Results: one folder per trial and summary.json.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from device_slot import phone

ADB = [str(Path.home() / "Tools/android-sdk/platform-tools/adb.exe"), "-P", os.environ.get("ANDROID_ADB_SERVER_PORT", "5037"), "-d"]
SIZES = {"2": 4687331328, "3": 4697882624, "wrc": 3691479040}
HZ = {"2": 50, "3": 60, "wrc": 50}
NAMES = {"2": "toca2", "3": "toca3", "wrc": "wrc"}
HOT = 38.0      # the owner's limit for a start, battery sensor
STOP = 44.0     # and for going on


def lock():
    """A phone that several projects share: PHONE_LOCK names the folder that whoever uses the phone has made, PHONE_OWNER the text that
    its owner.txt has when it is this session's turn."""
    folder = os.environ.get("PHONE_LOCK")
    if folder and os.environ["PHONE_OWNER"] not in (Path(folder) / "owner.txt").read_text(encoding="utf-8"):
        raise RuntimeError("somebody else has the phone")


def adb(*args, timeout=120):
    with socket.socket() as s:                      # adb would start a server where none runs, and that one takes the phone from the others
        if s.connect_ex(("127.0.0.1", int(ADB[2]))):
            raise RuntimeError("no adb server on port " + ADB[2])
    return subprocess.run([*ADB, *map(str, args)], timeout=timeout, text=True, errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.strip()


def sh(command, timeout=120):
    return adb("shell", command, timeout=timeout)


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


HELD = Path(__file__).resolve().parents[3] / "local/android/phone-held.txt"   # while this file exists no trial touches the phone


def temperature():
    return int(re.search(r"temperature: (\d+)", sh("dumpsys battery"))[1]) / 10


def focus():
    return sh("dumpsys window | grep mCurrentFocus")


def free(app):
    """The owner or another project may be using the phone. Never take the screen from them."""
    if HELD.exists():
        raise RuntimeError("the phone is held: " + HELD.read_text(encoding="utf-8").strip())
    lock()
    now = focus()
    # No focus means that an app is just opening: somebody may be there.
    if app not in now and not re.search(r"launcher|NotificationShade|Keyguard", now):
        raise RuntimeError("the phone is in use: " + now)


def install(app, apk):
    path = sh(f"pm path {app}").removeprefix("package:")
    if path.endswith("base.apk") and sh(f"sha256sum {path}").split()[0] == digest(apk):
        return
    text = adb("install", "-r", apk, timeout=240)
    if "Success" not in text:
        raise RuntimeError(text)


def disc(n, app):
    dst = f"/sdcard/Android/data/{app}/files"
    if sh(f"stat -c %s {dst}/Disc.iso 2>/dev/null") == str(SIZES[n]):
        return
    # The app creates its own external folder. adb must not.
    sh(f"am start -W -n {app}/org.pipeknight.mobile.Driver")
    time.sleep(2)
    sh(f"am force-stop {app}")
    print(sh(f"cp /sdcard/Android/data/org.pipeknight.{NAMES[n]}.pilot/files/Disc.iso {dst}/Disc.iso; stat -c %s {dst}/Disc.iso", 600))


def rows(text, hz):
    blocks, end = [], None
    for line in text.splitlines():
        word = line.split()
        if word[0] == "end":
            end = dict(p.split("=") for p in word[2:]) | {"field": int(word[1])}
            continue
        if word[0] == "drop":
            end |= dict(dropped=int(word[1]), pictures=int(word[3]))
            continue
        if word[0] == "vu0":
            end |= dict(vu0_compiled=int(word[2]), vu0_interpreted=int(word[4]))
            continue
        if word[0] == "disc":
            end |= dict(disc_hunks=int(word[2]), disc_reused=int(word[4]), disc_ms=float(word[6]), disc_worst=float(word[8]))
            continue
        f, *times = word[:7]
        wall, slept, main, vectors, render, process = map(float, times)
        blocks.append(dict(field=int(f), wall=wall, slept=slept, main=main, vectors=vectors, render=render,
                           process=process, frames=int(word[7]), missed=int(word[8]), xruns=int(word[9]),
                           cores=word[10], clocks=word[11].rstrip(","), dropped=int(word[12]), pictures=int(word[13]),
                           unserved=float(word[14]) if len(word) > 14 else 0.))
    if not blocks or not end:
        raise ValueError("incomplete trial")
    n = blocks[-1]["field"] - blocks[0]["field"]
    step = n / max(1, len(blocks) - 1) if len(blocks) > 1 else 100
    fields = step * len(blocks)
    total = lambda k: sum(b[k] for b in blocks) / fields
    result = dict(fields=fields, ms=total("wall"), busy=total("wall") - total("slept"), main=total("main"),
                  vectors=total("vectors"), render=total("render"), process=total("process"), unserved=total("unserved"),
                  worst100=max(b["wall"] for b in blocks) / step, worst_busy=max(b["wall"] - b["slept"] for b in blocks) / step,
                  worst_main=max(b["main"] for b in blocks) / step,
                  xruns=blocks[-1]["xruns"] - blocks[0]["xruns"], **end)
    # Only the measured stretch: the lead-in runs flat out and leaves out more.
    result["dropped"] = blocks[-1]["dropped"] - blocks[0]["dropped"]
    result["pictures"] = blocks[-1]["pictures"] - blocks[0]["pictures"]
    result["speed"] = 100000 / hz / result["ms"]
    result["potential"] = 100000 / hz / result["busy"]
    cores = "".join(b["cores"] for b in blocks)
    result["cores"] = {c: round(cores.count(c) / len(cores), 2) for c in sorted(set(cores))}
    clocks = [list(map(int, c.split("/"))) for b in blocks for c in b["clocks"].split(",")]
    result["clocks"] = [round(statistics.mean(c)) for c in zip(*clocks)]
    return result, blocks


def trial(n, app, arm, settings, out):
    free(app)
    files = f"/sdcard/Android/data/{app}/files"
    sh(f"am force-stop {app}; rm -f {files}/result.txt {files}/shot-*")
    config = out / "bench.txt"
    config.write_text("".join(f"{k} {v}\n" for k, v in settings.items() if k not in ("apk", "timeout", "heat")), newline="\n")
    text = adb("push", config, files + "/bench.txt")
    if "pushed" not in text:
        raise RuntimeError(text)
    before = temperature()
    waited = 0
    while before > HOT and waited < 900:
        time.sleep(20)
        waited += 20
        before = temperature()
    free(app)                                       # it may have been picked up while it cooled
    sh("logcat -c")
    text = sh(f"am start -W -n {app}/org.pipeknight.mobile.Driver")
    if "Status: ok" not in text:
        raise RuntimeError(text)
    pid = sh(f"pidof {app}")
    # GPU busy and total microseconds of the driver's last window, about four times a second.
    gpu = subprocess.Popen([*ADB, "shell", f"while [ -d /proc/{pid} ]; do cat /sys/class/kgsl/kgsl-3d0/gpubusy; sleep 0.25; done"],
                           stdout=(out / "gpu.txt").open("w"), stderr=subprocess.DEVNULL)
    deadline = time.time() + int(settings.get("timeout", 420))
    checked = time.time()
    heat, heat_at = [], time.time()                 # "heat": seconds between temperature readings on a long run
    while True:
        time.sleep(3)
        if settings.get("heat") and time.time() - heat_at >= int(settings["heat"]) * len(heat):
            # seconds, battery, throttling (0 none, 3 severe), skin, amperes out of the battery. USB gives a part of the power.
            text = sh("dumpsys thermalservice")
            now = {k: float(v) for v, k in re.findall(r"mValue=([-\d.]+), mType=\d+, mName=(\w+)", text.split("Current temp")[-1])}
            status = re.search(r"Thermal Status: (\d)", text)
            heat.append([round(time.time() - heat_at), temperature(), int(status[1]) if status else -1, now.get("skin"), now.get("ibat")])
        log = adb("logcat", "-d", f"--pid={pid}", "-s", "Driver:I", "AndroidRuntime:E", "libc:F", "*:S")
        if re.search("Session ended|Fatal signal|FATAL", log):
            break
        if app not in (now := focus()):
            # Somebody took the phone. No later trial may start by itself.
            HELD.write_text(f"A trial of {app} lost the screen at {time.strftime('%H:%M')}: {now}\nAsk before you delete this file.\n", encoding="utf-8")
            log += "\nlost focus: " + now
            break
        if time.time() > deadline:
            log += "\ntimed out"
            break
        if time.time() - checked > 15:
            checked = time.time()
            if temperature() >= STOP:
                log += "\ntoo hot"
                break
    (out / "driver.log").write_text(log)
    raw = sh(f"cat {files}/result.txt")
    (out / "result.txt").write_text(raw)
    after = temperature()
    if settings.get("log"):
        (out / "runtime.txt").write_text(sh(f"cat {files}/runtime.txt"))
    if settings.get("shots"):
        for name in sh(f"ls {files} | grep ^shot-").split():
            adb("pull", f"{files}/{name}", out / name)
    sh(f"am force-stop {app}")
    gpu.wait(timeout=10)
    if "Bench complete" not in log:
        raise RuntimeError(log[-900:])
    result, blocks = rows(raw, HZ[n])
    pairs = [tuple(map(int, x.split())) for x in (out / "gpu.txt").read_text().splitlines() if x.strip()]
    pairs = [(a, b) for a, b in pairs if b][-int(result["fields"] * result["ms"] / 250):]
    result["gpu"] = round(100 * sum(a for a, _ in pairs) / max(1, sum(b for _, b in pairs)), 1)
    if heat:
        result["heat"] = heat
    result.update(arm=arm, before=before, after=after, folder=out.name)
    (out / "blocks.json").write_text(json.dumps(blocks))
    return result


def run(args):
    n = args.game
    app = f"org.pipeknight.{NAMES[n]}.bench"
    plan = json.loads(args.plan.read_text())
    root = args.out or Path(__file__).resolve().parents[4] / ("wrc-rally-evolved" if n == "wrc" else f"toca-race-driver-{n}") / "local/android-build/bench" / time.strftime("%Y%m%d-%H%M%S")
    root.mkdir(parents=True)
    (root / "plan.json").write_text(json.dumps(plan | {"apk": str(args.apk), "sha": digest(args.apk)}, indent=1))
    print(root, flush=True)
    free(app)
    install(app, args.apk)
    disc(n, app)
    files = f"/sdcard/Android/data/{app}/files"
    for name, path in plan.get("files", {}).items():
        if sh(f"sha256sum {files}/{name} 2>/dev/null").split(" ")[0] != digest(path):
            print(adb("push", path, f"{files}/{name}", timeout=300).splitlines()[-1])
    results = []
    try:
        for i, arm in enumerate(plan["order"]):
            out = root / f"{i:02d}-{arm}"
            out.mkdir()
            settings = plan["common"] | plan["arms"][arm]
            install(app, settings.get("apk", args.apk))
            r = trial(n, app, arm, settings, out)
            results.append(r)
            (root / "summary.json").write_text(json.dumps(results, indent=1))
            print(f"{arm:12} {r['speed']:6.2f}% pot {r['potential']:6.1f}% ms {r['ms']:.2f} busy {r['busy']:.2f} main {r['main']:.2f} "
                  f"vu {r['vectors']:.2f} gs {r['render']:.2f} gpu {r['gpu']}% proc {r['process']:.2f} m {r.get("metres", 0)} worst {r['worst100']:.2f}/{r['worst_busy']:.2f} "
                  f"xruns {r['xruns']} drop {r.get('dropped', 0)}/{r.get('pictures', 0)} cores {r['cores']} clk {r['clocks']} {r['before']}-{r['after']}C ram {r['ram']} cyc {r['cycles']}", flush=True)
    finally:
        if app in focus():                          # never press a key in somebody else's app
            sh("input keyevent HOME")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("game", choices=tuple(NAMES))
    p.add_argument("apk", type=Path)
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    with phone():
        run(a)
