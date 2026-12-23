"""Short, approximate UI route on a fresh QA profile. Inspect captures before classifying it."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import runpy
import subprocess
import time

here=Path(__file__).resolve().parent
device=runpy.run_path(str(here/"mobile-device.py"))
adb=device["adb"]


def run(n, apk):
    root=device["root"]/f"toca-race-driver-{n}/local/android-build"
    out=root/time.strftime("touch-%Y%m%d-%H%M%S")
    app=f"org.pipeknight.toca{n}.personal"
    route=json.loads((here.parent/"pilot-routes.json").read_bytes())[f"toca{n}"]
    hz=route["hz"]
    device["guard"]()
    device["foreground"](adb)
    current=adb("shell",f"pidof {app} || true")
    if current and "Boot " in device["logs"](int(current)): raise RuntimeError("close the game first")
    path=adb("shell","pm","path",app).removeprefix("package:")
    sha=device["file_hash"](apk)
    if not path.endswith("/base.apk") or adb("shell","sha256sum",path).split()[0]!=sha:
        raise ValueError("installed build mismatch")
    out.mkdir()
    print(out,sha,flush=True)
    pid=device["start"](app)
    record=dict(package=app,apk=sha,inputs=[],captures={})
    try:
        ui=device["ui"](app,out,"menu")
        device["tap"](app,ui["play installed disc"])
        try:
            device["waitlog"](pid,"Boot |Fatal signal",4)
        except subprocess.TimeoutExpired:
            retry=device["ui"](app,out,"after-tap")
            if "play installed disc" in retry:
                device["tap"](app,retry["play installed disc"])
            device["waitlog"](pid,"Boot |Fatal signal",20)
        # Re-anchor to the last actual field report; never infer race speed from input times.
        def wait(field):
            anchor=field//250*250
            device["waitlog"](pid,f"Field {anchor} |Fatal signal|Session ended",105)
            text=device["logs"](pid)
            mark=re.search(rf"(\d\d:\d\d:\d\d\.\d+) +\d+ +\d+ I Driver\s*: Field {anchor} ",text)
            if not mark: raise ValueError(text[-200:])
            def stamp(s): return datetime.strptime(s,"%H:%M:%S.%f")
            now=adb("shell","date +%H:%M:%S.%3N")
            elapsed=(stamp(now)-stamp(mark[1])).total_seconds()%86400
            time.sleep(max(0,(field-anchor)/hz-elapsed-0.18))
            if not device["focus"](app): raise RuntimeError("lost focus")
        size=adb("shell","wm size")
        width,height=sorted(map(int,re.findall(r"(\d+)x(\d+)",size)[-1]),reverse=True)
        if (width,height)!=(2400,1080): raise ValueError("verify the touch layout first")
        for field,duration,button in route["steps"]:
            wait(field)
            x=int(width*({128:0,64:2,32:3,16384:5,8:6}[button]+0.5)/7)
            record["inputs"].append([field,button,duration])
            if duration<100:
                adb("shell","input","swipe",x,55,x,55,round(duration*1000/hz))
            else:
                # Exercise full pressure through the on-screen accelerator.
                proc=subprocess.Popen([*device["usb"],"shell","input","swipe","2100","210","2100","210",
                                       str(round((duration+150)*1000/hz))])
                try:
                    for target in (field+150,field+500,field+850):
                        wait(target)
                        record["captures"][target]=device["shot"](app,out,str(target))
                finally:
                    if proc.wait(timeout=32): raise RuntimeError("accelerator injection failed")
        wait(route["limit"]//250*250)
        record["captures"]["end"]=device["shot"](app,out,"end")
    finally:
        if device["focus"](app):
            adb("shell","input keyevent BACK")
            try:
                if "Boot " in device["logs"](pid):
                    device["waitlog"](pid,"card flush returned: Stopped",25)
            except Exception as exc: print(exc)
        log=device["logs"](pid)
        (out/"driver.log").write_text(log)
        (out/"touch.json").write_text(json.dumps(record,indent=2))
        print(log[-1100:],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("n",type=int,choices=(2,3))
    p.add_argument("apk",type=Path)
    args=p.parse_args()
    with device["phone"](): run(args.n,args.apk)
