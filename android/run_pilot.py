"""Run one private ARM64 Vulkan pilot on a USB phone. No user save or other app logs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from measure_fields import measure
from timing_report import report
from pass_report import summarize as passes
from wait_report import summarize as waits

def mesh_summary(stats):
    rows=re.findall(r"\[layout-fit\] layout=(\d+) eligible=(\d+) fullrank=(\d+) projected=(\d+)",stats)
    if len(rows)!=4 or {x[0] for x in rows}!=set("0123"):
        raise RuntimeError("incomplete layout audit")
    cache=re.search(r"\[object-cache\] unique=(\d+) hits=(\d+) uploadedHits=(\d+) refused=(\d+)",stats)
    gpu=re.search(r"\[object-gpu\] submitted=(\d+) bytes=(\d+) writes=(\d+) capacity=(\d+)",stats)
    if not cache or not gpu:
        raise RuntimeError("incomplete mesh upload")
    unique,hits,uploaded,refused=map(int,cache.groups())
    submitted,size,writes,capacity=map(int,gpu.groups())
    if unique!=submitted or size!=submitted*888 or size>capacity or uploaded>hits or not (int(bool(submitted))<=writes<=submitted):
        raise RuntimeError("inconsistent mesh counters")
    if any(not (int(e)>=int(r)>=int(p)) for _,e,r,p in rows):
        raise RuntimeError("inconsistent layout counters")
    return dict(unique=unique,hits=hits,already_queued=uploaded,refused=refused,
                upload_bytes=size,writes=writes,projected={k:int(p) for k,_,_,p in rows})

HERE=Path(__file__).resolve().parent
ROUTES=json.loads((HERE / "pilot-routes.json").read_text())
REPOS={"rre":"r-racing-evolution","toca2":"toca-race-driver-2","toca3":"toca-race-driver-3","wrc":"wrc-rally-evolved","sega":"sega-rally-2006"}

def validate(route):
    end=route["limit"]
    assert route["hz"] in (50,60) and 100<=route["start"]<end<=20000
    assert route["start"]%100==end%100==0
    if "moving" in route:
        lo,hi=route["moving"]
        assert route["start"]<=lo<hi<=end and lo%100==hi%100==0
    assert 0<len(route["steps"])<=200
    for start,length,mask in route["steps"]:
        assert 0<=start<end and 0<length<=end-start and 0<mask<=65535

def shortened(route,end):
    if not end: return route
    if end%100 or not route["start"]<end<=route["limit"]: raise ValueError("need a paced endpoint inside the route")
    if route.get("moving",[0,0])[1]>end: raise ValueError("keep the moving interval intact")
    steps=[[a,min(n,end-a),m] for a,n,m in route["steps"] if a<end]
    result=dict(route,limit=end,steps=steps)
    validate(result)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=REPOS)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5037")
    parser.add_argument("--install",action="store_true")
    parser.add_argument("--record",action="store_true")
    parser.add_argument("--raster",action="store_true")
    parser.add_argument("--fast-until",type=int,default=0)
    parser.add_argument("--worker",action="store_true")
    parser.add_argument("--trace",type=int,default=0)
    parser.add_argument("--waits",action="store_true")
    parser.add_argument("--tile",type=int,choices=[4,8,16],default=0)
    parser.add_argument("--strips",type=int,choices=[0,1,2],default=-1)
    parser.add_argument("--point",action="store_true")
    parser.add_argument("--quad",action="store_true")
    parser.add_argument("--native32",action="store_true")
    parser.add_argument("--geometry",action="store_true")
    parser.add_argument("--submit",action="store_true")
    parser.add_argument("--end-at",type=int,default=0)
    parser.add_argument("--frontend",action="store_true",help="Use the diagnostic VIF/VU/GIF build. Exclude from FPS comparisons.")
    parser.add_argument("--mesh",action="store_true",help="WRC exclusion experiment. Deliberately invalid output after 14249.")
    parser.add_argument("--cpu",action="store_true",help="Sample native guest and render threads on CPU in a diagnostic APK.")
    parser.add_argument("--strip-batch",action="store_true",help="Use the private packed strip backend at 1x.")
    parser.add_argument("--batch",action="store_true",help="Use indexed texture planning, dispatch and packed strips.")
    parser.add_argument("--depth",action="store_true",help="Test normalized Z32 on D32Float with --raster.")
    parser.add_argument("--replay",action="store_true",help="Use a private state at the entrance to the race window.")
    parser.add_argument("--sources",action="store_true",help="Replay and correlate VIF sources with transformed strips.")
    parser.add_argument("--texture-cache",choices=("default","off","16","64"),help="Instrument texture reuse in the replay APK.")
    parser.add_argument("--kernel",action="store_true",help="Private VU1 native mesh test")
    args=parser.parse_args()
    if args.frontend and (not args.waits or not args.worker or args.geometry or args.trace or args.record):
        parser.error("frontend requires --worker --waits, single VU producer and no other traces")
    if args.submit and (not args.worker or args.raster or args.trace): parser.error("submit needs the regular worker without tracing")
    if (args.submit or args.native32 or args.quad) and not args.waits: parser.error("use --waits for pipeline verification")
    if args.geometry and not args.worker: parser.error("geometry requires --worker")
    if args.native32 and (args.raster or args.point or args.strips>0): parser.error("native32 needs standard filters without strips or hardware path")
    if args.quad and (args.native32 or args.game=="wrc" or args.raster or args.tile==4 or args.strips>0):
        parser.error("quad needs main backend, tile 8 or 16, no strips or hardware path")
    game=args.game
    route=shortened(ROUTES[game],args.end_at)
    validate(route)
    if not 0<=args.fast_until<=route["start"]-100: parser.error("leave at least 100 paced fields")
    root=HERE.parents[1]/REPOS[game]/"local/android"
    if args.mesh and (game!="wrc" or not args.worker or not args.waits or args.geometry or args.frontend or args.record or args.trace or route["limit"]!=14600):
        parser.error("mesh requires WRC --worker --waits --end-at 14600 and no other diagnostics")
    if args.cpu and (not args.worker or not args.waits or args.geometry or args.frontend or args.mesh or args.record or args.trace):
        parser.error("cpu requires --worker --waits and no other diagnostics")
    if args.strip_batch and (not args.worker or not args.waits or args.cpu or args.frontend or args.mesh or args.raster or args.record or args.trace):
        parser.error("strip-batch requires --worker --waits without other diagnostic builds")
    if args.batch and (not args.worker or not args.waits or args.cpu or args.frontend or args.mesh or args.strip_batch or args.raster or args.record or args.trace):
        parser.error("batch requires --worker --waits without other diagnostic builds")
    if args.depth and (not args.raster or not args.worker or not args.waits or args.cpu or args.frontend or args.mesh or args.strip_batch or args.batch or args.record or args.trace):
        parser.error("depth requires --raster --worker --waits without other diagnostic builds")
    if args.replay and (not args.worker or not args.waits or args.cpu or args.frontend or args.mesh or args.depth or args.strip_batch or args.batch or args.record):
        parser.error("replay requires --worker --waits without other diagnostic builds")
    suffix=next((k for k in ("replay","depth","batch","cpu","mesh","frontend") if getattr(args,k)), "strip" if args.strip_batch else "vk-arm64")
    if args.replay and args.raster: suffix="segments"
    if args.sources:
        if not args.replay or args.raster or args.geometry: parser.error("sources requires --replay with one VU producer")
        suffix="source"
    if args.kernel:
        if game!="wrc" or suffix!="replay" or not args.native32: parser.error("kernel requires WRC replay with native32")
        suffix="kernel"
    apk=root/(game+"-"+suffix+".apk")
    out=root/time.strftime("run-%Y%m%d-%H%M%S")
    out.mkdir()
    def adb(*cmd,timeout=60):
        return sp.check_output([args.adb,"-P",args.port,"-d",*map(str,cmd)],text=True,errors="replace",timeout=timeout).strip()
    package="org.pipeknight."+game+".pilot"
    if args.install:
        if "Success" not in adb("install","-r",apk,timeout=120): raise RuntimeError("installation failed")
    path=adb("shell","pm","path",package).removeprefix("package:")
    if not re.fullmatch(r"/data/app/[a-zA-Z0-9_=.~+/\-]+/base\.apk",path): raise ValueError("unexpected apk path")
    digest=hashlib.sha256(apk.read_bytes()).hexdigest()
    if digest!=adb("shell","sha256sum",path).split()[0]: raise ValueError("different APK installed")
    print(game,digest,out.name,flush=True)
    base="/sdcard/Android/data/"+package+"/files/"
    adb("shell","test","-s",base+"Disc.iso")
    cmd=["shell","am","instrument","-w"]
    for k,v in dict(limit=route["limit"],pad=",".join(str(i) for t in route["steps"] for i in t),
                    record=int(args.record),raster=int(args.raster),worker=int(args.worker),trace=args.trace,tile=args.tile,strips=args.strips,point=int(args.point),quad=int(args.quad),native32=int(args.native32),geometry=int(args.geometry),submit=int(args.submit),waits=int(args.waits),fastUntil=args.fast_until).items():
        cmd.extend(["-e",k,str(v)])
    if args.texture_cache:
        if suffix!="replay": parser.error("texture test requires the compute --replay build")
        cmd.extend(["-e","textureStats","1","-e","noTextureCache",str(int(args.texture_cache=="off"))])
        if args.texture_cache.isdigit(): cmd.extend(["-e","textureMiB",args.texture_cache])
    cmd.append(package+"/org.pipeknight.mobile.Probe")
    (out/"run.json").write_text(json.dumps(dict(command=cmd,apk=digest,frontend=args.frontend,variant=suffix)))
    result=adb(*cmd,timeout=1800)
    (out/"result.txt").write_text(result)
    print(result,flush=True)
    pid=re.search(r"INSTRUMENTATION_RESULT: pid=(\d+)",result)
    if not pid: raise RuntimeError("No matching probe process")
    log=adb("logcat","-d","--pid="+pid[1],"-s","PS2Pilot:I")
    (out/"timing.log").write_text(log)
    if "INSTRUMENTATION_CODE: 0" not in result or "result=frame limit reached" not in result:
        raise RuntimeError("unexpected guest stop")
    if "renderer Vulkan" not in log or "direct=1" not in log: raise RuntimeError("no direct Vulkan surface")
    if args.geometry and not all(s in log for s in ("Geometry worker online","Geometry worker joined")):
        raise RuntimeError("geometry worker not verified")
    for field in [route["limit"]-1,*range((route["start"]//500)*500,route["limit"],500)]:
        filename="test-"+str(field)+".png"
        adb("pull",base+filename,out/filename)
    if args.waits:
        adb("pull",base+"runtime-waits.txt",out/"runtime-waits.txt")
        stats=(out/"runtime-waits.txt").read_text(errors="replace")
        if args.texture_cache and "[texture-trial] cache="+("off" if args.texture_cache=="off" else "default") not in stats:
            raise RuntimeError("unverified texture test")
        if args.texture_cache and args.texture_cache.isdigit() and "[texture-budget] MiB="+args.texture_cache not in stats:
            raise RuntimeError("unsupported texture budget")
        if "[cutout]" in stats: print("Approximate alpha discard trial. Do not count as gameplay.")
        if args.replay:
            marker=re.search(r"\[state\] (saved|loaded) frame (\d+)",stats)
            if not marker: raise RuntimeError("no QA checkpoint")
            print(marker[0])
        if args.kernel:
            rows=re.findall(r"\[native-strip\] [^\n]+",stats)
            if not rows: raise RuntimeError("no mesh execution")
            print(rows[-1])
            counters=dict((k,int(v)) for k,v in re.findall(r"(\w+)=(\d+)",rows[-1]))
            if "[native-diff]" in stats or counters.get("failed")!=0: raise RuntimeError("VU state differs")
            if not all(counters.get(k) for k in ("eligible","hits","vertices")):
                raise RuntimeError("no verified mesh reuse")
            if counters["checked"]:
                print("Shadow comparisons only. Do not compare speed.")
                return
        if args.sources:
            row=re.search(r"\[source\] [^\n]+",stats)
            if not row: raise RuntimeError("missing source correlation")
            print("Diagnostic only.",row[0])
            print("Mesh audit (no draw replacement)",mesh_summary(stats))
            return
        if (args.depth or suffix=="segments") and "[mobile-z]" not in stats: raise RuntimeError("missing Z32 trial")
        if "[joined]" in stats: print("Exclusion test only. Overlap safeguards disabled. Do not count as gameplay.")
        if args.strip_batch and "[strip-batch]" not in stats: raise RuntimeError("no recognized strip")
        if args.cpu:
            if not all(f"[sample-{i}]" in stats for i in (0,1)): raise RuntimeError("CPU sampling unavailable")
            print("CPU samples collected. Do not compare FPS.")
            return
        if args.mesh:
            for f in (14240,14290):
                name=f"test-{f}.png"
                adb("pull",base+name,out/name)
            if "[mesh-end]" not in stats or "field=14400 mode=3" not in stats: raise RuntimeError("no exclusion report")
            print("Diagnostic only. Output after 14249 is invalid. No gameplay rates.")
            return
        if args.frontend and "[arch-summary]" not in stats:
            raise RuntimeError("no VU profile. Check APK, end field and route")
        if args.quad and "[gpu] Mobile coarse shading 1" not in stats: raise RuntimeError("no coarse pipeline")
        if args.submit and "on the submit thread" not in stats: raise RuntimeError("no asynchronous Vulkan submissions")
        if args.native32 and "[gpu] native-scale 32-bit color" not in stats: raise RuntimeError("no native32 pipeline")
        if args.frontend:
            from frontend_summary import analyze
            summary=analyze(stats)
            print("Diagnostic only. Do not compare FPS.",{k:v for k,v in summary.items() if k!="entries"})
            print("Inspect checkpoints for actual driving before interpreting the profile.")
            return
        print(waits(stats.splitlines(),route["start"],route["limit"]))
    if args.trace:
        adb("pull",base+"passes.txt",out/"passes.txt")
        print("Synchronous pass profiling enabled. Do not compare this run as normal gameplay.")
    print(measure(log.splitlines(),route["start"],route["limit"],route["hz"]))
    if "timing field=" in log:
        timing=report(log.splitlines(),route["start"],route["limit"])
        print(timing)
        if "moving" in route:
            print("Moving segment",report(log.splitlines(),*route["moving"]))
        if args.trace:
            if not (timing["gpu_tick_ns"] or 0)>0: raise ValueError("missing timestamp calibration")
            totals=passes((out/"passes.txt").read_text().splitlines())
            if totals["first"]!=args.trace: raise ValueError("unexpected trace window")
            print(totals)
    print("Inspect checkpoints for actual driving before accepting timing.")

if __name__=="__main__":
    main()
