"""Verify a Clio Cup restore against cold boot, then author and replay the private drive."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from clio_grid import CHECKPOINT,END,FIRST,SEED,disc,host,menu
from gs_series import ordered_receipt
from pilot_manifest import file_hash
from rig_report import check_pad,save_audit
from rig_route import center_line,packets
from toca_distance import EE,FILES,digest,execute,inspect,moving
from toca_race_clock import clio_time,trajectory


GRIDS={1:"7ddf000729b78cf7ed571a8034af6b34da8c28411e5901ec3483742522dcea12",
       2:"2d8b7163e8b729cec5a1f9464c3b275ffe00666635906ed95ae713dc43b641a9"}
MINUTE="4528be9f84b8f158faf9ad33320f80efe0a2645c0fe79bd2c9eaef7fbab72281"
HOST=host.BUILD/"clio-distance-v1"
HOST_ID="edecd6f549f9f3cc785b53871a1c7b50acd0fe45d67a2d65cab76e46a8149f45"
ROOT=host.BUILD/"clio-20-v1"
# The vblank scheduler restarts from the actual delivery cycle. Bind the
# author data and the entire clock trace before starting a fixed replay.
SCHEDULES={
    (2,60):({9527:128},
            "24a69466a62fe0571c06949d88e69114dd3a904aeac2d4ce5ce96c897d746b2a",
            "589f82ab3e6a74d7be26974352fdc2d93652d6160cd7acf0a5331e6de2ccd61c",
            "440219ee348ddaafb1184cbadf29a5561ad16d08d7fe1c3d7a583395264f33d6"),
    (2,1200):({9527:128,11812:171,14094:104,32257:504,32260:342,45883:198,59506:128,
               61779:673,70907:334,73180:46},
              "cc632a50856e41310ab07099702ffb606e35fea3e34d5285566dc9ffa85f79d7",
              "982730c805f7cf78721751cd61cb25dc9534f64d68eb73854b15d0b5c1949731",
              "165fb96f8e3555039b875efb65957fb44434253ad2ed8d5b3c1a27861054c3ea"),
}


def schedule(root,version,seconds):
    if (version,seconds)==(1,60): return {},None
    if (version,seconds) not in SCHEDULES:
        raise ValueError("review the Clio author trace before replay")
    late,fields,tape,clocks=SCHEDULES[version,seconds]
    if (file_hash(root/"author/rig-fields.txt")!=fields or
            file_hash(root/"author/rig-recorded.txt")!=tape):
        raise ValueError("different Clio author trace or controller tape")
    return late,clocks


def prefix(capture,version=1):
    grid=host.BUILD/f"clio-grid-v{version}-20"
    proof=grid/"grid-v1.json"
    if file_hash(proof)!=GRIDS[version] or file_hash(HOST)!=HOST_ID:
        raise ValueError("unverified Clio grid or producer")
    cold=json.loads(proof.read_text())
    if any(file_hash(grid/name)!=sha for name,sha in cold["artifacts"].items()):
        raise ValueError("changed cold race evidence")
    boot=json.loads((grid/"launch.json").read_text())
    ref=host.BUILD/f"clio-20-v{version}/restore"
    iso,elf,edges=disc()
    archives={name:file_hash(host.BUILD/name) for name in boot["archives"]}
    if (archives!=boot["archives"] or file_hash(SEED)!=boot["card"] or elf!=boot["elf"] or
            not all(p.resolve().is_relative_to(Path.home()) for p in (grid,HOST,ref,iso,SEED))):
        raise ValueError("different guest, card or workspace")
    state=grid/"rig-clio-7100.state"
    tape=grid/"rig-input.txt"
    road=ref/"rig-road.txt"
    line=center_line(edges,21)
    command=[str(HOST),str(iso),"47"]
    plan=dict(command=command,grid=GRIDS[version],producer=HOST_ID,seed=file_hash(SEED),state=file_hash(state),
              tape=file_hash(tape),rtc=1700000000,limit=END)
    if capture:
        ref.mkdir(parents=True)
        save_audit(ref/"launch.json",plan)
        (ref/state.name).symlink_to(state)
        (ref/tape.name).symlink_to(tape)
        road.write_bytes(line)
        shutil.copyfile(SEED,ref/"probe.ps2")
        if file_hash(ref/"probe.ps2")!=plan["seed"]: raise ValueError("wrong restore card")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(host.BUILD),MESA_SHADER_CACHE_DIR=str(host.BUILD),LP_NUM_THREADS="6")
        with (ref/"host.log").open("x") as log:
            subprocess.run(command,env=env,cwd=ref,stderr=log,stdout=subprocess.DEVNULL,check=True)
    if (json.loads((ref/"launch.json").read_text())!=plan or file_hash(ref/state.name)!=plan["state"] or
            file_hash(ref/tape.name)!=plan["tape"] or road.read_bytes()!=line or (ref/"rig-recorded.txt").exists()):
        raise ValueError("changed Clio restore")
    text=(ref/"host.log").read_text(errors="replace")
    if ("llvmpipe" not in text or text.splitlines().count(f"[state] loaded frame {CHECKPOINT}")!=1 or
            text.splitlines().count("[host-stop] frame limit reached")!=1):
        raise ValueError("incomplete grid restore")
    coverage=ordered_receipt(text,47,clio_end=END)
    def fields(path):
        for line in (path/"rig-fields.txt").read_text().splitlines():
            yield [float(v) if 6<=i<=9 else int(v) for i,v in enumerate(line.split())]
    original=list(fields(grid))
    rows={}
    for f,row in zip(range(CHECKPOINT+1,END+1),fields(ref),strict=True):
        base=original[f-1]
        if (len(row)!=11 or row[0]!=f or not 0<row[2]<=row[3] or row[4]!=base[4] or row[6:10]!=base[6:10]
                or row[4]-original[f-2][4]!=EE//60):
            raise ValueError(f"{f}: Clio restore clock or pose")
        rows[f]=row
    if rows[END][5]!=coverage["batches"]["eligible"]: raise ValueError("wrong MOBILE32 count")
    pad=menu(version)
    cold_polls=[r.split()[2] for r in (grid/"rig-polls.txt").read_text().splitlines() if int(r.split()[0])>=CHECKPOINT]
    for f,packet,s in zip(range(CHECKPOINT,END),cold_polls,(ref/"rig-polls.txt").read_text().splitlines(),strict=True):
        index,t,actual=s.split()
        if (int(index)!=f or packet!=actual or not packet.startswith("ff79") or
                not (rows[f][1] if f>CHECKPOINT else 0)<=int(t)<rows[f+1][1]):
            raise ValueError(f"{f}: Clio restore poll")
        check_pad(bytes.fromhex(actual),pad[f-1])
    for f,s in zip(rows,(ref/"spu2.txt").read_text().splitlines(),strict=True):
        if list(map(int,s.split()))!=[f,(f-CHECKPOINT)*800,(f-CHECKPOINT)*25]:
            raise ValueError(f"{f}: Clio restore mixer")
    raw=ref/"rig-gif.bin"
    sample=packets(raw,7200)
    mobile=digest([r[5] for r in rows.values()])
    artifacts={p:file_hash(ref/p) for p in ("launch.json",tape.name,road.name,"clio-time.txt",*FILES)}
    route=digest([plan,artifacts[road.name],sample["sha256"],mobile])
    receipt=ref/"restore-v1.json"
    clio_time(ref,7229,END)
    save_audit(receipt,dict(grid=GRIDS[version],route=route,artifacts=artifacts,coverage=coverage,gif=sample,
                            mobile=mobile,cold_fields=len(rows)))
    hashes={**archives,**artifacts,HOST.name:HOST_ID,proof.name:GRIDS[version],state.name:plan["state"],
            SEED.name:plan["seed"],receipt.name:file_hash(receipt)}
    print(receipt,file_hash(receipt),route,sample,flush=True)
    return ref,route,sample["sha256"],mobile,(state,SEED,road,raw,rows,hashes)


def first_minute(root,phase,result):
    """Compare the shorter v2 drive with the long replay up to the same field."""
    ref=root.parent/"60s"
    if file_hash(ref/"distance-v1.json")!=MINUTE: raise ValueError("unverified Clio minute")
    short=json.loads((ref/"distance-v1.json").read_text())
    tape=ref/"author/rig-recorded.txt"
    if (file_hash(tape)!=short["matched"]["inputs"] or
            not (root/"author/rig-recorded.txt").read_bytes().startswith(tape.read_bytes())):
        raise ValueError("changed first minute of Clio input")
    for name,start in (("rig-fields.txt",4),("rig-polls.txt",2),("clio-time.txt",1),("spu2.txt",1)):
        base=ref/phase/name
        if file_hash(base)!=short["sources"][phase][name]: raise ValueError("changed Clio control: "+name)
        with (root/phase/name).open() as stream:
            for i,line in enumerate(base.read_text().splitlines()):
                a,b=line.split(),stream.readline().split()
                if not b or a[0]!=b[0] or a[start:]!=b[start:]:
                    raise ValueError(f"{name}: Clio prefix mismatch at row {i}")
    m=result["motion"]
    # These are crossings of the closed QA line, not the HUD lap counter.
    if abs(len(m["forward_wraps"])-m["progress_m"]/m["length_m"])>=1 or not m["forward_wraps"]:
        raise ValueError("inconsistent Clio circuit crossings")
    def epochs(path):
        return [s for s in path.read_text().splitlines() if s.startswith("[ring-field] ")]
    base=ref/phase/"host.log"
    if (file_hash(base)!=short["sources"][phase]["host.log"] or
            epochs(base)!=epochs(root/phase/"host.log")[:short["matched"]["fields"]]):
        raise ValueError("different Clio first-minute palette epochs")
    last=result["end"]
    seconds,_=trajectory((root/phase/"clio-time.txt").read_text().splitlines(),CHECKPOINT+1,last,60,7229)
    samples=digest([seconds[f] for f in range(FIRST,last+1)])
    if samples!="45bf5b360f2be9394a7d2d77f30fad19c2a5b1417c61a873eb2afd8d594db98f":
        raise ValueError("changed Clio race timer across circuits")
    result["timer"]["samples"]=samples


def run(seconds,capture,version=1,author_only=False):
    folder=host.BUILD/f"clio-20-v{version}"
    if seconds==1200 and version==1:
        raise ValueError("the original grid retired; use clio_stop.py --reject")
    grid=prefix(capture and not (folder/"restore").exists(),version)
    if not seconds: return
    root=folder/f"{seconds}s"
    last=FIRST+60*seconds
    if seconds==1200:
        if file_hash(folder/"60s/distance-v1.json")!=MINUTE: raise ValueError("different Clio first minute")
        short=json.loads((folder/"60s/distance-v1.json").read_text())
        if short["route"]!=grid[1] or not short["moving"] or not moving(short["matched"]["motion"]):
            raise ValueError("unverified first minute on this grid")
    evidence={}
    for phase in ("author","fixed"):
        if capture and not (root/phase).exists():
            root.mkdir(exist_ok=True)
            execute("clio",HOST,root,last,phase,grid=grid)
        if phase=="author" and author_only:
            print(root,file_hash(root/phase/"rig-fields.txt"),file_hash(root/phase/"rig-recorded.txt"))
            return
        if phase=="author": late,clocks=schedule(root,version,seconds)
        result,evidence[phase]=inspect("clio",HOST,root,last,phase,grid=grid,late=late)
        if seconds==1200: first_minute(root,phase,result)
        if (result.get("vblank",{}).get("clocks")!=clocks or result["race_frames"]!=48000*seconds or
                result["cycles"]!=EE*seconds+sum(n for f,n in late.items() if f>FIRST)):
            raise ValueError("different Clio clock or audio schedule")
        if phase=="author":
            save_audit(root/"author-v1.json",dict(result=result,sources=evidence[phase]))
            if not moving(result["motion"]): raise ValueError("inspect the Clio Cup route before replay")
            original=result
        elif original!=result: raise ValueError("Clio Cup fixed replay diverged")
    receipt=root/"distance-v1.json"
    save_audit(receipt,dict(game="toca3",route=grid[1],matched=result,sources=evidence,moving=True))
    print(receipt,file_hash(receipt))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version",type=int,choices=GRIDS,default=1)
    p.add_argument("--author-only",action="store_true",help="Stop to review the full vblank schedule before replay")
    p.add_argument("--seconds",type=int,choices=(60,1200))
    p.add_argument("--capture",action="store_true")
    args=p.parse_args()
    if args.author_only and args.seconds!=1200: p.error("review the schedule on the long run")
    run(args.seconds,args.capture,args.version,args.author_only)
