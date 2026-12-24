"""Check an installed TOCA APK on the USB phone with its touch controls alone.

  py -3 -B touch-check.py GAME APK [--race]

Installs over the previous build (the same signing key keeps disc and card), starts the disc, changes the controls,
leaves with Home, comes back, uses a controller button, quits with Back twice and starts again. A personal APK may hold
the player's progress, so nothing is pressed in the game. --race takes a .bench APK with its own card instead, goes
through the menus into the tutorial race by finger, holds the accelerator and steers. Look at the pictures: the script cannot judge a race.
adb injects one finger at a time; two at once are covered by ../touch/test.cpp.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent / "bench"))
from bench import ADB, adb, digest, free, install, phone, sh, temperature

HERE = Path(__file__).resolve().parent


def run(n, apk, race):
    app = f"org.pipeknight.toca{n}." + ("bench" if race else "personal")
    route = json.loads((HERE.parent / "pilot-routes.json").read_bytes())[f"toca{n}"]
    hz = route["hz"]
    out = HERE.parents[2] / f"toca-race-driver-{n}/local/android-build" / time.strftime("touch-%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    print(out, digest(apk), temperature(), flush=True)
    log = lambda: adb("logcat", "-d", f"--pid={pid}", "-s", "Driver:I", "AndroidRuntime:E", "libc:F", "*:S")

    def start():
        text = sh(f"am start -W -n {app}/org.pipeknight.mobile.Driver")
        if "Status: ok" not in text:
            raise RuntimeError(text)
        return int(sh(f"pidof {app}"))

    def nodes():
        name = f"/data/local/tmp/{app}.xml"
        return re.findall(r'text="([^"]*)"[^>]*?class="([^"]*)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
                          sh(f"uiautomator dump {name} >/dev/null; cat {name}; rm {name}"))

    def press(text):
        for _ in range(4):
            for label, _, x, y, r, b in nodes():
                if label.lower() == text:
                    return sh(f"input tap {(int(x) + int(r)) // 2} {(int(y) + int(b)) // 2}")
        raise RuntimeError("no button " + text)

    def shot(name):
        if app not in sh("dumpsys window | grep mCurrentFocus"):
            raise RuntimeError("lost the screen")
        data = subprocess.run([*ADB, "exec-out", "screencap", "-p"], stdout=subprocess.PIPE, timeout=20).stdout
        (out / (name + ".png")).write_bytes(data)

    def until(pattern, seconds):
        end = time.time() + seconds
        while time.time() < end:
            text = log()
            if re.search(pattern, text):
                return text
            if re.search("Fatal signal|FATAL|Session ended", text):
                break
            time.sleep(.3)
        raise RuntimeError(f"no {pattern}: " + log()[-600:])

    def wait(field):
        # From the last field the game reported, so that no error adds up.
        anchor = field // 250 * 250
        text = until(rf"Field {anchor} ", 80)
        mark = re.findall(rf"(\d\d:\d\d:\d\d\.\d+) +\d+ +\d+ I Driver\s*: Field {anchor} ", text)[-1]
        stamp = lambda s: datetime.strptime(s, "%H:%M:%S.%f")
        late = (stamp(sh("date +%H:%M:%S.%3N")) - stamp(mark)).total_seconds() % 86400
        time.sleep(max(0, (field - anchor) / hz - late - .15))

    free(app)
    sh(f"am force-stop {app}")
    install(app, apk)
    if race:    # no tape: the bench then reads the real controls
        (out / "bench.txt").write_text("split 1\ndrop 2\n", newline="\n")
        adb("push", out / "bench.txt", f"/sdcard/Android/data/{app}/files/bench.txt")
    pid = start()
    try:
        if not race:
            press("play installed disc")
        until("Boot ", 20)
        x0, y0, x1, y1 = max(([*map(int, b)] for _, _, *b in nodes()), key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        unit = (y1 - y0) / 360
        wide = (x1 - x0) / unit
        at = lambda x, y: f"{round(x0 + x * unit)} {round(y0 + y * unit)}"
        # The places of ../touch/gt3/input/touch_controls.cpp, clear of the camera's cutout on the left.
        hole = re.search(r"DisplayCutout\{insets=Rect\((\d+), (\d+) - ", sh("dumpsys window displays"))
        left = max(14, int(hole[1]) / unit + 4 if hole else 0)
        places = {16384: at(wide - 14 - 54, 346 - 54 + 34), 8: at(wide / 2 + 24, 24), 128: at(left + 18, 346 - 54), 32: at(left + 90, 346 - 54),
                  64: at(left + 54, 346 - 18), 16: at(left + 54, 346 - 90)}
        switch, gas = at(left + 76, 24), at(wide - 14 - 31, 222)
        print("view", x0, y0, x1, y1, places, flush=True)
        if race:
            for field, duration, button in route["steps"]:
                if duration >= 100:
                    break
                wait(field)
                if field == route["steps"][0][0]:
                    shot("menu")
                sh(f"input swipe {places[button]} {places[button]} {round(duration * 1000 / hz)}")
            wait(field - 60)
            sh(f"input tap {switch}")
            time.sleep(.2)
            shot("driving")
            wait(field)
            hold = subprocess.Popen([*ADB, "shell", f"input swipe {gas} {gas} 5000"])
            time.sleep(3)
            shot("gas")
            hold.wait(timeout=20)
            hold = subprocess.Popen([*ADB, "shell", f"input swipe {at(120, 250)} {at(200, 250)} 2500"])
            time.sleep(2)
            shot("steer")
            hold.wait(timeout=20)
        else:
            until("Field 500 ", 40)
            shot("menu")
            sh(f"input tap {switch}")
            time.sleep(.3)
            shot("driving")
        before = re.findall(r"Field (\d+) audio=\d+ missed=(\d+) xruns=(\d+)", log())
        print("fields, missed, xruns:", before[-1], flush=True)
        sh("input keyevent HOME")
        time.sleep(2)
        if start() != pid:
            raise RuntimeError("Home ended the process")
        until(rf"Field {int(before[-1][0]) + 500} ", 30)
        shot("resumed")
        sh("input keyevent BUTTON_Y")
        time.sleep(.5)
        shot("controller")
        sh("input keyevent BACK")
        time.sleep(1)
        if "Session ended" in log():
            raise RuntimeError("one Back ended the session")
        sh("input keyevent BACK")
        end = time.time() + 20
        while "card flush returned: Stopped" not in log() and time.time() < end:
            time.sleep(.3)
        text = log()
        (out / "driver.log").write_text(text)
        print(text[-420:], flush=True)
        sh(f"timeout 20 sh -c 'while pidof {app} >/dev/null; do sleep 0.2; done'")
        if start() == pid or not race and not any("play installed disc" == t.lower() for t, *_ in nodes()):
            raise RuntimeError("no fresh start")
        print("passed", temperature())
    finally:
        (out / "driver.log").write_text(log())
        sh(f"am force-stop {app}; input keyevent HOME")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("game", type=int, choices=(2, 3))
    p.add_argument("apk", type=Path)
    p.add_argument("--race", action="store_true")
    args = p.parse_args()
    with phone():
        run(args.game, args.apk, args.race)
