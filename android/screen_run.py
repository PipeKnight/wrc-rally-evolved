"""AAudio + Activity benchmark on one awake, unlocked Android test phone."""
import argparse
from pathlib import Path
import re
import subprocess as sp
import time
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from run_pilot import HERE,REPOS,ROUTES
from verify_install import check
from timing_report import report

def audio_window(data, start, end):
    rows=[tuple(map(int,m)) for m in re.findall(r"PS2Pilot\s*: sound field=(\d+) xruns=(-?\d+) delta=(-?\d+)",data)]
    window=[(f,x) for f,x,_ in rows if start<=f<=end]
    if [f for f,_ in window]!=list(range(start,end+1,100)): return None
    if any(x<0 for f,x in window) or any(b[1]<a[1] for a,b in zip(window,window[1:])): return None
    return window[-1][1]-window[0][1]

def run(game,adb,install=False,small=False,geometry=False,native32=False,mesh_play=False):
    pkg="org.pipeknight."+game+".pilot"
    if "showing=false" not in adb("shell","dumpsys","window","policy") or "mWakefulness=Awake" not in adb("shell","dumpsys","power"):
        raise RuntimeError("The test phone must be unlocked and awake.")
    if any(adb("shell","pidof","org.pipeknight."+g+".pilot","||","true") for g in REPOS):
        raise RuntimeError("Pilot already running")
    check(adb,game,install,mesh_play)
    out=HERE.parents[1]/REPOS[game]/"local/android"/time.strftime("screen-%Y%m%d-%H%M%S")
    out.mkdir()
    print(out.name,flush=True)
    adb("shell","test","-s","/sdcard/Android/data/"+pkg+"/files/Disc.iso")
    start=adb("shell","am","start","-W","-n",pkg+"/org.pipeknight.mobile.Pilot","--ez","qa","true",
              "--ez","drive","true","--ez","benchmark","true",
              "--ez","native32","true" if native32 else "false","--ez","geometry","true" if geometry else "false","--ez","nativeSurface","true" if small else "false")
    if "Status: ok" not in start: raise RuntimeError(start)
    pid=adb("shell","pidof",pkg)
    assert pid.isdecimal()
    log=out/"timing.log"
    print("pid",pid,flush=True)
    with log.open("wb") as target:
        reader=sp.Popen([*adb.prefix,"logcat","--pid="+pid,"-s","PS2Pilot:I"],stdout=target)
        try:
            for _ in range(240):
                time.sleep(4)
                if adb("shell","pidof",pkg,"||","true")!=pid:break
            else: raise RuntimeError("Benchmark did not stop in 16 min")
        finally:
            reader.terminate()
            reader.wait(timeout=10)
    data=log.read_text(errors="replace")
    if "halt frame limit reached" not in data or "Vulkan render worker online" not in data or "direct=1" not in data:
        raise RuntimeError("No direct Vulkan worker finish. Inspect this run.")
    if geometry and not all(s in data for s in ("Geometry worker online","Geometry worker joined")):
        raise RuntimeError("geometry worker not verified")
    print(re.findall(r"AAudio .*",data)[-1:])
    route=ROUTES[game]
    print("Race AAudio xruns",audio_window(data,route["start"],route["limit"]))
    print(report(data.splitlines(),route["start"],route["limit"]))
    if "moving" in route:
        print("Moving segment",report(data.splitlines(),*route["moving"]))
        print("Moving AAudio xruns",audio_window(data,*route["moving"]))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("game",choices=ROUTES)
    p.add_argument("--adb",default="adb")
    p.add_argument("--port",default="5037")
    p.add_argument("--install",action="store_true")
    p.add_argument("--mesh-play",action="store_true",help="Verify and run the standalone native geometry pilot")
    p.add_argument("--small",action="store_true")
    p.add_argument("--geometry", action="store_true")
    p.add_argument("--native32",action="store_true",help="Request full-rate 32-bit shading on a compatible build")
    args=p.parse_args()
    def adb(*cmd):
        return sp.check_output([*adb.prefix,*map(str,cmd)],text=True,errors="replace",timeout=120).strip()
    adb.prefix=[args.adb,"-P",args.port,"-d"]
    run(args.game,adb,args.install,args.small,args.geometry,args.native32,args.mesh_play)
