"""Cold boot the stock 20-lap Clio Cup through the menus, with an isolated QA card."""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys

import dtm_host as host
from pilot_manifest import file_hash
from rig_report import check_pad,save_audit


ROOT=host.SRC.parents[1]
QA=ROOT/"toca-race-driver-3/local/qa/scale-race"
SEED=QA/"m1/test.ps2"
RECORDINGS={
    "m1":"f72af7da9286082a642b0ea812e8cfa55581d645ca99ee595108eaf79a6779bc",
    "m2":"9a9c17661518e4d280baf50327f52281602e2a7be693b337ee0a6d62ab5649b2",
    "clio1":"41b4681b14e4332e889fb409c932579ca46155be7e0935e9bf7e6abfa81de7e2",
    "distance-laps-v2":"e5044a37dae55a95087b62c9ef6a3e70d7074e497c23c526c50d2b5bd5ba5a46",
}
SHOTS=(2150,3300,4610,5040,6140,6400,7100,7300)
CONTACT_MENU="47a827509335a0b9ad3f1ae66006dd3f1fffe950ee18ee4cb086c7fa6e42df78"
CONTACT_HUD="f52c46368f4dc94b25e766a97436b4e62e9996c07ae6ad4e5975acd1ba8d18ed"
CHECKPOINT=7100
END=7300
FIRST=7700


def disc():
    iso,=(ROOT/"Disc-Images/toca-race-driver-3").glob("*.iso")
    elf,=(ROOT/"toca-race-driver-3/build/vu1-qa/d1/cache/setup/backend-48b23e1f9a69/games").glob("*/disc/SLUS_211.82")
    with iso.open("rb") as f:
        f.seek(16*2048)
        pvd=f.read(2048)
        sector,n=struct.unpack_from("<I4xI",pvd,158)
        if pvd[:6]!=b"\x01CD001" or not 0<n<=1048576: raise ValueError("invalid ISO root")
        f.seek(sector*2048)
        root=f.read(n)
        files={}
        i=0
        while i<len(root):
            size=root[i]
            if not size:
                i+=2048-i%2048
                continue
            if size<34 or i+size>len(root): raise ValueError("bad directory record")
            files[root[i+33:i+33+root[i+32]].split(b";")[0]]=struct.unpack_from("<I4xI",root,i+2)
            i+=size
        def read(name):
            lba,length=files[name]
            if length>8388608: raise ValueError("invalid boot file")
            f.seek(lba*2048)
            return f.read(length)
        if (read(b"SYSTEM.CNF").splitlines()[:3]!=[b"BOOT2 = cdrom0:\\SLUS_211.82;1",b"VER = 1.02",b"VMODE = NTSC"]
                or read(b"SLUS_211.82")!=elf.read_bytes()):
            raise ValueError("unmatched NTSC boot or cached program")
        start,n=files[b"RDH_1.HUG"]
        if n<1522103168+17612: raise ValueError("missing Hockenheim Short")
        f.seek(start*2048+1522103168)
        route=f.read(17612)
    if hashlib.sha256(route).hexdigest()!="4486325bdc40984e71db7b6b424a81b4eeb7b9f0c919477dab3cc6b08442818b":
        raise ValueError("wrong hoc3.ail layout")
    sys.path.insert(0,str(ROOT/"toca-race-driver-3/scripts"))
    try:
        from Ps2TrackRoute import read_route
    finally:
        sys.path.pop(0)
    main,_,_=read_route(route)
    if (not main.loop or main.lane_ids[:2]!=[0,1] or len(main.events)!=207 or
            [i for i,r in enumerate(main.events) if r[3]==6]!=[0]):
        raise ValueError("not a closed Clio Cup route")
    return iso,file_hash(elf),list(zip(*main.lanes[:2],strict=True))


def recordings(version):
    if version==1: return RECORDINGS
    if version!=2: raise ValueError("unverified Clio setup")
    # Keep the 20-car grid. Change only the stock penalty for contact.
    return {**{k:v for k,v in RECORDINGS.items() if k!="distance-laps-v2"},
            "distance-contact-v2":CONTACT_MENU}


def menu(version=1):
    actions={}
    for name,expected in recordings(version).items():
        path=QA/name/"cmd.json"
        if file_hash(path)!=expected: raise ValueError("wrong desktop menu: "+name)
        cmd=json.loads(path.read_text())
        for i,k in enumerate(cmd):
            if k not in ("--press","--axis"): continue
            f,button,*axis,n=cmd[i+1].split(":")
            mask={"start":8,"right":32,"triangle":4096,"cross":16384,"lx":0,"ly":0}[button]
            state=(mask,int(axis[0]) if button=="lx" else 128,int(axis[0]) if button=="ly" else 128,
                   255 if button=="cross" else 0,0)
            for frame in range(int(f),int(f)+int(n)):
                if frame in actions or frame>=CHECKPOINT: raise ValueError("overlapping or late menu latch")
                actions[frame]=state
    return [actions.get(i,(0,128,128,0,0)) for i in range(1,END+1)]


