"""Recheck two cold Tokyo runs and compare their native scanout with the ARM64 pilot."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

import android_rgb
from osc_picture import phone_rgb
from pilot_manifest import build_inputs,file_hash
from rig_report import save_audit
from tokyo import GUARDS,REPOS,challenge,pilot
from tokyo_desktop import pictures
from tokyo_device import joined_apk,media_reference,selection,verify
from tokyo_frames import sheet


HEADER=b"P6\n640 448\n255\n"


def picture_checks(core,frames):
    tests={"txrz":("Counters",frames/"frame_09660.ppm"),
           "txrd2":("Hakone",frames),"txr3":("Camera",frames)}
    if core.game not in tests: return
    name,target=tests[core.game]
    subprocess.run([sys.executable,"-B",core.repo/f"scripts/Check-{name}.py",target],check=True)


def desktop(core,stamp,folder):
    if folder.parent!=core.output or not re.fullmatch(r"pc-\d{8}-\d{6}",folder.name):
        raise ValueError("Expected a private Tokyo desktop challenge")
    plan=json.loads((folder/"plan.json").read_text())
    report=json.loads((folder/"result.json").read_text())
    log=(folder/"run.log").read_text(errors="replace")
    route=challenge(core)
    env=plan["env"]
    expected=dict(PS2_EE_LIVE="0",PS2_VU_LIVE="0",PS2_SCALE="1",PS2_GS="gpu",PS2_GPU_BACKEND="vulkan",
                  PS2_INTERP_STATS="1",PS2_LANGUAGE="1",PS2_CARD_TIMING="1",
                  PS2_VU_RECORD=str(folder/"vu1"),PS2_VU0_RECORD=str(folder/"vu0"))
    if core.game in GUARDS: expected[GUARDS[core.game]]="1"
    cmd=plan["command"]
    prefix=[cmd[0]]
    if core.metadata["identity"].get("selector"): prefix.append(str(core.executable))
    prefix+=["--disc",str(core.disc),"--"+core.metadata["identity"]["video"].lower(),
             "--game-dir",str(folder),"--memcard",str(folder/"probe.ps2"),"--no-record",
             "--rtc",str(route["rtc"]),"--frames",str(route["limit"]),"--frames-dir",str(folder/"frames"),
             "--frame-every","0"]
    for opt,key in (("frame-at","shots"),("press","press"),("axis","axis")):
        for value in route[key]: prefix.extend(["--"+opt,str(value)])
    if (cmd!=prefix or file_hash(Path(cmd[0]))!=stamp["runner"] or plan["executable"]!=stamp["runner"]
            or plan["core"]!=core.metadata or not plan["drive"] or plan["route"]!=route
            or any(env.get(k)!=v for k,v in expected.items()) or " on Vulkan" not in log):
        raise ValueError(f"{folder.name}: inconsistent cold route or graphics settings")
    count=stamp["vectors"]["vu1"]
    stop,=re.findall(r"^\[ee\] stopped after (\d+) frames, (\d+) cycles: frame limit reached$",log,re.M)
    if (report["exit"] or report["alerts"] or report["interp"] or report["vu"]!=[0,0]
            or report["vu1_misses"]!=[0] or report["stop"]!=[[*stop,"frame limit reached"]]
            or int(stop[0])!=route["limit"] or report["vu_registered"]!=[[str(count),"0"]]
            or re.findall(r"^\[tokyo-vu\] interpreted=(\d+)$",log,re.M)!=["0"]
            or f"[vu] compiled in: {count} VU1 programs, 0 VU0 programs" not in log.splitlines()
            or re.search(r"\[(?:ee-live|vu-live|interp)\]|missing code at|unmapped entry|bad entry",log)
            or any(any((folder/unit).glob("*.bin")) for unit in ("vu0","vu1"))):
        raise ValueError(f"{folder.name}: incomplete static coverage or incorrect endpoint")
    shots=pictures(folder)
    if (sorted(shots)!=route["shots"] or {str(k):v for k,v in shots.items()}!=report["shots"]):
        raise ValueError("Missing or altered PC pictures")
    for f in shots:
        ppm=(folder/f"frames/frame_{f:05}.ppm").read_bytes()
        if (not ppm.startswith(HEADER) or len(ppm)!=len(HEADER)+640*448*3
                or len(set(ppm[len(HEADER):]))<10):
            raise ValueError(f"Blank or unexpected native scanout at {f}")
    start,end=pilot(core)["moving"]
    moving=[shots[f] for f in range(start,end+1,100)]
    if len(set(moving))!=len(moving): raise ValueError("Repeated moving checkpoint")
    return dict(cycles=int(stop[1]),shots=shots)


def pair(core,stamp,paths):
    first,second=[p.resolve(strict=True) for p in paths]
    if first==second or (first/"run.log").samefile(second/"run.log"):
        raise ValueError("Need two distinct cold runs")
    reference=desktop(core,stamp,first)
    if desktop(core,stamp,second)!=reference:
        raise ValueError("Desktop images or cycles differ")
    picture_checks(core,first/"frames")
    result=dict(game=core.game,desktop=[first.name,second.name],runner=stamp["runner"],
                route=pilot(core),**reference)
    (second/"cold-pair.json").write_text(json.dumps(result,indent=2)+"\n")
    print(core.game,"cold pair",first.name,second.name,len(reference["shots"]),"PPMs",reference["cycles"],"cycles")
    return result


def package(core,stage,stamp,*,joined=None):
    apk=joined_apk(core,joined) if joined else core.output/(core.game+"-tokyo.apk")
    digest=file_hash(apk)
    archived=core.output/"private-controls"/digest[:12]/apk.name
    inputs=build_inputs(apk,core.game,stage)
    if file_hash(archived)!=digest or inputs["staged_archives_sha256"][f"arm64-v8a-{core.game}-vu.a"]!=stamp["archive"]:
        raise ValueError("Missing or different Tokyo archive")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        icon,=[p for p in z.namelist() if p.endswith("/pilot_icon.png")]
        if (z.read(icon)!=(core.output/"launcher-icon.png").read_bytes()
                or b"matchesCore" not in z.read("classes.dex")
                or b"Java_org_pipeknight_mobile_Probe_rig" not in native or core.executable.read_bytes() in native
                or not all(v.encode() in native for v in inputs["staged_archives_sha256"].values())
                or core.game in GUARDS and GUARDS[core.game].encode() not in native):
            raise ValueError("Incorrect artwork, JNI, renderer guard or game archives")
    print(core.game,"APK",digest,"native",inputs["libpilot_sha256"],flush=True)
    result=dict(apk=digest,inputs=inputs,tokyo_vu=stamp,tokyo_media=media_reference(core))
    if joined: result["tokyo_joined"]=digest
    return result


def compare_images(core,path,reference,*,require=True):
    shots=reference["shots"]
    if {p.name for p in path.glob("test-*.png")}!={f"test-{f}.png" for f in shots}:
        raise ValueError("Missing or additional Android pictures")
    folder=core.output/reference["desktop"][0]
    details={}
    measured={}
    with tempfile.TemporaryDirectory(dir=path) as tmp:
        frames=Path(tmp)/"frames"
        frames.mkdir()
        for f,digest in sorted(shots.items()):
            filename=f"frame_{int(f):05}.ppm"
            source=folder/"frames"/filename
            if file_hash(source)!=digest: raise ValueError("Desktop picture changed")
            ppm=source.read_bytes()
            if not ppm.startswith(HEADER): raise ValueError("unexpected desktop pixel format")
            pc=ppm[len(HEADER):]
            png=path/f"test-{f}.png"
            rgb=phone_rgb(png,640,448)
            (frames/filename).write_bytes(HEADER+rgb)
            delta=android_rgb.measure(pc,rgb,640,448)
            entry=dict(png=file_hash(png),rgb=hashlib.sha256(rgb).hexdigest(),ppm=digest,different=delta["different"])
            measured[f]=dict(ppm=digest,png=entry["png"],**delta)
            # Keep the original exact evidence and its hash for arithmetic experiments.
            if delta["different"]:
                pt=delta["first"]
                entry["first"]=dict(x=pt["x"],y=pt["y"],pc=pt["expected"],phone=pt["actual"])
            details[f]=entry
        different={f:v["different"] for f,v in details.items() if v["different"]}
        result=dict(reference=folder.name,extent=[640,448],pictures=details,different=different)
        save_audit(path/"picture-audit.json",result)
        sheet(Path(tmp))
        (Path(tmp)/"review.png").replace(path/"review.png")
        picture_checks(core,frames)
    result["visual"]=android_rgb.record(path,folder,(640,448),measured,require=require)
    return result


def cold(core,path,reference,build):
    manifest=json.loads((path/"run.json").read_text())
    if any(manifest[k]!=v for k,v in build.items()) or manifest["route"]!=reference["route"]:
        raise ValueError("Different mobile core, route or archives")
    outcome=verify(path,core)
    if outcome["clean"]: raise ValueError("Missing diagnostic pictures")
    compare_images(core,path,reference)
    if "tokyo_joined" in build:
        from tokyo_device import graphics_work
        for folder in reference["desktop"]:
            pc=(core.output/folder/"run.log").read_text(errors="replace")
            if graphics_work(pc,len(reference["shots"]))!=outcome["joined"]:
                raise ValueError("different joined Tokyo GS, GIF, VIF or dispatch counts")
    if any(outcome["cumulative"]) or outcome["endpoint_cycles"]!=reference["cycles"]:
        raise ValueError("New interpreter dispatch or different guest clock")
    return outcome


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("game",choices=REPOS)
    p.add_argument("desktop",type=Path,nargs=2)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--phone",type=Path,nargs="+")
    args=p.parse_args()
    core,_,stamp=selection(args.game,args.stage)
    controls=pair(core,stamp,args.desktop)
    build=package(core,args.stage,stamp)
    for path in args.phone or []: cold(core,path,controls,build)
