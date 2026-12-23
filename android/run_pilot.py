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
import pilot_manifest
import rig_route
from tokyo import REPOS as TOKYO,moving_route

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
REPOS.update(TOKYO)

def pull_batch(adb,base,out,names):
    """Fetch a completed probe's files and check each remote name, order and digest."""
    if not names or len(set(names))!=len(names) or any((out/name).exists() for name in names):
        raise ValueError("ambiguous probe file set")
    remote=[base+name for name in names]
    adb("pull",*remote,out,timeout=240)
    lines=adb("shell","sha256sum",*remote,timeout=90).splitlines()
    hashes={}
    for name,line in zip(names,lines,strict=True):
        hashes[name]=pilot_manifest.file_hash(out/name)
        if line.split()!=[hashes[name],base+name]:
            raise ValueError("probe transfer mismatch: "+name)
    return hashes


def pull_minute_images(adb,base,out,shots):
    if any(out.glob("*.png")): raise ValueError("ambiguous minute screenshot set")
    pull_batch(adb,base,out,[f"test-{f}.png" for f in shots])


def pull_sound_journals(adb,base,out,*,exact,clock,cpu,audio):
    """Collect all text journals, including the empty ImageReader marker, after release."""
    extra={}
    if exact: extra["surface_sha256"]="rig-surface.txt"
    if clock: extra["clock_sha256"]="toca-race-clock.txt"
    if cpu: extra["cpu_sha256"]="toca-cpu.txt"
    if audio: extra["sha256"]="toca-sound.txt"
    files=["runtime-waits.txt","rig-fields.txt","rig-polls.txt","rig-images.txt",*extra.values()]
    hashes=pull_batch(adb,base,out,files)
    return {key:hashes[name] for key,name in extra.items()}


def validate(route):
    end=route["limit"]
    assert route["hz"] in (50,60) and 100<=route["start"]<end<=(40700 if "axis" in route else 20000)
    assert route["start"]%100==end%100==0
    if "moving" in route:
        lo,hi=route["moving"]
        assert route["start"]<=lo<hi<=end and lo%100==hi%100==0
    assert 0<len(route["steps"])<=200
    for start,length,mask in route["steps"]:
        assert 0<=start<end and 0<length<=end-start and 0<mask<=65535
    for start,length,axis,value in route.get("axis",[]):
        assert 0<=start<end and 0<length<=end-start and axis==2 and 0<=value<=255