def run(version,capture):
    binary=host.BUILD/"clio-grid-v1"
    folder=host.BUILD/f"clio-grid-v{version}-20"
    if file_hash(binary)!="893e482796b85b3c038ba62b0105fb4eb66c3b6c830781549beefcf14bb54f48":
        raise ValueError("changed Clio cold boot producer")
    iso,elf,edges=disc()
    if file_hash(SEED)!="79e79dd46524f0e6dd89883763906dfdd42da5f690df621a11957ddfd140734e":
        raise ValueError("wrong disposable profile")
    sources=recordings(version)
    picture=QA/next(reversed(sources))/"frames/frame_06140.ppm"
    expected="f76ca88c840c64f5c6a0d7ce79478c753e806c9270761582dcba7d6c1b7c1f26" if version==1 else CONTACT_HUD
    if file_hash(picture)!=expected:
        raise ValueError("wrong 20-lap desktop reference")
    rows=menu(version)
    tape="".join(f"{i} {' '.join(map(str,row))}\n" for i,row in enumerate(rows,1)).encode()
    cmd=[str(binary),str(iso),"0"]
    plan=dict(command=cmd,binary=file_hash(binary),rtc=1700000000,limit=END,elf=elf,card=file_hash(SEED),
              menu=sources,desktop=file_hash(picture),inputs=hashlib.sha256(tape).hexdigest(),
              archives={k:file_hash(host.BUILD/k) for k in ("osc-ee/libps2game.a","osc-vu/mobile.a","libps2runtime.a")})
    if capture:
        folder.mkdir()
        save_audit(folder/"launch.json",plan)
        (folder/"rig-input.txt").write_bytes(tape)
        shutil.copyfile(SEED,folder/"probe.ps2")
        if file_hash(folder/"probe.ps2")!=plan["card"]: raise ValueError("bad QA card copy")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(host.BUILD),MESA_SHADER_CACHE_DIR=str(host.BUILD),LP_NUM_THREADS="6")
        with (folder/"host.log").open("x") as log:
            subprocess.run(cmd,cwd=folder,env=env,stdout=subprocess.DEVNULL,stderr=log,check=True)
    if json.loads((folder/"launch.json").read_text())!=plan or (folder/"rig-input.txt").read_bytes()!=tape:
        raise ValueError("changed grid inputs")
    text=(folder/"host.log").read_text(errors="replace")
    if ("llvmpipe" not in text or text.count("[state] saved frame 7100 ")!=1 or
            text.splitlines().count("[host-stop] frame limit reached")!=1 or "[state] loaded" in text):
        raise ValueError("incomplete cold Clio boot")
    fields=[r.split() for r in (folder/"rig-fields.txt").read_text().splitlines()]
    for f,r in zip(range(1,END+1),fields,strict=True):
        if int(r[0])!=f or len(r)!=11 or not 0<int(r[2])<=int(r[3]):
            raise ValueError(f"{f}: missing cold picture")
    polls=[r.split() for r in (folder/"rig-polls.txt").read_text().splitlines()]
    for f,(i,t,packet) in zip(range(2100,END),(r for r in polls if int(r[0])>=2100),strict=True):
        if int(i)!=f or not int(fields[f-1][1])<=int(t)<int(fields[f][1]):
            raise ValueError(f"{f}: cold poll clock")
        check_pad(bytes.fromhex(packet),rows[f-1])
    for f in SHOTS:
        magic,extent,peak,raw=(folder/f"grid-{f}.ppm").read_bytes().split(b"\n",3)
        if (magic,extent,peak,len(raw))!=(b"P6",b"511 447",b"255",511*447*3):
            raise ValueError(f"{f}: incomplete NTSC image")
    names=["launch.json","host.log","rig-input.txt","rig-fields.txt","rig-polls.txt","spu2.txt",
           "rig-clio-7100.state",*[f"grid-{f}.ppm" for f in SHOTS]]
    out=dict(artifacts={k:file_hash(folder/k) for k in names},polls=len(polls),checked=END-2100,
             checkpoint=fields[CHECKPOINT-1][4:10],end=fields[-1][4:10],lanes=len(edges))
    save_audit(folder/"grid-v1.json",out)
    print(folder,file_hash(folder/"grid-v1.json"),out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version",type=int,choices=(1,2),default=1)
    p.add_argument("--capture",action="store_true")
    args=p.parse_args()
    run(args.version,args.capture)
