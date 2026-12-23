"""Verify a signed TOCA Android package against the player's staged ISO on the USB phone."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/"wrc-rally-evolved/android"))
from device_slot import phone
from motegi_device import foreground
from pilot_manifest import file_hash,device
from toca_resources import guard
from verify_install import check

usb=[str(Path.home()/"Tools/android-sdk/platform-tools/adb.exe"),"-P","5038","-d"]
def adb(*args,timeout=120):
    return subprocess.check_output([*usb,*map(str,args)],timeout=timeout,text=True,errors="replace").strip()

def focus(app):
    return app+"/org.pipeknight.mobile.Driver" in adb("shell","dumpsys window | grep mCurrentFocus")

def ui(app,out,name):
    if not focus(app): raise RuntimeError("Driver lost focus")
    tmp="/data/local/tmp/"+app+".xml"
    text=adb("shell",f"uiautomator dump {tmp} >/dev/null && cat {tmp} && rm {tmp}",timeout=30)
    tree=ET.fromstring(text)
    nodes={n.get("text").lower():n.get("bounds") for n in tree.iter("node")
           if n.get("package")==app and n.get("text")}
    if not focus(app): raise RuntimeError("Driver lost focus")
    (out/(name+".json")).write_text(json.dumps(nodes,indent=2))
    print(name,nodes,flush=True)
    return nodes

def tap(app,rect):
    if not focus(app): raise RuntimeError("Driver lost focus")
    x,y,r,b=map(int,re.findall(r"\d+",rect))
    adb("shell","input","tap",(x+r)//2,(y+b)//2)

def start(app):
    result=adb("shell","am","start","-W","-n",app+"/org.pipeknight.mobile.Driver")
    if "Status: ok" not in result or not focus(app): raise ValueError(result)
    return int(adb("shell","pidof",app))

def shot(app,out,name):
    if not focus(app): raise RuntimeError("Driver lost focus")
    data=subprocess.check_output([*usb,"exec-out","screencap","-p"],timeout=20)
    if not focus(app) or not data.startswith(b"\x89PNG"): raise ValueError("unavailable screenshot")
    (out/(name+".png")).write_bytes(data)
    return hashlib.sha256(data).hexdigest()

def logs(pid):
    return adb("logcat","-d","--pid="+str(pid),"-s","Driver:I","AndroidRuntime:E","libc:F","*:S")

def waitlog(pid,pattern,seconds):
    result=subprocess.run([*usb,"logcat","--pid="+str(pid),"-m","1","-e",pattern,
                           "-s","Driver:I","AndroidRuntime:E","libc:F","*:S"],
                          timeout=seconds,capture_output=True,text=True,errors="replace",check=True)
    if not re.search(pattern,result.stdout): raise ValueError(result.stdout)

def run(n,flavor,apk,software,fields):
    game=f"toca{n}"
    app=f"org.pipeknight.{game}.{flavor}"
    out=root/f"toca-race-driver-{n}/local/android-build"/time.strftime(f"test-{flavor}-%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    digest=file_hash(apk)
    if apk.with_suffix(".apk.sha256").read_text().split()!=[digest,apk.name]:
        raise ValueError("wrong local checksum")
    src=f"/sdcard/Android/data/org.pipeknight.{game}.pilot/files/Disc.iso"
    dst=f"/sdcard/Android/data/{app}/files/Disc.iso"
    guard()
    foreground(adb)
    check(adb,game,False)
    report=dict(package=app,apk=digest,software=software,before=device(adb))
    print(out,digest,flush=True)
    pid=None
    try:
        def install():
            if "Success" not in adb("install","-r",apk,timeout=160): raise RuntimeError("APK installation failed")
            path=adb("shell","pm","path",app).removeprefix("package:")
            if not path.endswith("/base.apk") or adb("shell","sha256sum",path).split()[0]!=digest:
                raise ValueError("installed package mismatch")
        install()
        pid=start(app)
        first=ui(app,out,"menu")
        if "choose iso" not in first: raise ValueError("missing picker")
        adb("shell","input keyevent BACK")
        report["disc_bytes"]=int(adb("shell","stat","-c","%s",src))
        if report["disc_bytes"]!={2:4687331328,3:4697882624}[n]: raise ValueError("unexpected pilot disc")
        if adb("shell",f"if [ -e {dst} ]; then echo exists; else echo absent; fi")=="absent":
            adb("shell",f"cp -n {src} {dst}",timeout=240)
        hashes=[s.split()[0] for s in adb("shell","sha256sum",src,dst,timeout=260).splitlines()]
        if len(hashes)!=2 or hashes[0]!=hashes[1]: raise ValueError("different staged copy")
        report["disc_sha256"]=hashes[0]
        install()
        pid=start(app)
        buttons=ui(app,out,"reinstall")
        if software: tap(app,buttons["vulkan"])
        tap(app,buttons["play installed disc"])
        waitlog(pid,"Boot |Fatal signal|FATAL EXCEPTION",65)
        print(logs(pid)[-500:],flush=True)
        waitlog(pid,f"Field {fields} |Session ended|Fatal signal|FATAL EXCEPTION",200)
        text=logs(pid)
        print(text[-700:],flush=True)
        if f"Field {fields} " not in text: raise RuntimeError("missing field marker")
        report["screen"]=shot(app,out,"before-pause")
        controls=ui(app,out,"controls")
        tap(app,controls["start"])
        if not focus(app): raise RuntimeError("lost foreground before pause")
        adb("shell","input keyevent HOME")
        time.sleep(2)
        paused=logs(pid)
        resumed_field=max(map(int,re.findall(r"Field (\d+) ",paused)))+250
        report["next_after_home"]=resumed_field
        if start(app)!=pid: raise RuntimeError("changed PID after Home")
        waitlog(pid,f"Field {resumed_field} |Session ended|Fatal signal|FATAL EXCEPTION",190)
        report["resumed"]=shot(app,out,"resumed")
        if not focus(app): raise RuntimeError("lost foreground before Back")
        adb("shell","input keyevent BACK")
        waitlog(pid,"card flush returned: Stopped",35)
        report["session"]=logs(pid)
        print(report["session"][-700:],flush=True)
        if f"Field {resumed_field} " not in report["session"].removeprefix(paused).rsplit("Attached Vulkan surface",1)[-1]:
            raise ValueError("no resumed field")
        if report["session"].count("Attached Vulkan surface")<2 and not software:
            raise ValueError("missing second surface")
        if "Vulkan="+str(int(not software))+" audio=1" not in report["session"]:
            raise ValueError("wrong backend")
        adb("shell",f"timeout 20 sh -c 'while pidof {app} >/dev/null; do sleep 0.2; done'",timeout=25)
        new=start(app)
        if new==pid or "play installed disc" not in ui(app,out,"restart"):
            raise ValueError("failed restart")
        adb("shell","input keyevent BACK")
        report["restart"]=new
        report["passed"]=True
    finally:
        if pid:
            (out/"driver.log").write_text(logs(pid))
            if not report.get("passed") and focus(app):
                try:
                    ui(app,out,"unexpected")
                    adb("shell","input keyevent BACK")
                except Exception as error: print(error)
        report["after"]=device(adb)
        (out/"check.json").write_text(json.dumps(report,indent=2))
        check(adb,game,False)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("n",type=int,choices=(2,3))
    p.add_argument("flavor",choices=("preview","personal"))
    p.add_argument("apk",type=Path)
    p.add_argument("--software",action="store_true")
    p.add_argument("--fields",type=int,default=250)
    args=p.parse_args()
    with phone(): run(args.n,args.flavor,args.apk,args.software,args.fields)