def shortened(route,end):
    if not end: return route
    if end%100 or not route["start"]<end<=route["limit"]: raise ValueError("need a paced endpoint inside the route")
    if route.get("moving",[0,0])[1]>end: raise ValueError("keep the moving interval intact")
    steps=[[a,min(n,end-a),m] for a,n,m in route["steps"] if a<end]
    result=dict(route,limit=end,steps=steps)
    if "shots" in route: result["shots"]=[f for f in route["shots"] if f<=end]
    validate(result)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=REPOS)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5037")
    parser.add_argument("--stage",type=Path,help="Private staging directory for EE/VU archive digests")
    parser.add_argument("--rig",action="store_true",help="Private timing and controller probe")
    parser.add_argument("--dtm",action="store_true",help="Hockenheim Free Race with the local laps01 recording")
    parser.add_argument("--osc",action="store_true",help="Oschersleben World Tour, fixed clock and checkpoint 5100")
    author=parser.add_mutually_exclusive_group()
    author.add_argument("--drive",action="store_true",help="Author a new DTM input recording from the phone's trajectory")
    author.add_argument("--inputs",type=Path,help="Replay a previously authored rig-recorded.txt without assistance")
    parser.add_argument("--offset",type=int,default=0,help="Shift driving input relative to the starting lights")
    parser.add_argument("--rig-state",choices=("save","load"),help="Private 8000 (DTM) or 5100 (World Tour) checkpoint")
    parser.add_argument("--clean",action="store_true",help="Time the rig without screenshots, traces or wait instrumentation")
    parser.add_argument("--tokyo-moving",action="store_true",help="Stop after the Tokyo steering window, no screenshots")
    pixel_trial=parser.add_mutually_exclusive_group()
    pixel_trial.add_argument("--tokyo-trace",help="Private Drift 2 or Zero pixel trace APK digest, with screenshots")
    pixel_trial.add_argument("--tokyo-folded",help="Private Drift 2 complement experiment, complete cold route")
    pixel_trial.add_argument("--tokyo-joined",help="Archived FIFO reader with graphics totals after worker shutdown")
    parser.add_argument("--sample",type=int,default=0,help="Collect eight fields of GIF input (diagnostic)")
    parser.add_argument("--bench",type=int,default=0,help="Replay prepared GPU commands at this local vblank")
    parser.add_argument("--timeline",action="store_true",help="Capture the 100-field queue and GPU timeline without screenshots")
    parser.add_argument("--flight",type=int,choices=(1,2),default=2,help="Timeline: pending pictures after post_present returns")
    parser.add_argument("--motegi",type=int,choices=range(4),help="RRE offscreen, ImageReader, SurfaceView or SurfaceView with audio")
    parser.add_argument("--motegi-detail",action="store_true",help="RRE GPU intervals and SurfaceFlinger diagnostics")
    parser.add_argument("--motegi-background",action="store_true",help="separate RRE offscreen/reader diagnostic without an activity")
    parser.add_argument("--motegi-archive",help="SHA-256 of a private Motegi test APK")
    parser.add_argument("--handoff",type=int,choices=(16,64),default=16,help="Timeline: ring publication threshold in KiB")
    parser.add_argument("--group-gif",action="store_true",help="Timeline: hold consecutive GIF posts until the threshold or a non-GIF post")
    parser.add_argument("--floor",choices=("record","normal","sink","parsed"),help="Private CPU exclusion experiment")
    parser.add_argument("--gs-capture",action="store_true",help="Save an ordered GS stream and per-picture readbacks for headless replay")
    parser.add_argument("--gs-first",type=int,choices=(5480,6100,9350,10800,11020,14460),help="Additional TOCA, Sega or WRC window")
    parser.add_argument("--sega-fifo",type=int,choices=range(4),help="Z24 coalescing (1) and adaptive submit (2)")
    parser.add_argument("--sega-epoch",type=int,choices=(1700000000,1700000041))
    parser.add_argument("--wrc-matrix",type=int,choices=range(8),help="WRC integer culling (1), native bounds (2), native leaf (4)")
    parser.add_argument("--wrc-check",type=Path,help="Compare the live producer with this verified PGS1 oracle in place")
    parser.add_argument("--wrc-trace",action="store_true",help="Trace VIF1 through GPU submission in the two WRC windows")
    parser.add_argument("--wrc-stage",action="store_true",help="WRC SS1 pose and camera telemetry on the 13900 checkpoint")
    parser.add_argument("--wrc-pass",type=int,choices=range(6),help="SS1 fixed-tape scene raster experiment")
    parser.add_argument("--wrc-wire",type=int,choices=range(6),help="SS1 ordered queue: control, shadow, compact, fallback or CPU profiles")
    parser.add_argument("--wire-archive",help="SHA-256 of a private SS1 compact transport APK")
    parser.add_argument("--wire-reader",choices=("mailbox","fifo","mailbox-hold","fifo-hold"))
    parser.add_argument("--wrc-upload",type=int,choices=(0,1),help="SS1 upload eviction: stock or overlap only")
    parser.add_argument("--wire-clock",type=int,choices=(14320,14460,14800),help="SS1 diagnostic GPU timestamps for eight live fields")
    parser.add_argument("--wrc-camera",type=int,choices=(256,4096),help="Send L2 or Triangle at 14301–14310")
    parser.add_argument("--ss1-view",type=int,choices=(0,1),help="Capture the fixed SS1 tape and trace at 14800")
    parser.add_argument("--vu-probe",action="store_true",help="Diagnostic VU1 dispatch table and unregistered program images")
    parser.add_argument("--vu-shadow",action="store_true",help="Check every compiled World Tour lighting dispatch against run_fast")
    parser.add_argument("--joint-vu",action="store_true",help="Verify the corrected World Tour P/Q archive in the live build")
    parser.add_argument("--vu-arm",type=int,choices=(0,1),help="Ordered build with dual control and NEON VU archives")
    parser.add_argument("--vu-clock",type=int,help="Cold World Tour VU1 probe with a fixed RTC epoch")
    parser.add_argument("--vu-exact",action="store_true",help="Use GS recorder download policy in the clock probe")
    parser.add_argument("--ordered",type=int,choices=range(64),help="Private ordered geometry build and runtime mode")
    parser.add_argument("--ordered-archive",help="Pin an ordered APK by its full SHA-256")
    parser.add_argument("--toca-sound",type=int,choices=(2,3),help="Foreground TOCA SurfaceView without/with AAudio")
    parser.add_argument("--toca-minute",action="store_true",help="Pinned one-minute foreground recording and matching APK")
    parser.add_argument("--toca-endurance",type=int,choices=(60,1200),help="Use a separate fixed long-grid recording")
    parser.add_argument("--toca-lost",action="store_true",help="Inject a lost swap chain in the silent control")
    parser.add_argument("--toca-core",choices=("auto","7"),help="Compare the serial EE producer on its original mask or core 7")
    parser.add_argument("--toca-unpack",choices=("0","1"),help="Use the matched stock or specialized VIF1 decoder")
    parser.add_argument("--toca-leaf",choices=("0","1"),help="Compare the original and tested VU1 packet function")
    parser.add_argument("--toca-path1",choices=("0","1"),help="Use the matched stock or silent PATH1 scanner")
    parser.add_argument("--toca-group",choices=("0","1"),help="Publish serial GIF traffic immediately or in held batches")
    parser.add_argument("--toca-hint",choices=("0","1"),help="Compare the serial producer with and without Android performance hints")
    parser.add_argument("--toca-role",choices=("0","1"),help="Compare serial VIF1 and render-ring role queries")
    parser.add_argument("--toca-ram",choices=("0","1"),help="Compare stock and direct generated EE memory access")
    parser.add_argument("--toca-bundle",choices=("0","1"),help="Compare stock and complete adjacent VIF1 commands")
    parser.add_argument("--sound-detail",action="store_true",help="Field audio and layer probes, followed by endpoint calibration")
    parser.add_argument("--ee-level",choices=("O1","O3","stock"),help="Match both WRC EE archives; use stock for Motegi")
    parser.add_argument("--floor-core",type=int,choices=(-1,3,4,5,6,7),help="Sample clocks with an unpinned (-1) or pinned producer")
    parser.add_argument("--plan",type=Path,help="Directory of the matching --floor record run")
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
    if (args.submit or args.native32 or args.quad) and not (args.waits or args.clean or args.timeline or args.floor or args.gs_capture): parser.error("use --waits for pipeline verification")
    if args.geometry and not args.worker: parser.error("geometry requires --worker")
    if args.native32 and (args.raster or args.point or args.strips>0): parser.error("native32 needs standard filters without strips or hardware path")
    if args.quad and (args.native32 or args.game=="wrc" or args.raster or args.tile==4 or args.strips>0):
        parser.error("quad needs main backend, tile 8 or 16, no strips or hardware path")
    game=args.game
    tokyo=game in TOKYO
    if args.tokyo_joined is not None and (not tokyo or not args.native32 or args.submit or not args.tokyo_joined):
        parser.error("use the Tokyo FIFO archive with --native32 and no submit thread")
    if args.tokyo_moving and not tokyo: parser.error("use --tokyo-moving with a Tokyo pilot")
    pixel_digest=args.tokyo_trace if args.tokyo_trace is not None else args.tokyo_folded
    if pixel_digest is not None and (game not in ("txrd2","txrz") or args.tokyo_folded and game!="txrd2"
            or not args.waits or not args.native32 or args.tokyo_moving or args.clean
            or args.fast_until!={"txrd2":9100,"txrz":12300}[game] or not re.fullmatch("[0-9a-f]{64}",pixel_digest)):
        parser.error("use the archived Tokyo diagnostic with --native32 --waits and its fixed fast prefix")
    if tokyo:
        import tokyo_device
        if (not args.rig or not args.worker or not args.stage or args.timeline or args.sample or args.bench
                or args.end_at or args.replay or args.record or args.rig_state or args.geometry):
            parser.error("use the Tokyo disc route with --stage --rig --worker and --waits or --clean")
        core,ROUTES[game],vectors=tokyo_device.selection(game,args.stage)
        if args.tokyo_trace: ROUTES[game]=tokyo_device.trace_route(core)
        if args.tokyo_moving:
            if args.clean==args.waits: parser.error("select either wait diagnostics or clean Tokyo timing")
            ROUTES[game]=moving_route(core)
    motegi=args.motegi is not None
    rre_probe=game=="rre" and bool(args.floor or args.gs_capture or args.timeline)
    if rre_probe and (motegi or not args.stage or args.fast_until!=5500 or args.end_at or
                      args.floor_core is not None or args.flight!=2 or args.handoff!=16 or args.group_gif):
        parser.error("use the unmodified cold Motegi control with --stage --fast-until 5500")
    if motegi or args.motegi_detail or args.motegi_background:
        import motegi_device
        if (game!="rre" or not motegi or not args.rig or not args.worker or not args.native32 or not args.stage
                or args.fast_until!=5500 or args.timeline or args.end_at or args.sample or args.bench
                or args.motegi_detail and not args.clean or args.motegi_background and args.motegi>=2):
            parser.error("use the fixed 5500 Motegi worker probe; --motegi-detail requires --clean without screenshots")
    fifo=args.sega_fifo is not None
    sega_window=args.gs_first in (10800,11020)
    if (fifo or sega_window or args.sega_epoch) and not (game=="sega" and args.rig and args.worker and args.native32 and args.stage
            and args.fast_until==9400 and not args.end_at and not args.sample and not args.bench and not args.timeline
            and (sega_window and not fifo and args.gs_capture and args.sega_epoch==1700000000
                 or fifo and args.sega_epoch and not args.gs_capture and not args.gs_first)):
        parser.error("use the Sega 9400 control with --sega-epoch and either FIFO switches or a fixed capture")
    matrix=args.wrc_matrix is not None
    views=args.ss1_view is not None
    wire=args.wrc_wire is not None
    if args.wrc_upload is not None and (args.wrc_wire!=0 or not args.wire_archive or
            args.wire_reader!="fifo" or args.wire_clock or args.wrc_pass not in (0,4)):
        parser.error("compare SS1 uploads with the FIFO reader, original packets and fixed raster path")
    if args.wire_reader and (not wire or args.wire_reader!="fifo" and
            (not args.clean or args.wrc_wire or args.wrc_pass or args.wire_clock or args.end_at!=14600)):
        parser.error("reader challenge requires the clean unmodified SS1 straight control")
    if args.wire_clock and (not args.clean or args.wrc_wire not in (0,2) or args.wrc_check
                            or args.wire_clock==14800 and args.end_at!=14900):
        parser.error("select an available window with --clean --wrc-wire 0 or 2")
    if wire and (args.wrc_pass is None or args.wrc_wire in (1,3) and not args.wrc_check or
                 args.wrc_wire>=4 and not args.clean or bool(args.wrc_check)!=args.waits):
        parser.error("use --wrc-pass and a fixed tape; pair --waits with a read-only --wrc-check oracle")
    if args.wrc_pass is not None and (not args.wrc_stage or not args.inputs or args.drive or args.wrc_camera or views):
        parser.error("use --wrc-pass only with --wrc-stage and a fixed tape")
    if views and not (args.gs_capture and args.wrc_stage and args.inputs and not args.wrc_camera
                      and args.end_at==14900 and not args.gs_first):
        parser.error("use --ss1-view with --gs-capture and the fixed 14900 SS1 tape for this view")
    if args.wrc_stage:
        import wrc_stage
        if (not matrix or args.wrc_matrix!=7 or args.end_at not in (14600,14900)
                or (args.wrc_check and not wire) or args.wrc_trace or args.offset or args.osc or args.dtm
                or args.clean and (not args.inputs or args.wrc_camera) or args.gs_capture!=views):
            parser.error("use the dedicated SS1 checkpoint probe with --wrc-matrix 7 and fixed inputs for timing")
    elif args.wrc_camera: parser.error("use --wrc-camera with --wrc-stage")
    if matrix:
        if not (game=="wrc" and args.rig and args.worker and args.geometry and args.native32 and args.stage
                and (args.end_at==14600 or args.wrc_stage) and args.fast_until==12900 and (args.waits or args.clean or views)) or any((
                args.floor,args.timeline,args.gs_capture and not views,args.sample,args.bench,args.rig_state,args.dtm)):
            parser.error("use the WRC checkpoint, both workers and the original 14600 route")
        if (args.wrc_check or args.wrc_trace) and not args.waits: parser.error("run WRC diagnostics separately with --waits")
    elif args.wrc_check or args.wrc_trace: parser.error("select the WRC matrix controls first")
    if args.osc and (game!="toca3" or not args.rig or not args.rig_state or args.dtm or args.offset
            or args.end_at or args.fast_until!=4500 or args.sample or args.bench):
        parser.error("use --osc with toca3 --rig --rig-state save|load --fast-until 4500")
    if args.dtm and game!="toca2": parser.error("use --dtm with toca2")
    second=args.gs_first==14460
    turn=args.gs_first==9350
    if turn and not (args.gs_capture and args.dtm and args.inputs and args.rig_state=="load" and args.fast_until==7700):
        parser.error("use the recorded Hockenheim turn with --gs-capture --dtm --rig-state load --fast-until 7700")
    if second and (game!="wrc" or not args.gs_capture or args.fast_until!=12900):
        parser.error("use the second WRC window from checkpoint 13900")
    if args.gs_first and not (second or turn or sega_window) and not (args.gs_capture and args.osc and args.rig_state=="load" and not args.inputs):
        parser.error("use --gs-first with the original --osc --rig-state load --gs-capture input")
    if args.gs_capture and args.osc and not args.gs_first: parser.error("choose the World Tour oracle with --gs-first")
    checkpoint,filename=(5100,"rig-osc-5100.state") if args.osc else (8000,"rig-dtm-8000.state")
    if args.timeline:
        if not (args.rig and args.native32) or any((args.clean,args.waits,args.sample,args.bench,args.drive,args.end_at)):
            parser.error("timeline needs --rig --native32 and no other diagnostic mode")
        if args.dtm and (not args.inputs or args.rig_state!="load"):
            parser.error("use the fixed recording and loaded checkpoint for the DTM timeline")
        if args.osc and args.ordered is None:
            parser.error("use the ordered timeline build for World Tour")
    elif (args.flight!=2 and not motegi) or args.handoff!=16 or args.group_gif:
        parser.error("queue controls require --timeline")
    if args.floor:
        if not (args.rig and args.worker and args.native32 and args.stage and args.ee_level) or any((
                args.clean,args.waits,args.timeline,args.sample,args.bench,args.drive,args.replay,args.kernel)):
            parser.error("floor requires --stage --ee-level --worker --rig --native32 without other diagnostics")
        if (args.floor=="record")!= (args.plan is None): parser.error("only replays need --plan")
        if (game=="rre")!=(args.ee_level=="stock"): parser.error("use the stock EE archive only for RRE")
        if game=="wrc":
            if not args.geometry or args.dtm or args.end_at!=14600: parser.error("use the WRC --geometry --end-at 14600 control")
        elif not rre_probe and (game!="toca2" or not args.dtm or not args.inputs or args.rig_state!="load"):
            parser.error("use the fixed TOCA 2 recording and loaded checkpoint")
    elif args.ee_level or args.plan or args.floor_core is not None: parser.error("use --floor for the paired EE probe")
    if args.gs_capture:
        if not (args.stage and args.rig and args.worker and args.native32) or any((
                args.floor,args.clean,args.timeline,args.sample,args.bench,args.drive,args.waits,args.replay)):
            parser.error("capture needs --stage --rig --worker --native32 without other diagnostics")
        if game=="toca2":
            if not (args.dtm and args.inputs and args.rig_state=="load"): parser.error("use the fixed DTM recording")
        elif game=="wrc":
            if not args.geometry or args.dtm or (args.end_at!=14600 and not views): parser.error("use the WRC coverage control")
        elif game not in ("toca3","sega","rre") or args.dtm or args.end_at: parser.error("use the full control route")
    if args.ordered is not None and (not all((args.stage,args.rig,args.dtm or args.osc,args.native32,
            args.inputs,args.rig_state=="load")) or any((args.gs_capture,args.floor,args.sample,args.bench))):
        parser.error("ordered geometry needs the fixed native32 TOCA steering control")
    sound=args.toca_sound is not None
    grid=None
    if (sound or args.sound_detail or args.toca_minute or args.toca_lost or args.toca_endurance or
            args.toca_core or args.toca_unpack or args.toca_leaf or args.toca_path1 or args.toca_group or args.toca_hint or
            args.toca_role or args.toca_ram or args.toca_bundle):
        import motegi_device
        import toca_affinity
        from sound_audit import (GRID_APKS,TIMED,SPLIT_APKS,SAMPLE_APKS,LEGACY_APKS,MINUTE_TAPES,PLACE_APKS,
                                 PRESENT_APKS,PRESENT_ARMS,SERIAL,SELECTOR,ORIGIN_APKS,minute_apk)
        if args.toca_endurance:
            from toca_grid import Grid
            if (args.toca_minute or game not in GRID_APKS or args.ordered_archive!=GRID_APKS[game] or
                    args.geometry or args.ordered is None or args.toca_endurance==1200 and
                    (not args.clean or args.toca_sound!=3 or args.sound_detail or args.toca_lost)):
                parser.error("use the dedicated serial grid APK; 1200 seconds requires clean game audio")
            grid=Grid(game,args.stage,args.toca_endurance)
            checkpoint,filename=grid.checkpoint,grid.filename
            args.toca_minute=True
        elif args.ordered_archive in GRID_APKS.values():
            parser.error("use the selected long grid with --toca-endurance")
        exact_sound=game in PRESENT_APKS and (minute_apk(game,args.ordered_archive) if args.toca_minute
                                              else args.ordered_archive==PRESENT_APKS[game])
        oracle=args.toca_minute and args.ordered==0 and args.toca_sound==2 and args.waits and not args.clean
        place=game in toca_affinity.APKS and args.ordered_archive==toca_affinity.APKS[game]
        if args.ordered_archive in PLACE_APKS.values():
            parser.error("use the diagnostic placement build for new trials")
        serial=next((k for k,builds in SERIAL.items() if game in builds and builds[game]==args.ordered_archive),None)
        selectors={k:getattr(args,"toca_"+k) for k in set(SELECTOR.values())}
        if ({k for k,v in selectors.items() if v is not None}!=({SELECTOR[serial]} if serial else set()) or
                serial and (not args.toca_minute or args.geometry or
                            (selectors[SELECTOR[serial]]!="0" if oracle else args.toca_sound!=3))):
            parser.error("use the dedicated serial APK and the stock producer for the silent oracle")
        samples=game in SAMPLE_APKS and args.ordered_archive in (SAMPLE_APKS[game],ORIGIN_APKS[game])
        if samples and not (oracle or args.toca_sound==3 and (args.waits or args.sound_detail)):
            parser.error("CPU samples require a silent oracle, audible verification or detailed profile")
        if (place!=bool(args.toca_core) or place and (not args.toca_minute or args.geometry or
                (args.toca_core!="auto" if oracle else args.toca_sound!=3))):
            parser.error("placement requires the serial minute APK and a default silent oracle")
        if (not sound or game not in ("toca2","toca3") or args.timeline
                or not exact_sound and (args.toca_minute or args.ordered_archive!=LEGACY_APKS[game])
                or args.joint_vu!=(game=="toca3") or args.flight!=2 or args.drive
                or args.toca_lost and (not oracle or not (grid or place or serial or samples) and args.ordered_archive!=SPLIT_APKS[game])
                or args.geometry and (not args.toca_minute or args.ordered_archive!=SPLIT_APKS[game]
                                      or args.toca_sound!=3 or oracle)
                or not oracle and args.ordered!=PRESENT_ARMS[game][int(exact_sound)]
                or args.fast_until!=(7700 if game=="toca2" else 4500)
                or args.toca_minute and (args.clean==args.waits or not args.inputs or
                    pilot_manifest.file_hash(args.inputs)!=(grid.sha if grid else MINUTE_TAPES[game]))
                or args.sound_detail and (not args.clean or args.toca_sound!=3)):
            parser.error("use the archived steering sound pilot; detail requires AAudio without PNG reads")
    if args.ordered==36 and (game!="toca3" or not args.osc or not args.joint_vu or args.timeline or not args.ordered_archive):
        parser.error("use the archived corrected World Tour build for the ring experiment")
    if args.ordered in range(37,64) and (not args.ordered_archive or args.timeline or
            (args.ordered in (39,42,45,47,48,50,52,54,56,57,61))!=(game=="toca3") or args.joint_vu!=(game=="toca3")):
        parser.error("use the archived matched build and the correct steering producer")
    if args.vu_arm is not None and (args.ordered!=12 or not args.ordered_archive or args.timeline
                                   or args.joint_vu!=(game=="toca3")):
        parser.error("use mode 12 from the dual VU archive, with --joint-vu on TOCA 3")
    if args.vu_exact and args.vu_clock is None: parser.error("--vu-exact requires --vu-clock")
    if args.vu_clock is not None:
        if (game!="toca3" or not args.vu_probe or args.osc or args.fast_until!=4500
                or not 0<args.vu_clock<2**31):
            parser.error("use the cold TOCA 3 --vu-probe --fast-until 4500 route")
    if args.vu_shadow and (not (args.joint_vu and args.native32 and args.worker and args.waits)
            or any((args.vu_probe,args.gs_capture,args.timeline,args.drive,args.clean,args.record,args.geometry))
            or args.ordered is not None):
        parser.error("use the fixed --osc --joint-vu --native32 control with --worker --waits")
    if args.vu_probe:
        if (game not in ("toca2","toca3") or not all((args.rig,args.stage,args.native32,args.waits))
            or any((args.gs_capture,args.floor,args.timeline,args.clean,args.sample,args.bench,args.drive,args.end_at))
            or args.ordered is not None or (game=="toca2" and not (args.dtm and args.inputs and args.rig_state=="load"))
            or (game=="toca3" and args.dtm)):
            parser.error("VU dispatch trace requires the fixed TOCA control, --stage --rig --native32 --worker --waits")
    no_images=bool(args.clean or args.timeline or args.floor or args.gs_capture or args.tokyo_moving)
    if (args.dtm or args.clean or args.sample or args.bench or args.rig_state or args.offset) and not args.rig:
        parser.error("use --rig for the private timing probe")
    if (args.rig_state or args.offset or args.drive or args.inputs) and not (args.dtm or args.osc or args.wrc_stage):
        parser.error("use --dtm, --osc or --wrc-stage")
    if args.drive and (args.clean or args.bench): parser.error("record a route separately from timing")
    if args.offset and (args.drive or args.inputs): parser.error("offset applies to desktop inputs only")
    if args.dtm:
        if abs(args.offset)>300: parser.error("check the starting lights")
        route=dict(start=8700,limit=9700,hz=50,steps=[],name="Hockenheim DTM",offset=args.offset)
        if args.floor or args.gs_capture and not turn: route["limit"]=8900
    elif args.osc:
        route=dict(ROUTES["toca3"],name="Oschersleben World Tour",rtc=1700000000)
        if args.drive or args.inputs: route.update(start=5400,limit=6400)
    else:
        route=shortened(ROUTES[game],args.end_at)
        validate(route)
        if args.vu_clock: route=dict(route,rtc=args.vu_clock)
        if args.sega_epoch: route=dict(route,rtc=args.sega_epoch)
    if grid: route=grid.route.copy()
    elif args.toca_minute: route["limit"]=route["start"]+60*route["hz"]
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
    if args.rig:
        if (game!="toca2" and not (args.floor or args.gs_capture or args.vu_probe or args.osc or matrix or fifo or motegi or rre_probe or tokyo)) or suffix!="vk-arm64" or not args.worker or any((args.raster,args.submit,args.geometry and game!="wrc" and not args.toca_minute,
                args.record,args.quad,args.point,args.trace,args.tile,args.strips!=-1,args.texture_cache,args.dtm and args.end_at)):
            parser.error("rig needs the TOCA 2 compute worker without other variants")
        if (not args.tokyo_moving and no_images==args.waits) or (no_images and (args.sample or args.bench or args.rig_state=="save")):
            parser.error("select either --clean or --waits; captures, bench and saving need --waits")
        if args.sample and not route["start"]<=args.sample<=route["limit"]-8: parser.error("sample outside measurement window")
        if args.bench and (args.native32 or args.sample or not 2<=args.bench<route["limit"]):
            parser.error("bench the generic pipeline separately")
        suffix="timeline" if args.timeline else "rig"
        if tokyo: suffix="tokyo"
        if motegi: suffix="motegi"
        if fifo: suffix="fifo"
        if matrix: suffix="trace" if args.wrc_trace else "matrix"
        if args.wrc_stage: suffix="stage"
        if args.wrc_pass is not None: suffix="pass"
        if wire: suffix="wire"
        if args.ordered is not None: suffix="ordered-trace" if args.timeline else "ordered"
        if args.gs_capture: suffix="gs-stream"
        if args.vu_probe: suffix="vu-clock" if args.vu_clock else "vu-probe"
        if args.vu_shadow: suffix="vu-shadow"
        if args.floor: suffix=("floor-" if args.floor_core is None else "placement-")+args.ee_level
    apk=root/(game+"-"+suffix+".apk")
    if sega_window: apk=root/"sega-fifo-window.apk"
    if second: apk=root/"wrc-window.apk"
    if turn: apk=root/"toca2-dtm-turn.apk"
    if views: apk=root/"wrc-views.apk"
    if args.joint_vu:
        if not (args.osc and args.stage and args.rig and game=="toca3" and args.rig_state=="load"):
            parser.error("use the original loaded World Tour checkpoint with the joint archive")
        apk=root/"private-controls"/"joint"/apk.name
    if args.tokyo_trace:
        from tokyo_trace import trace_apk
        apk=trace_apk(core,args.stage,args.tokyo_trace)
    if args.tokyo_folded:
        from tokyo_folded import folded_apk
        apk=folded_apk(core,args.stage,args.tokyo_folded)
    if args.tokyo_joined: apk=tokyo_device.joined_apk(core,args.tokyo_joined)
    if args.ordered_archive:
        if args.ordered is None or not re.fullmatch("[0-9a-f]{64}",args.ordered_archive):
            parser.error("use --ordered-archive with --ordered and the full APK digest")
        apk=root/"private-controls"/args.ordered_archive[:12]/apk.name
        if pilot_manifest.file_hash(apk)!=args.ordered_archive:
            raise ValueError("archived ordered APK changed")
    if args.wire_archive:
        if not wire or suffix!="wire" or not re.fullmatch("[0-9a-f]{64}",args.wire_archive):
            parser.error("use --wire-archive with --wrc-wire and the full APK digest")
        apk=root/"private-controls"/args.wire_archive[:12]/apk.name
        if pilot_manifest.file_hash(apk)!=args.wire_archive:
            raise ValueError("archived SS1 wire APK changed")
    if args.motegi_archive:
        if not motegi or suffix!="motegi" or not re.fullmatch("[0-9a-f]{64}",args.motegi_archive):
            parser.error("use --motegi-archive with --motegi and the full APK digest")
        apk=root/"private-controls"/args.motegi_archive[:12]/apk.name
        if pilot_manifest.file_hash(apk)!=args.motegi_archive: raise ValueError("archived Motegi APK changed")
    out=root/time.strftime("run-%Y%m%d-%H%M%S")
    out.mkdir()
    def adb(*cmd,timeout=60):
        return sp.check_output([args.adb,"-P",args.port,"-d",*map(str,cmd)],text=True,errors="replace",timeout=timeout).strip()
    package="org.pipeknight."+game+".pilot"
    if (motegi or sound) and args.install and not args.motegi_background: motegi_device.foreground(adb,out)
    if args.install:
        if "Success" not in adb("install","-r",apk,timeout=120): raise RuntimeError("installation failed")
    path=adb("shell","pm","path",package).removeprefix("package:")
    if not re.fullmatch(r"/data/app/[a-zA-Z0-9_=.~+/\-]+/base\.apk",path): raise ValueError("unexpected apk path")
    digest=pilot_manifest.file_hash(apk)
    if digest!=adb("shell","sha256sum",path).split()[0]: raise ValueError("different APK installed")
    print(game,digest,out.name,flush=True)
    base="/sdcard/Android/data/"+package+"/files/"
    gs_base=base+("wrc-14460/" if second else "")
    if turn: gs_base+="dtm-9350/"
    if sega_window: gs_base=base+f"sega-fixed-{args.gs_first}/"
    if views: gs_base=base+wrc_stage.directory(args.ss1_view)
    if second or views or sega_window or turn: adb("shell","mkdir","-p",gs_base)
    if tokyo: tokyo_media=tokyo_device.media(core,adb,args,base)
    if args.tokyo_trace:
        from tokyo_trace import PROBES
        for field in PROBES[game]: adb("shell","test","!","-e",base+f"sample-{field}.bin")
    adb("shell","test","-s",base+"Disc.iso")
    if grid: grid.prepare(adb,root,out,base)
    elif args.dtm: rig_route.prepare(adb,root,out,base,route,args.offset,args.drive,args.inputs,prefix=bool(args.floor or args.gs_capture))
    elif args.osc: rig_route.prepare(adb,root,out,base,route,0,args.drive,args.inputs,osc=True)
    if args.wrc_stage: wrc_stage.prepare(adb,out,base,route,args.inputs,args.wrc_camera or 0)
    if views and bool(int((out/"rig-input.txt").read_bytes().splitlines()[14300].split()[1]))!=bool(args.ss1_view):
        raise ValueError("the fixed tape does not select the requested camera")
    cmd=["shell","am","instrument","-w"]
    for k,v in dict(limit=route["limit"],pad=",".join(str(i) for t in route["steps"] for i in t),
                    record=int(args.record),raster=int(args.raster),worker=int(args.worker),trace=args.trace,tile=args.tile,strips=args.strips,point=int(args.point),quad=int(args.quad),native32=int(args.native32),geometry=int(args.geometry),submit=int(args.submit),waits=int(args.waits),fastUntil=args.fast_until).items():
        if v!="": cmd.extend(["-e",k,str(v)])
    if args.rig:
        if motegi:
            cmd.extend(["-e","motegi",str(args.motegi),"-e","flight",str(args.flight),
                          "-e","motegiDetail",str(int(args.motegi_detail)),
                          "-e","motegiBackground",str(int(args.motegi_background))])
            if not args.motegi_background and motegi_device.shell_launch(apk):
                cmd.extend(["-e","motegiLaunch",motegi_device.launch_id()])
        if fifo: cmd.extend(["-e","segaFifo",str(args.sega_fifo)])
        if args.sega_epoch: cmd.extend(["-e","segaEpoch",str(args.sega_epoch)])
        if matrix: cmd.extend(["-e","wrcMatrix",str(args.wrc_matrix),"-e","wrcCheck",str(int(bool(args.wrc_check)))])
        if args.wrc_pass is not None: cmd.extend(["-e","wrcPass",str(args.wrc_pass)])
        if wire: cmd.extend(["-e","wrcWire",str(args.wrc_wire)])
        if args.wrc_upload is not None: cmd.extend(["-e","wrcUpload",str(args.wrc_upload)])
        if args.wire_reader: cmd.extend(["-e","wireReader",args.wire_reader])
        if args.wire_clock: cmd.extend(["-e","wireClock",str(args.wire_clock)])
        if args.ordered is not None: cmd.extend(["-e","ordered",str(args.ordered)])
        if sound:
            if not all(motegi_device.protocol(apk,False).values()): raise ValueError("missing held TOCA Activity")
            cmd.extend(["-e","tocaSound",str(args.toca_sound),"-e","soundDetail",str(int(args.sound_detail)),
                        "-e","motegiLaunch",motegi_device.launch_id()])
            if args.toca_lost: cmd.extend(["-e","tocaLost","1"])
            if args.toca_core: cmd.extend(["-e","tocaCore",args.toca_core])
            if args.toca_unpack is not None: cmd.extend(["-e","tocaUnpack",args.toca_unpack])
            if args.toca_leaf is not None: cmd.extend(["-e","tocaLeaf",args.toca_leaf])
            if args.toca_path1 is not None: cmd.extend(["-e","tocaPath1",args.toca_path1])
            if args.toca_group is not None: cmd.extend(["-e","tocaGroup",args.toca_group])
            if args.toca_hint is not None: cmd.extend(["-e","tocaHint",args.toca_hint])
            if args.toca_role is not None: cmd.extend(["-e","tocaRole",args.toca_role])
            if args.toca_ram is not None: cmd.extend(["-e","tocaRam",args.toca_ram])
            if args.toca_bundle is not None: cmd.extend(["-e","tocaBundle",args.toca_bundle])
            if grid: cmd.extend(["-e","tocaEndurance","1"])
        if args.vu_arm is not None: cmd.extend(["-e","vuArm",str(args.vu_arm)])
        if args.osc: cmd.extend(["-e","osc","1"])
        if args.vu_clock: cmd.extend(["-e","vuClock",str(args.vu_clock),"-e","vuExact",str(int(args.vu_exact))])
        if args.gs_first: cmd.extend(["-e","gsFirst",str(args.gs_first)])
        if views: cmd.extend(["-e","ss1View",str(args.ss1_view)])
        for k,v in dict(rig=1,dtm=int(args.dtm or args.osc),drive=int(args.drive),clean=int(no_images),sample=args.sample,bench=args.bench,
                        rigState={None:0,"save":1,"load":2}[args.rig_state]).items():
            cmd.extend(["-e",k,str(v)])
        if args.timeline:
            window=5700 if args.osc else 8700 if args.dtm else 6500
            cmd.extend(["-e","timeline",str(window),"-e","flight",str(args.flight),"-e","handoff",str(args.handoff)])
            if args.group_gif: cmd.extend(["-e","groupGif","1"])
        if args.floor:
            floor_mode=("record","normal","sink","parsed").index(args.floor)+1
            cmd.extend(["-e","floor",str(floor_mode)])
            if args.floor_core is not None: cmd.extend(["-e","floorCore",str(args.floor_core)])
    if args.texture_cache:
        if suffix!="replay": parser.error("texture test requires the compute --replay build")
        cmd.extend(["-e","textureStats","1","-e","noTextureCache",str(int(args.texture_cache=="off"))])
        if args.texture_cache.isdigit(): cmd.extend(["-e","textureMiB",args.texture_cache])
    cmd.append(package+"/org.pipeknight.mobile.Probe")
    wrc_control=(args.floor or args.gs_capture or matrix) and game=="wrc"
    if (motegi or sound) and not args.motegi_background: motegi_device.preflight(adb,out)
    manifest=pilot_manifest.start(adb,apk,args.stage,game,route,base,args.replay or wrc_control,args.ee_level,args.joint_vu)
    if rre_probe:
        manifest["motegi_producer"]=dict(rtc=1700000000,stick=[[6551,6563,168],[6601,6613,88]])
    if tokyo: manifest.update(core=core.metadata,tokyo_vu=vectors,tokyo_moving=args.tokyo_moving,tokyo_media=tokyo_media)
    if args.tokyo_trace: manifest["tokyo_trace"]=digest
    if args.tokyo_folded: manifest["tokyo_folded"]=digest
    if args.tokyo_joined: manifest["tokyo_joined"]=digest
    if sound:
        manifest.update(surface="SurfaceView",audio=args.toca_sound==3,
                        sound=dict(mode=args.toca_sound,detail=args.sound_detail,
                                   preflight=pilot_manifest.file_hash(out/"preflight.txt")))
    if motegi:
        manifest.update(surface=motegi_device.SURFACES[args.motegi],audio=args.motegi==3,
                         motegi=dict(mode=args.motegi,depth=args.flight,detail=args.motegi_detail,
                                     background=args.motegi_background))
        if not args.motegi_background:
            manifest["motegi_preflight"]=pilot_manifest.file_hash(out/"preflight.txt")
    if args.joint_vu: manifest["joint_vu"]=True
    if args.vu_arm is not None:
        import vu_branch
        hashes=vu_branch.archives(args.stage,game)
        a,b,_=vu_branch.names(game)
        if manifest["inputs"]["staged_archives_sha256"][a]!=hashes[a]:
            raise ValueError("wrong control for VU pair")
        manifest["vu_pair"]=dict(arm=args.vu_arm,build=hashes,selected=(a,b)[args.vu_arm])
    if (args.kernel or wrc_control) and not manifest["inputs"]["initial_state_sha256"]:
        raise RuntimeError("create the WRC 13900 QA checkpoint with the replay APK before testing a kernel")
    if args.wrc_stage and manifest["inputs"]["initial_state_sha256"]!=wrc_stage.CHECKPOINT:
        raise ValueError("unexpected WRC stage checkpoint")
    if args.wrc_check:
        from armsx2_run import control
        ref,wrc_summary,_=control(args.wrc_check)
        expected_route=route
        if wire:
            first=wrc_summary["first"]
            oracle=first
            if first in (14300,14460):
                expected_route=shortened(ROUTES["wrc"],14600)
                if route["limit"]!=14600 or (out/"rig-input.txt").read_bytes()!=wrc_stage.tape(14600):
                    raise ValueError("use the straight SS1 tape for the original windows")
                if first==14460: gs_base+="wrc-14460/"
            elif first==wrc_stage.UNSEEN:
                camera=int(ref["command"][ref["command"].index("ss1View")+1])
                oracle+=camera
                gs_base+=wrc_stage.directory(camera)
            else: raise ValueError("unknown SS1 oracle")
            cmd[-1:-1]=["-e","wireOracle",str(oracle)]
        if (ref["game"]!="wrc" or ref["route"]!=expected_route or ref["inputs"]["initial_state_sha256"]!=manifest["inputs"]["initial_state_sha256"]
                or ref["inputs"]["staged_archives_sha256"]!=manifest["inputs"]["staged_archives_sha256"]):
            raise ValueError("different WRC checkpoint or game archives")
        for name,expected in ref["stream"].items():
            if pilot_manifest.file_hash(args.wrc_check/name)!=expected or adb("shell","sha256sum",gs_base+name,timeout=150).split()[0]!=expected:
                raise ValueError("wrong WRC oracle: "+name)
        manifest["matched_stream"]=args.wrc_check.name
    if args.rig_state=="load":
        manifest["inputs"]["initial_state_sha256"]=adb("shell","sha256sum",base+filename).split()[0]
        if grid and manifest["inputs"]["initial_state_sha256"]!=grid.state_sha:
            raise ValueError("unmatched endurance checkpoint")
    if turn:
        from pilot_gs import DTM_ROUTE,DTM_STATE
        if manifest["route_id"]!=DTM_ROUTE or manifest["inputs"]["initial_state_sha256"]!=DTM_STATE:
            raise ValueError("wrong Hockenheim turn tape, seed or checkpoint")
    if args.floor:
        manifest["floor"]=args.floor
        if args.floor_core is not None: manifest["floor_core"]=args.floor_core
        symbols=apk.with_suffix(".nm")
        manifest["symbols_sha256"]=pilot_manifest.file_hash(symbols)
        if args.plan:
            prior=json.loads((args.plan/"run.json").read_text())
            plan=args.plan/"floor-plan.bin"
            if (prior.get("floor")!="record" or prior["game"]!=game or prior["route"]!=route or
                (prior["inputs"]!=manifest["inputs"] or prior.get("motegi_producer")!=manifest["motegi_producer"]
                 if rre_probe else prior["inputs"]["initial_state_sha256"]!=manifest["inputs"]["initial_state_sha256"]) or
                pilot_manifest.file_hash(plan)!=prior["plan_sha256"]):
                raise ValueError("unverified floor reference")
            manifest["plan_sha256"]=prior["plan_sha256"]
            if adb("shell","sha256sum",base+plan.name).split()[0]!=prior["plan_sha256"]:
                raise ValueError("restore the matching floor plan before replay")
    manifest.update(command=cmd,apk=digest,frontend=args.frontend,variant=suffix)
    def save():
        (out/"run.json").write_text(json.dumps(manifest,indent=2)+"\n")
    save()
    if args.rig:
        from ordered_live import check_operating_range
        check_operating_range(dict(manifest,after=manifest["before"]))
    if tokyo: result,log=tokyo_device.measure(adb,args,cmd,out,core)
    elif motegi or sound:
        result,log=motegi_device.measure(adb,args,cmd,out,manifest)
        save()
    else: result=adb(*cmd,timeout=1800)
    (out/"result.txt").write_text(result)
    print(result,flush=True)
    pid=re.search(r"INSTRUMENTATION_RESULT: pid=(\d+)",result)
    if not pid: raise RuntimeError("No matching probe process")
    if args.toca_lost:
        if ("INSTRUMENTATION_CODE: 1" not in result.splitlines() or
                "INSTRUMENTATION_RESULT: result=TOCA presentation interrupted" not in result.splitlines() or
                log.count("TOCA acquisition failed status=5")!=1):
            raise RuntimeError("expected a controlled stop at the injected surface loss")
        return
    if not tokyo and not motegi and not sound: log=adb("logcat","-d","--pid="+pid[1],"-s","PS2Pilot:I")
    if (motegi or sound) and "INSTRUMENTATION_CODE: 0" not in result.splitlines():
        if sound and place and "INSTRUMENTATION_RESULT: result=Invalid TOCA producer placement" in result.splitlines():
            toca_affinity.failed_trial(out,manifest,int(pid[1]),args.toca_core)
        raise RuntimeError(f"Presentation instrumentation failed: {result}")
    (out/"timing.log").write_text(log)
    # A held foreground Motegi process takes this snapshot before releasing
    # its Activity. Returning to the launcher can change the CPU ceilings.
    if "after" not in manifest:
        manifest["after"]=pilot_manifest.device(adb)
    stats=""
    if args.waits or no_images:
        if sound:
            manifest["sound"].update(pull_sound_journals(adb,base,out,exact=exact_sound,
                clock=args.toca_minute and args.ordered_archive in TIMED,
                cpu=args.toca_minute and args.sound_detail,audio=args.toca_sound==3))
        else:
            adb("pull",base+"runtime-waits.txt",out/"runtime-waits.txt")
        stats=(out/"runtime-waits.txt").read_text(errors="replace")
    manifest["observed"]=pilot_manifest.observed(log,stats)
    save()
    if args.wrc_trace or views:
        line,=[v for v in stats.splitlines() if v.startswith("[wrc-trace] ")]
        print(line,flush=True)
        manifest["wrc_trace"]={}
        for name in ("wrc-lineage.bin","wrc-path1.bin"):
            adb("pull",base+name,out/name,timeout=180)
            digest=pilot_manifest.file_hash(out/name)
            if digest!=adb("shell","sha256sum",base+name,timeout=120).split()[0]:
                raise ValueError("WRC trace transfer mismatch")
            manifest["wrc_trace"][name]=digest
        save()
        if not line.endswith("invalid=0"): raise ValueError("invalid WRC worker trace")
    if "INSTRUMENTATION_CODE: 0" not in result or "result=frame limit reached" not in result:
        raise RuntimeError("unexpected guest stop")
    if "renderer Vulkan" not in log or "direct=1" not in log: raise RuntimeError("no direct Vulkan surface")
    if manifest["observed"]["render_worker"]!=args.worker: raise RuntimeError("unexpected render worker state")
    if args.geometry and not all(s in log for s in ("Geometry worker online","Geometry worker joined")):
        raise RuntimeError("geometry worker not verified")
    if args.rig:
        tags=[s for s in stats.splitlines() if s.startswith("[vu-joint]")]
        expected=[]
        if args.joint_vu and args.vu_arm is None:
            expected=["[vu-joint] sha256="+manifest["inputs"]["staged_archives_sha256"]["arm64-v8a-toca3-vu-joint.a"]]
        if tags!=expected: raise ValueError("wrong P/Q archive in live process")
        tags=[s for s in stats.splitlines() if s.startswith("[vu-pair]")]
        expected=[] if args.vu_arm is None else [vu_branch.receipt(game,hashes,args.vu_arm)]
        if tags!=expected: raise ValueError("unexpected live VU selector")
        if matrix:
            from wrc_matrix import counters
            from gs_series import receipt
            manifest["matrix"]=counters(stats,args.wrc_matrix,live=True,verify=bool(args.wrc_check))
            if args.wrc_check and receipt(stats,"match")!=wrc_summary: raise ValueError("different WRC command stream")
            if (manifest["observed"]["state"]!="loaded frame 13900" or "0x00257220..0x00257600" not in stats
                    or manifest["observed"]["boot"]!="SCES_532.47 boot 00642848"):
                raise ValueError("wrong WRC runtime controls")
            print("WRC matrix",manifest["matrix"],flush=True)
            if args.wrc_stage: wrc_stage.collect(adb,out,base,manifest,stats,args.drive)
            if args.wrc_pass is not None:
                import wrc_pass
                manifest["scene"]=wrc_pass.counters(stats,args.wrc_pass,bool(args.wire_clock))
            if wire:
                import wrc_wire
                from wrc_matrix import joined
                manifest["joined"]=joined(stats)
                manifest["wire"]=wrc_wire.receipt(stats,args.wrc_wire,route["limit"])
                if args.wrc_upload is not None:
                    import wrc_upload
                    wrc_upload.counters(stats,args.wrc_upload,13900,route["limit"])
                    manifest["upload"]=dict(policy=args.wrc_upload,sha256=pilot_manifest.file_hash(out/"runtime-waits.txt"))
                if args.wire_clock:
                    name="wrc-clock.bin"
                    adb("pull",base+name,out/name)
                    manifest["clock_sha256"]=pilot_manifest.file_hash(out/name)
                    if manifest["clock_sha256"]!=adb("shell","sha256sum",base+name).split()[0]:
                        raise ValueError("live SS1 GPU trace transfer mismatch")
                print("SS1 wire",manifest["wire"],flush=True)
            save()
        if args.ordered is not None:
            from gs_series import ordered_receipt
            clio_end=grid.last if grid and game=="toca3" and args.ordered==47 else None
            manifest["ordered"]=ordered_receipt(stats,args.ordered,clio_end=clio_end)
            print("ordered",manifest["ordered"]["counters"],flush=True)
            save()
        if not sound:
            for name in ("rig-fields.txt","rig-polls.txt","rig-images.txt"):
                adb("pull",base+name,out/name)
        if args.wire_reader:
            import wrc_reader
            manifest["reader"]=wrc_reader.collect(adb,out,base)
            save()
        if motegi:
            name="motegi.txt"
            adb("pull",base+name,out/name)
            digest=pilot_manifest.file_hash(out/name)
            if digest!=adb("shell","sha256sum",base+name).split()[0]:
                raise ValueError("Motegi journal transfer mismatch")
            manifest["motegi"]["sha256"]=digest
            save()
            line,=[v for v in stats.splitlines() if v.startswith("[motegi] ")]
            print(line,flush=True)
            if not line.endswith("invalid=0"): raise ValueError("invalid Motegi trace")
        if args.sega_epoch:
            from sega_audit import clock_reads
            manifest["rtc_reads"]=clock_reads(stats,args.sega_epoch)
            print("Sega RTC",manifest["rtc_reads"][:8],flush=True)
            save()
        if fifo:
            line,=[v for v in stats.splitlines() if v.startswith("[sega-fifo] ")]
            print(line,flush=True)
            if not line.startswith(f"[sega-fifo] mode={args.sega_fifo} ") or not line.endswith("invalid=0"):
                raise ValueError("invalid Sega depth journal")
            name="sega-fifo.bin"
            adb("pull",base+name,out/name)
            sha=pilot_manifest.file_hash(out/name)
            if adb("shell","sha256sum",base+name).split()[0]!=sha: raise ValueError("incorrect FIFO journal")
            manifest["fifo"]=dict(mode=args.sega_fifo,sha256=sha)
            save()
        if args.vu_probe:
            if args.vu_clock:
                marker=f"[vu-clock] epoch={args.vu_clock} exact={int(args.vu_exact)}"
                if marker not in stats.splitlines(): raise ValueError("unverified clock probe")
                manifest["rtc_reads"]=[list(map(int,m)) for m in re.findall(
                    r"^\[vu-rtc\] field=(\d+) cycles=(\d+) returned=(\d+)$",stats,re.M)]
                if any(v!=args.vu_clock+c//294912000 for f,c,v in manifest["rtc_reads"]):
                    raise ValueError("wrong RTC response")
            manifest["vu_probe"]={}
            for name in ("vu-programs.txt","vu-missing.bin","vu-cases.bin"):
                adb("pull",base+name,out/name)
                digest=pilot_manifest.file_hash(out/name)
                if digest!=adb("shell","sha256sum",base+name).split()[0]:
                    raise ValueError("VU1 trace transfer mismatch")
                manifest["vu_probe"][name]=digest
            save()
        if args.gs_capture:
            line,=[v for v in stats.splitlines() if v.startswith("[gs-stream] ")]
            print("GS validation capture only.",line,flush=True)
            if not line.startswith("[gs-stream] mode=record ") or not line.endswith("invalid=0"):
                raise ValueError("invalid GS capture")
            if game=="wrc" and (manifest["observed"]["state"]!="loaded frame 13900" or
                    "[native-strip]" not in stats or "0x00257220..0x00257600" not in stats):
                raise ValueError("missing WRC controls")
            manifest["stream"]={}
            for kind in ("begin","end","packets","pictures"):
                name=f"gs-{kind}.bin"
                adb("pull",gs_base+name,out/name,timeout=300)
                digest=pilot_manifest.file_hash(out/name)
                if adb("shell","sha256sum",gs_base+name,timeout=150).split()[0]!=digest:
                    raise ValueError(f"{name}: transfer mismatch")
                manifest["stream"][name]=digest
                save()
        if args.timeline:
            manifest["timeline"]={}
            for kind in ("post","take","limit","batch","pass"):
                name=f"timeline-{kind}.bin"
                adb("pull",base+name,out/name)
                manifest["timeline"][kind]=pilot_manifest.file_hash(out/name)
            save()
            line=next((x for x in stats.splitlines() if x.startswith("[timeline]")),"")
            print("Diagnostic only.",line)
            if not line.endswith("invalid=0"): raise RuntimeError("unverified timeline; review the trace")
        if args.floor:
            line=next((x for x in stats.splitlines() if x.startswith("[floor]")),"")
            print("CPU exclusion only.",line)
            if not line.startswith(f"[floor] mode={floor_mode} ") or not line.endswith("fifo=0 invalid=0"):
                raise RuntimeError("invalid CPU exclusion")
            if game=="wrc" and manifest["observed"]["state"]!="loaded frame 13900":
                raise RuntimeError("expected the loaded WRC control")
            adb("pull",base+"floor-threads.txt",out/"floor-threads.txt")
            if " gs_bytes=" in line:
                name="floor-gs.bin"
                adb("pull",base+name,out/name)
                manifest["gs_sha256"]=pilot_manifest.file_hash(out/name)
            if args.floor_core is not None:
                name="floor-placement.txt"
                adb("pull",base+name,out/name)
                manifest["placement_sha256"]=pilot_manifest.file_hash(out/name)
            if args.floor=="record":
                plan=out/"floor-plan.bin"
                if game in ("wrc","rre"):
                    for field in ((14000,14500,14599) if game=="wrc" else (6000,6500,6999)):
                        name=f"test-{field}.png"
                        adb("pull",base+name,out/name)
                (out/"native.nm").write_bytes(symbols.read_bytes())
                adb("pull",base+plan.name,plan,timeout=180)
                manifest["plan_sha256"]=pilot_manifest.file_hash(plan)
                if adb("shell","sha256sum",base+plan.name).split()[0]!=manifest["plan_sha256"]:
                    raise ValueError("floor plan transfer mismatch")
                save()
        if args.drive:
            adb("pull",base+"rig-recorded.txt",out/"rig-recorded.txt")
            manifest["recording_sha256"]=hashlib.sha256((out/"rig-recorded.txt").read_bytes()).hexdigest()
        if args.sample:
            adb("pull",base+"rig-gif.bin",out/"rig-gif.bin")
            manifest["gif"]=rig_route.packets(out/"rig-gif.bin",args.sample)
            print("GIF sample",manifest["gif"])
        if args.rig_state:
            action="saved" if args.rig_state=="save" else "loaded"
            if manifest["observed"]["state"]!=f"{action} frame {checkpoint}": raise RuntimeError("wrong starting checkpoint")
            if args.osc and args.rig_state=="save":
                adb("pull",base+filename,out/filename)
                manifest["saved_state_sha256"]=pilot_manifest.file_hash(out/filename)
                if manifest["saved_state_sha256"]!=adb("shell","sha256sum",base+filename).split()[0]:
                    raise ValueError("checkpoint transfer mismatch")
        if args.bench:
            if "[rig-trial]" not in stats: raise RuntimeError("no GPU replay")
            print("Diagnostic only. GPU bench enabled.")
        if args.clean and ("[wait-stats]" in stats or "[rig-trial]" in stats):
            raise RuntimeError("unexpected timed diagnostics")
        # Tokyo validates the selector history, or a wholly generic route
        # with dispatch, shape and presentation evidence, in verify() below.
        if args.native32!=manifest["observed"]["native32"] or (args.native32 and not tokyo and "[mobile32]" not in stats):
            raise RuntimeError("unexpected pipeline")
        save()
    shots=[route["limit"]-1,*range((route["start"]//500)*500,route["limit"],500)]
    if tokyo: shots=route["shots"]
    if args.wrc_stage: shots=[*range(13950,route["limit"],50),route["limit"]-1]
    if args.dtm or args.osc:
        shots=[route["limit"]-1,*range(checkpoint+50*int(args.rig_state=="load"),route["limit"],50)]
        if args.toca_minute and route["limit"]%500==0: shots.append(route["limit"])
    if not no_images:
        if args.toca_minute:
            pull_minute_images(adb,base,out,shots)
        else:
            for field in shots:
                filename="test-"+str(field)+".png"
                adb("pull",base+filename,out/filename)
    if tokyo:
        if args.tokyo_joined:
            import wrc_reader
            manifest["reader"]=wrc_reader.collect(adb,out,base)
            save()
        if args.tokyo_trace:
            from tokyo_trace import collect
            manifest["pixel_samples"]=collect(out,base,adb,game)
            save()
        tokyo_device.verify(out,core)
        return
    if args.vu_probe:
        from vu_report import audit
        audit(out)
    if args.waits:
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
            if manifest["observed"]["state"]!="loaded frame 13900":
                raise RuntimeError("kernel comparison requires the loaded WRC 13900 checkpoint")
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
