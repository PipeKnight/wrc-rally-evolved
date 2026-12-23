"""Replay a private Tokyo route without live compilers. Keep field inputs, images and EE evidence."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import time

from pilot_manifest import file_hash
from profile_frontend import once
import relink_ee
from tokyo import GUARDS,REPOS,ROOT,challenge,installed,route,select


def observe(text):
    header=Path(__file__).with_name("tokyo_ee.hpp").as_posix()
    start="        record_miss(pc);\n        char reason[64];"
    return f'#include "{header}"\n'+once(text,start,'''        if (pc >= 0x10000u && pc < 0x02000000u && !(pc & 3u)) {
            tokyo_ee::record(pc);
            [[clang::musttail]] return interpret(c, 0u, depth);
        }
'''+start)


def coverage(core,folder):
    code=core.code()
    hits=[]
    pages={}
    by_block=Counter()
    for line in (folder/"entries.txt").read_text().splitlines():
        addr,first,last,n,page,word=line.split()
        pc=int(addr,16)
        first,last,n,page=map(int,(first,last,n,page))
        base=pc&~16383
        if page not in pages:
            pages[page]=(base,(folder/f"ee/{base:08x}-{page}.bin").read_bytes())
        address,data=pages[page]
        off=pc-base
        if (len(data)!=16384 or address!=base or int.from_bytes(data[off:off+4],"little")!=int(word,16)
                or not 0<=first<=last or n<=0 or off%4):
            raise ValueError(f"Bad EE image at {addr}")
        segment=next((k for k,v in code.items() if k<=pc<=k+len(v)-4),None)
        relation="outside"
        if segment is not None:
            at=pc-segment
            length=min(64,len(data)-off,len(code[segment])-at)
            relation="original" if data[off:off+length]==code[segment][at:at+length] else "changed"
        by_block[relation]+=1
        hits.append(dict(pc=addr,first=first,last=last,count=n,page=page,word=word,relation=relation))
    if sorted(pages)!=list(range(1,1+len(pages))): raise ValueError("Missing EE page")
    hits.sort(key=lambda hit:(hit["first"],hit["page"],hit["pc"]))
    (folder/"coverage.json").write_text(json.dumps(hits,indent=2)+"\n")
    return dict(unique=len({v["pc"] for v in hits}),pages=len(pages),kinds=dict(by_block),
                calls=sum(h["count"] for h in hits),hot=sorted(hits,key=lambda h:-h["count"])[:5])


def pictures(folder):
    return {int(f.stem.split("_")[1]):file_hash(f) for f in (folder/"frames").glob("frame_*.ppm")}


def menu(core,source,change,press,shots,limit):
    """Explore a menu from a private cold-run save, checking the unchanged prefix."""
    from tokyo_frames import sheet
    data=json.loads((source/"plan.json").read_text())
    old=data["command"]
    state=source/"result.state"
    saved,=re.findall(r"\[state\] saved frame (\d+) to ",(source/"run.log").read_text(errors="replace"))
    if (source.parent!=core.output or not data["drive"] or data["core"]!=core.metadata or
            data["executable"]!=file_hash(Path(old[0])) or "--load-state" in old or
            not state.is_file() or not int(saved)<shots[0]<change<=shots[-1]<limit or
            sorted(set(shots))!=shots or any(int(p.split(":")[0])<change for p in press)):
        raise ValueError("Invalid checkpoint, inputs or menu window")
    plan=data["route"].copy()
    prefix=[p for p in plan["press"] if int(p.split(":")[0])<change]
    plan.update(press=prefix+press,shots=shots,limit=limit)
    before=pictures(source)
    shared=[f for f in shots if f<change and f in before]
    if not shared: raise ValueError("Include at least one original picture before the new input")
    folder=core.output/time.strftime("menu-%Y%m%d-%H%M%S")
    folder.mkdir()
    for name in ("frames","vu0","vu1"): (folder/name).mkdir()
    env={k:v.replace(str(source),str(folder)) for k,v in data["env"].items()}
    args=[v.replace(str(source),str(folder)) for v in old[:old.index("--frame-at")]]
    args[args.index("--frames")+1]=str(limit)
    args.extend(["--load-state",str(state)])
    for opt,events in (("frame-at",shots),("press",plan["press"]),("axis",plan["axis"])):
        for event in events: args.extend(["--"+opt,str(event)])
    meta=dict(command=args,env=env,core=core.metadata,executable=data["executable"],route=plan,
              source=source.name,state_sha256=file_hash(state),change=change,shared=shared)
    (folder/"plan.json").write_text(json.dumps(meta,indent=2)+"\n")
    with (folder/"run.log").open("wb") as stream:
        subprocess.run(args,cwd=folder,env={**{k:v for k,v in os.environ.items() if not k.startswith("PS2_")},**env},
                       stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,timeout=900,check=True)
    text=(folder/"run.log").read_text(errors="replace")
    images=pictures(folder)
    if (f"[state] loaded frame {saved}" not in text or not re.search(
            rf"\[ee\] stopped after {limit} frames, \d+ cycles: frame limit reached",text)
            or images.keys()!=set(shots) or any(images[f]!=before[f] for f in shared)):
        raise ValueError(f"{folder.name}: inconsistent checkpoint replay")
    sheet(folder)
    return folder


def static_build(core,folder):
    from tokyo_static import location,recordings,seeds,sources
    folder,directory,inputs=location(folder)
    build=json.loads((directory/"build.json").read_text())
    if folder.parent!=core.output or build["core"]!=core.metadata or build["runner"]!=file_hash(directory/"ps2run.exe"):
        raise ValueError("Wrong static executable")
    if core.game=="txrz":
        if sources(core.generated)!=build["sources"]: raise ValueError("Wrong Zero translation")
    else:
        manifest=json.loads((folder/"static/translation.json").read_text())
        if (seeds(core,folder)!=manifest["entries"] or sources(folder/"static/units")!=manifest["sources"]
                or manifest["sources"]!=build["sources"]):
            raise ValueError("Unverified static EE units")
    if "vectors" in build and build["vectors"]["recorded"]!=recordings(inputs):
        raise ValueError("VU recording changed")
    return build


def compare(original,folder,frames,stop,*,strict=True):
    previous=pictures(original)
    if (original/"result.json").exists():
        report=json.loads((original/"result.json").read_text())
        if {int(k):v for k,v in report["shots"].items()}!=previous:
            raise ValueError("Previous images changed")
    prior,=re.findall(r"\[ee\] stopped after (\d+) frames, (\d+) cycles: frame limit reached",
                      (original/"run.log").read_text(errors="replace"))
    changed=[f for f,digest in sorted(frames.items()) if previous.get(f)!=digest]
    comparison=dict(reference=original.name,common=len(frames.keys()&previous.keys()),changed=changed,
                    fields=int(prior[0]),cycles=int(prior[1]),delta_cycles=int(stop[0][1])-int(prior[1]))
    (folder/"comparison.json").write_text(json.dumps(comparison,indent=2)+"\n")
    print("repeat",comparison,flush=True)
    if strict and (changed or not frames or stop[0][:2]!=prior):
        raise ValueError("Desktop images, endpoint or guest cycles changed")


def desktop(core,limit=None,probe=True,checkpoint=None,extra=(),save=None,static=None,drive=False,reference=None):
    plan=challenge(core) if drive else route(core)
    if limit is None: limit=plan["limit"]
    if not 0<limit<=plan["limit"]: raise ValueError("Invalid end field")
    folder=core.output/time.strftime("pc-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    for name in ("frames","ee","vu0","vu1"): (folder/name).mkdir()
    binary=core.runner
    if static:
        from tokyo_static import location
        static=static.resolve(strict=True)
        build=static_build(core,static)
        static,directory,_=location(static)
        binary=directory/"ps2run.exe"
        probe=False
    if probe:
        ninja=ROOT/"wrc-rally-evolved/local/setup/portable/ninja/ninja.exe"
        binary=relink_ee.build(core.runner,ninja,rewrite=observe,destination=core.output/"ee-probe"/core.metadata["slot"])
    env={k:v for k,v in os.environ.items() if not k.startswith("PS2_")}
    switches=dict(PS2_EE_LIVE="0",PS2_VU_LIVE="0",PS2_CARD_TIMING="1",PS2_LANGUAGE="1",
                  PS2_SCALE="1",PS2_GS="gpu",PS2_GPU_BACKEND="vulkan",PS2_NO_BEEP="1",
                  PS2_EE_CXX=str(folder/"disabled"),PS2_VU_CXX=str(folder/"disabled"),
                  PS2_VU_RECORD=str(folder/"vu1"),PS2_VU0_RECORD=str(folder/"vu0"),PS2_INTERP_STATS="1")
    if probe: switches["PS2_INTERP_RANGE"]="0,0"
    if core.game in GUARDS and (drive or core.game=="txrz"):
        switches[GUARDS[core.game]]="1"
    identity=core.metadata["identity"]
    args=[binary]
    if identity.get("selector"): args.append(core.executable)
    args.extend(["--disc",core.disc,"--"+identity["video"].lower(),"--game-dir",folder,
                 "--memcard",folder/"probe.ps2","--no-record","--rtc",str(plan["rtc"]),"--frames",str(limit),
                 "--frames-dir",folder/"frames","--frame-every","0"])
    shots=[f for f in plan["shots"] if f<=limit]
    if limit<plan["limit"] and limit-1 not in shots: shots.append(limit-1)
    for f in shots: args.extend(["--frame-at",str(f)])
    for opt in ("press","axis"):
        for event in plan[opt]:
            if int(event.split(":")[0])<limit: args.extend(["--"+opt,event])
    if checkpoint: args.extend(["--load-state",checkpoint.resolve(strict=True)])
    if save: args.extend(["--save-state",f"{save}:{folder/'result.state'}"])
    args.extend(extra)
    args=list(map(str,args))
    print(folder,core.metadata["slot"],"fields",limit,"command bytes",len(subprocess.list2cmdline(args)),flush=True)
    meta=dict(command=args,env=switches,core=core.metadata,executable=file_hash(binary),shots=shots,limit=limit,
              drive=drive,route=plan)
    (folder/"plan.json").write_text(json.dumps(meta,indent=2)+"\n")
    with (folder/"run.log").open("wb") as stream:
        p=subprocess.run(args,cwd=folder,env=dict(env,**switches),stdin=subprocess.DEVNULL,stdout=stream,
                         stderr=subprocess.STDOUT,timeout=3600)
    text=(folder/"run.log").read_text(errors="replace")
    frames=pictures(folder)
    stop=re.findall(r"\[ee\] stopped after (\d+) frames, (\d+) cycles: (.*)",text)
    alerts=re.findall(r"^.*(?:\[(?:vu|ee)-live|missing code at|unmapped entry|no translation|bad entry|missing translation).*$",text,re.M)
    result=dict(exit=p.returncode,stop=stop,alerts=alerts[:10],shots=frames,
                vu=[len(list((folder/k).glob("*.bin"))) for k in ("vu0","vu1")],
                interp=re.findall(r"\[interp\] (\d+) instructions interpreted in (\d+) entries",text))
    if (folder/"entries.txt").is_file(): result["ee"]=coverage(core,folder)
    if static and "vectors" in build:
        result["vu_registered"]=re.findall(r"\[vu\] compiled in: (\d+) VU1 programs, (\d+) VU0 programs",text)
        result["vu1_misses"]=list(map(int,re.findall(r"\[tokyo-vu\] interpreted=(\d+)",text)))
    (folder/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(folder.name,{**result,"shots":len(frames)},flush=True)
    if (p.returncode or len(stop)!=1 or stop[0][0]!=str(limit) or stop[0][2]!="frame limit reached"
            or alerts or set(shots)!=set(frames) or " on Vulkan" not in text):
        raise ValueError(f"Incomplete offline replay: {folder}")
    if static:
        if "vectors" in build:
            vectors=build["vectors"]
            if (result["vu_registered"]!=[(str(vectors["vu1"]),str(vectors["vu0"]))]
                    or len(result["vu1_misses"])!=1):
                raise ValueError("Wrong VU table or missing VU1 count")
        if not drive: compare(static,folder,frames,stop)
        if result["interp"]: raise ValueError("Static EE missed a live entry")
    if reference:
        reference=reference.resolve(strict=True)
        previous=json.loads((reference/"plan.json").read_text())
        if (reference.parent!=core.output or previous["core"]!=meta["core"] or previous["route"]!=plan
                or previous["executable"]!=meta["executable"] or previous["shots"]!=shots):
            raise ValueError("Different desktop reference")
        compare(reference,folder,frames,stop)
    return folder


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("game",choices=REPOS)
    p.add_argument("--limit",type=int)
    p.add_argument("--stock",action="store_true")
    p.add_argument("--static",type=Path)
    p.add_argument("--save",type=int)
    p.add_argument("--drive",action="store_true")
    p.add_argument("--reference",type=Path)
    a=p.parse_args()
    desktop(select(a.game,*installed(a.game)),a.limit,not a.stock,save=a.save,static=a.static,
            drive=a.drive,reference=a.reference)
