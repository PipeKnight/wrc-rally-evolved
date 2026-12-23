"""Select prepared English Tokyo cores by disc layout and complete executable bytes."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import runpy
import struct
import sys

from pilot_manifest import file_hash

ROOT=Path(__file__).resolve().parents[2]
REPOS={"txrz":"tokyo-xtreme-racer-zero","txrd2":"tokyo-xtreme-racer-drift-2",
       "txrd":"tokyo-xtreme-racer-drift","txr3":"tokyo-xtreme-racer-3"}
WINDOWS={"txrz":(12600,13200),"txrd2":(9400,10300),"txrd":(7800,8400),"txr3":(17200,18100)}
MASKS={"up":16,"right":32,"down":64,"left":128,"start":8,"cross":16384,"square":32768,"triangle":4096,"r2":512}
GUARDS={"txrz":"PS2_TXRZ_HUD","txrd2":"PS2_TXRD2_FOLIAGE_GUARD","txr3":"PS2_TXR3_CAMERA_GUARD"}


@dataclass
class Core:
    game: str
    repo: Path
    runner: Path
    disc: Path
    executable: Path
    generated: Path
    metadata: dict

    @property
    def output(self):
        return self.repo/"local/android"

    def code(self):
        elf=self.executable.read_bytes()
        if sha256(elf).hexdigest()!=self.metadata["elf_sha256"]:
            raise ValueError("Selected ELF changed")
        # Map only the part actually backed by the DVD, not zero-filled BSS.
        pos=struct.unpack_from("<I",elf,28)[0]
        size,count=struct.unpack_from("<HH",elf,42)
        if size!=32 or not count: raise ValueError("Invalid program table")
        segments={}
        for i in range(count):
            kind,off,base,_,n,mem,flags,_=struct.unpack_from("<8I",elf,pos+size*i)
            if kind!=1 or not flags&1 or not n: continue
            if n>mem or off+n>len(elf) or base+mem>0x02000000 or base in segments:
                raise ValueError("Invalid EE text segment")
            segments[base]=elf[off:off+n]
        if not any(a<=self.metadata["entry"]<a+len(data) for a,data in segments.items()):
            raise ValueError("ELF entry outside executable segments")
        return segments


def installed(game):
    repo=ROOT/REPOS[game]
    qa=ROOT/REPOS["txr3"]/"local/qa"
    prefix="ultra*" if game=="txr3" else "ultra*/"+repo.name
    runner,=qa.glob(prefix+f"/build/ps2-native-recomp-*/build/native-{game}-*/ps2run.exe")
    disc,=(p for p in (ROOT/"Disc-Images"/repo.name).iterdir() if p.suffix.lower()==".iso")
    return runner,disc


def image_type(backend):
    # Each prepared build owns its ISO reader. Do not reuse another game's import.
    scripts=backend/"scripts"
    spec=importlib.util.spec_from_file_location("tokyo_disc",scripts/"disc.py")
    reader=importlib.util.module_from_spec(spec)
    sys.path.insert(0,str(scripts))
    try:
        spec.loader.exec_module(reader)
    finally:
        sys.path.pop(0)
    return reader.Image


def select(game,runner,disc):
    repo=ROOT/REPOS[game]
    runner=runner.resolve(strict=True)
    disc=disc.resolve(strict=True)
    backend=runner.parents[2]
    if not backend.is_relative_to(ROOT) or "local" not in backend.parts or runner.name!="ps2run.exe":
        raise ValueError("Expected a private prepared build")
    inspect=runpy.run_path(str(repo/"scripts/Inspect-Disc.py"))
    image=image_type(backend)(disc)
    with image.file:
        identity,elf=inspect["inspect"](image,*(["english"] if "LANGUAGES" in inspect else []))
        entries={row[0].upper():row for row in image.files()}
        cfg=inspect["read_file"](image,entries["SYSTEM.CNF"],4096)
        loader=identity.get("selector") or identity["program"]
        stub=inspect["read_file"](image,entries[loader],32*1024*1024)
    slot=inspect["runner_slot"](backend,identity,elf)
    if not slot.startswith(game+"-") or runner.parent!=backend/"build"/("native-"+slot):
        raise ValueError("No matching prepared runner for this executable")
    store=backend/"games"/slot
    program=store/"core.elf" if identity.get("selector") else store/"disc"/identity["program"]
    if program.read_bytes()!=elf: raise ValueError("Selected ELF differs from cached runner")
    generated=backend/"generated"/slot
    if not (generated/"table.cpp").is_file(): raise ValueError("Missing EE table")
    archives=list(inspect["ARCHIVES"])
    if identity.get("selector"):
        expected,resource=inspect["LANGUAGES"]["english"]
        if identity["program"]!=expected: raise ValueError("Wrong language core")
        if resource not in archives: archives.append(resource)
    info=dict(game=game,slot=slot,identity=identity,boot=loader,archives=archives,disc_bytes=image.size,
              config_sha256=sha256(cfg).hexdigest(),boot_sha256=sha256(stub).hexdigest(),
              elf_bytes=len(elf),elf_sha256=sha256(elf).hexdigest(),entry=struct.unpack_from("<I",elf,24)[0],
              compiler_tree=backend.name,runner_sha256=file_hash(runner))
    c=Core(game,repo,runner,disc,program,generated,info)
    c.code()
    return c


def negative(core):
    inspector=runpy.run_path(str(core.repo/"scripts/Inspect-Disc.py"))
    elf=core.executable.read_bytes()
    backend=core.runner.parents[2]
    for pos in (len(elf)//2,len(elf)-1):
        altered=elf[:pos]+bytes([elf[pos]^1])+elf[pos+1:]
        if inspector["runner_slot"](backend,core.metadata["identity"],altered)==core.metadata["slot"]:
            raise ValueError("An incompatible revision reused the runner")
    wrong={}
    for other in REPOS:
        if other==core.game: continue
        _,image=installed(other)
        try:
            select(core.game,core.runner,image)
        except ValueError as exc:
            wrong[other]=str(exc)
        else:
            raise ValueError(f"Wrong disc accepted: {other}")
    return dict(rejected_discs=wrong,altered_bytes_rejected=2)


def route(core):
    game=core.game
    script=(core.repo/"scripts/Test-Route.ps1").read_text()
    groups=[v.split() for v in re.findall(r"\('([0-9]+:[0-9a-z: ]+)' -split ' '\)",script)]
    shots=list(map(int,re.search(r"\$frames = @\(([0-9,]+)\)",script)[1].split(",")))
    press=groups[0]
    axis=[]
    if game=="txrz":
        press=[v for v in press if int(v.split(":")[0])<8390]+groups[1]
        press+=[f"{n}:r2:9" for n in range(12000,14800,24)]+groups[2][:3]
        shots=shots[:7]+[8650,9660,12300,13200,13560,14400,15400,15640,15990,16100,16800,18400]
    elif game=="txrd2":
        press=[v for v in press if int(v.split(":")[0])<=8050]+groups[1]
        samples=list(map(int,(core.repo/"scripts/hakone-steering.txt").read_text().split()))
        if len(samples)!=1510 or min(samples)<0 or max(samples)>255: raise ValueError("Invalid Hakone input")
        i=0
        while i<len(samples):
            j=i+1
            while j<len(samples) and samples[j]==samples[i]: j+=1
            if samples[i]!=128: axis.append(f"{8600+10*i}:lx:{samples[i]}:{10*(j-i)}")
            i=j
        shots+=list(map(int,re.search(r"\$frames \+= (15000,[0-9,]+)",script)[1].split(",")))
    elif game=="txrd":
        press+=groups[1]
        shots+=list(map(int,re.search(r"\$frames \+= (12360,[0-9,]+)",script)[1].split(",")))
    else:
        battle=script.split("if ($Battle) {",1)[1].split("$options.FrameLimit",1)[0]
        press=[v for v in press if int(v.split(":")[0])<12500]+re.findall(r"'(\d+:[a-z0-9]+:\d+)'",battle)
        shots=list(map(int,re.search(r"\$frames = @\(([0-9,]+)\)",battle)[1].split(",")))
    if press[-1]!={"txrz":"17350:cross:12","txrd2":"39300:cross:12","txrd":"16450:cross:12",
                    "txr3":"26470:cross:12"}[game] or sorted(set(shots))!=shots:
        raise ValueError("Review updated desktop QA route")
    return dict(press=press,axis=axis,shots=shots,limit=28400 if game=="txr3" else shots[-1]+30,rtc=1700000000)


def challenge(core):
    """Keep the original coverage scripts reproducible; explicitly play the race replay."""
    plan=route(core)
    if core.game=="txrz":
        # Release the throttle before the results menu can consume Cross as a selection.
        plan["press"][plan["press"].index("12480:cross:3600")]="12480:cross:2520"
        # Acknowledge the score first. Down during the score animation is ignored.
        plan["press"]=plan["press"][:-3]+["16300:cross:12","16450:down:10","16550:cross:12",
                                        "17800:start:12","18250:up:10","18350:cross:12","19350:cross:12"]
        plan["axis"]=["12650:lx:164:12","12675:lx:92:12","12880:lx:96:9","12905:lx:160:9"]
        plan["shots"]=[f for f in plan["shots"] if f<=16100]+[
            16380,16510,16900,17350,17740,18150,18300,18700,19300,19900]
        plan["limit"]=20000
    elif core.game=="txrd":
        plan["press"]=[v for v in plan["press"] if int(v.split(":")[0])<12190]+[
            "12190:cross:12","13800:start:12","14300:triangle:12","15000:cross:12",
            "15450:right:12","15600:right:12","15800:cross:12","16400:cross:12","17100:triangle:12"]
        plan["axis"]=["7870:lx:161:10","7890:lx:95:10","8090:lx:96:12","8120:lx:160:12"]
        plan["shots"]=[f for f in plan["shots"] if f<=11900]+[12360,12800,13200,13750,13990,14250,14700,15200,15750,16100,16600,18100]
        plan["limit"]=18200
    elif core.game=="txr3":
        plan["axis"]=["17350:lx:164:10","17375:lx:92:10","17600:lx:96:8","17625:lx:160:8"]
        # Triangle leaves playback; Start only pauses it. Return to the garage
        # through Free Run and stop before the original memory-card sequence.
        plan["press"]=[v for v in plan["press"] if int(v.split(":")[0])<19955]+[
            "19955:cross:12","20100:down:10","20200:cross:12","21700:triangle:12","22150:cross:12",
            "23600:start:12","23955:up:9","24055:cross:10","24210:left:10","24305:cross:10"]
        plan["shots"]=[2700]+[f for f in plan["shots"] if f<=18300]+[
            19400,19800,20000,20170,20330,20600,21000,21300,21600,22000,22400,22800,
            23400,23900,24145,24550,25100,25600]
        plan["limit"]=25700
    elif core.game=="txrd2":
        # Select the trackside replay rather than saving a replay file on the QA card.
        plan["press"]=[v for v in plan["press"] if int(v.split(":")[0])<24500]+[
            "24500:right:10","24900:cross:12","26500:start:12","26800:up:12","27000:cross:12",
            "27500:right:10","27620:right:10","27740:right:10","27900:cross:12","28500:triangle:10"]
        plan["shots"]=[f for f in plan["shots"] if f<=23600]+[
            24300,24750,25200,25700,26200,26700,26900,27400,27850,28100,28450,28900,29500,29900]
        plan["limit"]=30000
    start,end=WINDOWS[core.game]
    plan["shots"]=sorted(set(plan["shots"])|set(range(start,end+1,100)))
    return plan


def pilot(core):
    plan=challenge(core)
    steps=[]
    for event in plan["press"]:
        f,button,n=event.split(":")
        steps.append([int(f),int(n),MASKS[button]])
    axis=[]
    for event in plan["axis"]:
        f,stick,value,n=event.split(":")
        if stick!="lx": raise ValueError("Unsupported Tokyo replay axis")
        axis.append([int(f),int(n),2,int(value)])
    start,end=WINDOWS[core.game]
    return dict(name=core.metadata["slot"],start=start,moving=[start,end],limit=(plan["limit"]+99)//100*100,
                hz=50 if core.metadata["identity"]["video"]=="PAL" else 60,rtc=plan["rtc"],
                steps=steps,axis=axis,shots=plan["shots"])


def moving_route(core):
    """Keep 100 paced fields beyond the window so shutdown cannot affect the last sample."""
    plan=pilot(core)
    limit=plan["moving"][1]+100
    # Report only the executed prefix. The APK still registers the complete
    # AxisPress table; only digital steps travel in the instrumentation command.
    return dict(plan,limit=limit,steps=[[a,min(n,limit-a),m] for a,n,m in plan["steps"] if a<limit],
                axis=[[a,min(n,limit-a),i,v] for a,n,i,v in plan["axis"] if a<limit],shots=[])


def staged(core,stage):
    location=stage/("arm64-v8a-"+core.game)
    stamp=json.loads((location/"selection.json").read_text())
    if (any(stamp[k]!=value for k,value in core.metadata.items()) or
            (location/"core.elf").read_bytes()!=core.executable.read_bytes()):
        raise ValueError("Different staged core")
    expected={name:digest for digest,name in map(str.split,(location/"checksums.txt").read_text().splitlines())}
    if expected!={name:file_hash(location/name) for name in ("core.elf","libps2game.a","selection.json")}:
        raise ValueError("Different staged EE library")
    return stamp


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",nargs="+",choices=REPOS)
    for g in parser.parse_args().game:
        c=select(g,*installed(g))
        plan=route(c)
        result=dict(**c.metadata,**negative(c),desktop=plan)
        c.output.mkdir(exist_ok=True,parents=True)
        (c.output/"selection.json").write_text(json.dumps(result,indent=2)+"\n")
        print(g,result["identity"],result["elf_sha256"],result["rejected_discs"],"mutations",
              result["altered_bytes_rejected"],"fields",plan["limit"],"axis holds",len(plan["axis"]))
