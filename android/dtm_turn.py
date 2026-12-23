"""Reproduce the Hockenheim slowdown on the original steering tape and isolate its dispatches."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import struct
import time

from armsx2_run import connection,control
from device_slot import phone
import gs_audit as gs
from gs_screen_audit import audit as screen_audit
import gs_series
from joint_series import compact
from ordered_live import steering_reference,verify_reference
from ordered_series import screen,settings
from osc_picture import phone_rgb,plane
from pilot_gs import DTM_CLOCKS,DTM_TURN,window
from pilot_manifest import build_inputs,file_hash
from rig_report import records
import rig_route
from run_pilot import HERE,REPOS


ROOT=HERE.parents[1]/REPOS["toca2"]/"local/android"
STEERING=ROOT/"run-20261221-021837"
ORIGINAL=ROOT/"run-20261221-034607"
RECORDER="a1aa9ee7e784165a62c5dbd9e897d0a03524fa943362665e73aa724d03a51cdf"
RENDERER="5b070acaec644b258cde89e334e2f024ee6ac533d298080413a0c37f91696986"
SAMPLE="292fc9d5a268790181d649e792fbe40c88e383f590afb18323992a2da44826c2"


def display_page(pictures,first,field,seq,payload):
    pmode,smode,d1,d2,display1,display=struct.unpack("<6Q",payload)
    width=((display>>32&4095)+1)//((display>>23&15)+1)
    height=((display>>44&2047)+1)//((display>>27&3)+1)
    at=(field-first+3)*gs.ROW
    regs=struct.unpack_from("<45Q",pictures,at+gs.PICTURE.size)
    if (gs.PICTURE.unpack_from(pictures,at)[:2]!=(field,seq) or (pmode,smode,width,height)!=(0x8023,1,511,511)
            or d1!=d2 or d1 not in (0x1000,0x1080) or (display1,display)!=(0x1fe9fb020492a0,0x1fe9fb0204829e)
            or any(regs[i]&0xffffffff!=0x80000+((d1&511)^128) or regs[i+1]&0xffffffff!=0x1000100
                   for i in (30,43))):
        raise ValueError(f"{field}: wrong PAL display or picture sequence")
    return d1&511


def scanout(pictures,first,field,seq,payload,reference):
    page=display_page(pictures,first,field,seq,payload)
    width=height=511
    at=(field-first+3)*gs.ROW
    start=at+gs.PICTURE.size+gs.GS_BYTES
    data=pictures[start:start+gs.VRAM]
    buf=plane(data,page,512)
    other=plane(data,page^128,512)
    rgb=b"".join(buf[i:i+3] for y in range(height) for i in range(y*2048,y*2048+width*4,4))
    expected=phone_rgb(reference/f"test-{field}.png",width,height)
    if rgb!=expected: raise ValueError(f"{field}: changed PAL scanout")
    return dict(picture=field,page=page,command=seq,pixels=width*height,sha256=hashlib.sha256(rgb).hexdigest(),
                display_sha256=hashlib.sha256(buf).hexdigest(),draw_sha256=hashlib.sha256(other).hexdigest())


def check_sample(old,n,f,k,x,y,p):
    # The rig tape records the 48-byte present header size, but copies only
    # GIF payloads. PGS1 preserves all display registers; validate separately.
    if next(old,None)!=(f,k,len(p),x,y,p if k==1 else b""):
        raise ValueError(f"{n}: changed GIF, vblank or present")


def recorder_replay(ref,m,summary):
    # Upcoming clock screens also verify this same stream. Bind the first
    # successful recorder replay so later screens cannot change the receipt.
    for path in sorted(ROOT.glob("gs-verify-*/run.json")):
        run=json.loads(path.read_text())
        if run.get("reference")!=ref.name or run.get("apk")!=RECORDER: continue
        if run.get("summary")!=summary: continue
        cmd=["shell","am","instrument","-w","-e","gsReplay","verify","-e","gsFirst",str(DTM_TURN),
             "org.pipeknight.toca2.pilot/org.pipeknight.mobile.Probe"]
        log=(path.parent/"gs-replay.txt").read_text(errors="replace")
        lines=(path.parent/"result.txt").read_text().splitlines()
        if (run["command"]!=cmd or run["stream"]!=m["stream"] or run["observed"]["driver"]!=m["observed"]["driver"]
                or gs_series.receipt(log,"verify")!=summary or "INSTRUMENTATION_CODE: 0" not in lines or
                "INSTRUMENTATION_RESULT: result=GS replay complete" not in lines):
            raise ValueError("unmatched turn verification")
        return path.parent.name
    raise ValueError("no exact recorder replay")


def source(ref):
    m,summary,_=control(ref)
    apk=ROOT/"private-controls"/RECORDER[:12]/"toca2-dtm-turn.apk"
    if (window(m)!=(DTM_TURN,DTM_TURN+100) or file_hash(apk)!=RECORDER or m["apk"]!=RECORDER or
            m["inputs"]["libpilot_sha256"]!=build_inputs(apk,"toca2",None)["libpilot_sha256"] or
            (summary["from"],summary["first"],summary["end"],summary["pictures"])!=(9346,9350,9450,104)):
        raise ValueError("unverified Hockenheim turn recorder")
    verified=recorder_replay(ref,m,summary)
    base=steering_reference(STEERING,"toca2",m)
    run=records(ref)
    verify_reference(ref,run,STEERING,base)
    if "acquisition_error" in run[3]: raise ValueError(run[3]["acquisition_error"])
    cmd=base[0]["command"].copy()
    for key,value in (("waits","0"),("clean","1"),("sample","0")):
        cmd[cmd.index(key)+1]=value
    cmd[cmd.index("rig")-1:cmd.index("rig")-1]=["-e","gsFirst",str(DTM_TURN)]
    if m["command"]!=cmd: raise ValueError("unmatched turn command")
    raw=gs.verify(ref)
    sample=STEERING/"rig-gif.bin"
    if file_hash(sample)!=SAMPLE: raise ValueError("changed reference queue sample")
    old=rig_route.messages(sample,9430)
    pictures=[]
    pages=[]
    packets=volume=0
    with ExitStack() as stack:
        images=gs.maps(stack,ref/"gs-pictures.bin")
        stream=gs.maps(stack,ref/"gs-packets.bin")
        for n,(f,k,x,y,p) in enumerate(gs.messages(stream),1):
            if 9430<=f<9438 and k in (1,5,6):
                check_sample(old,n,f,k,x,y,p)
                if k==1:
                    packets+=1
                    volume+=len(p)
            if k==6:
                pages.append(display_page(images,DTM_TURN,x,n,p))
                if x in (9350,9400,9450):
                    pictures.append(scanout(images,DTM_TURN,x,n,p,STEERING))
    if (next(old,None) or (packets,volume,len(pictures))!=(33186,32489392,3)
            or pages not in ([0,128]*52,[128,0]*52)):
        raise ValueError("missing turn sample or picture")
    return dict(capture=ref.name,replay=verified,stream=m["stream"],summary=summary,
                gif_sha256=raw["gif_sha256"],sample=dict(packets=packets,bytes=volume,sha256=SAMPLE),
                pictures=pictures,display_pages=pages,route=m["route_id"])


def result(ref,folder,first):
    data=screen_audit(folder)
    if (data["stream"]!=ref.name or data["apk"]!=RENDERER or data["sequence"]!=[26,40] or
            any(v["first"]!=first or v["version"]!=5 for v in data["clocks"].values())):
        raise ValueError("wrong Hockenheim clock or build")
    a=data["clocks"][26]
    top=sorted(a["draws"],key=lambda d:-d["ticks"])[:8]
    return dict(folder=folder.name,first=first,groups=a["groups"],ms=a["ms_per_field"],
                largest_rasters=top,upload=data["matched"][40]["upload -> upload"])


def audit(folder):
    state=json.loads((folder/"series.json").read_text())
    ref=ROOT/state["source"]["capture"]
    if not state["complete"] or state["source"]!=source(ref):
        raise ValueError("missing or modified steering control")
    trials=[]
    for row,first in zip(state["clocks"],DTM_CLOCKS,strict=True):
        path=ROOT/row["folder"]
        if row!=result(ref,path,first): raise ValueError("changed turn clock")
        runs=json.loads((path/"series.json").read_text())["runs"]
        trials.extend(json.loads((ROOT/name/"run.json").read_text()) for name,kind,_ in runs if kind=="time")
    if len(trials)!=6 or settings(trials)!=state["controls"]: raise ValueError("unmatched turn controls")
    return state


@phone()
def series(args):
    adb=connection(args)
    def original():
        base="/sdcard/Android/data/org.pipeknight.toca2.pilot/files/"
        for name,value in control(ORIGINAL)[0]["stream"].items():
            if adb("shell","sha256sum",base+name).split()[0]!=value:
                raise ValueError("changed primary PGS1 on device")
    original()
    if file_hash(ROOT/"toca2-dtm-turn.apk")!=RECORDER:
        raise ValueError("select the archived turn recorder")
    folder=ROOT/time.strftime("dtm-turn-%Y%m%d-%H%M%S")
    folder.mkdir()
    state=dict(complete=False,clocks=[])
    def save():
        (folder/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    print(folder.name,flush=True)
    try:
        ref=args.capture
        if not ref:
            ref=gs_series.main(["toca2","--stage",str(args.stage),"--adb",args.adb,"--port",args.port,
                                "--gs-first",str(DTM_TURN),"--inputs",str(STEERING/"rig-input.txt")])
            compact(ref)
        state["source"]=source(ref)
        save()
        for first in DTM_CLOCKS:
            path=screen(adb,ref,[26,40],False,archive=RENDERER,dispatch_clock=True,turn_clock=first)
            row=result(ref,path,first)
            state["clocks"].append(row)
            controls=json.loads((path/"series.json").read_text())["controls"]
            if state.setdefault("controls",controls)!=controls: raise ValueError("turn controls changed")
            save()
    finally:
        original()
    state["complete"]=True
    save()
    return audit(folder)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--capture",type=Path,help="Recheck the existing private turn capture before new clocks")
    parser.add_argument("--audit",type=Path)
    args=parser.parse_args()
    if not args.audit and not args.stage: parser.error("select the private stage")
    print(json.dumps(audit(args.audit) if args.audit else series(args),indent=2))
