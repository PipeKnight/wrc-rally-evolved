"""Check race-clock candidates against the two HUD reads and the full fixed drive."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess

import dtm_host as host
from gs_series import ordered_receipt
from pilot_manifest import file_hash
from rig_report import check_pad,save_audit
from toca_distance import GAMES,digest,latches
from toca_minute import HOST,Minute


# Manually read Race time / TIME (not Lap time / LAP) on the stock steering tape.
HUD={
    "dtm": [(8700,1176,"78f9a385b659ce496f9086ca17335ca2586e45e43720b40bedc22a1fe7fca0f7"),
            (9650,3075,"ac8f82a9fb8a9f5eca651ea658a251c12fbe21e1ff51e9f9a3460b8159460aca")],
    "osc": [(5400,19659,"1100a5d0615531856077de9b403b190add6ce340a0c31d510acdfd9dae23d7bf"),
            (6350,21243,"e3173d0868400e53756cb8520e718cea70fb4963b22cac12763a579674ef778a")],
}


def clocks(text,first,last,hz,anchors):
    lines=text.splitlines()
    if not lines or list(map(int,lines[0].split()))!=[first,last,hz,len(lines)-1]:
        raise ValueError("incomplete timer observation")
    output={}
    for row in lines[1:]:
        addr,scale,floating,*words=map(int,row.split())
        if (addr%4 or not 0<=addr<32<<20 or scale not in (1,hz,100,120,1000,10000,65536,1000000)
                or floating not in (0,1) or len(words)!=last-first+1 or not 0<=min(words)<=max(words)<1<<32):
            raise ValueError("invalid guest clock candidate")
        key=f"{addr:08x}/{'f' if floating else 'u'}/{scale}"
        if key in output: raise ValueError("duplicate guest clock")
        if floating:
            words=struct.unpack(f"<{len(words)}f",struct.pack(f"<{len(words)}I",*words))
        seconds=[v/scale for v in words]
        steps=[b-a for a,b in zip(seconds,seconds[1:])]
        offsets=[seconds[f-first]-cs/100 for f,cs,_ in anchors]
        error=max(abs(t-seconds[0]-i/hz) for i,t in enumerate(seconds))
        if (not all(map(math.isfinite,seconds)) or min(steps)<0 or error>=.095 or abs(offsets[0])>=.25):
            raise ValueError("invalid timer trajectory")
        output[key]=dict(first_s=seconds[0],last_s=seconds[-1],steps=sum(v>0 for v in steps),
                         min_s=min(steps),max_s=max(steps),hud_offsets_s=offsets,max_error_s=error,
                         samples=digest(seconds))
    return output


def endurance(capture):
    """Keep only DTM race clocks which survive lap changes on the 16-lap grid."""
    import dtm_endurance as dtm
    ref,route,sample,_,controls=dtm.prefix(False)
    state,seed,_,_,_,_=controls
    source=dtm.ROOT/"author-v1.json"
    original=json.loads(source.read_text())
    matched=original["result"]
    tape=dtm.ROOT/"author/rig-recorded.txt"
    binary=host.BUILD/"dtm-timer-v1"
    folder=dtm.ROOT/"timer"
    iso,=(host.SRC.parents[1]/"Disc-Images/toca-race-driver-2").glob("*.iso")
    if (file_hash(binary)!="f70beba8135b6df50e7c6929a7653a3ab59eff808987c4a145d20564ff5f9c64" or
            file_hash(tape)!=dtm.AUTHOR_TAPE or matched["vblank"]["clocks"]!=dtm.CLOCKS or
            original["sources"]["rig-fields.txt"]!=dtm.AUTHOR_FIELDS or
            not all(p.resolve().is_relative_to(Path.home()) for p in (binary,tape,iso,seed,state,folder))):
        raise ValueError("unverified long timer inputs")
    command=[str(binary),str(iso),"43","fixed",str(dtm.LAST)]
    plan=dict(command=command,producer=file_hash(binary),route=route,author=file_hash(source),
              state=file_hash(state),tape=file_hash(tape),seed=file_hash(seed),rtc=1700000000)
    if capture:
        folder.mkdir()
        save_audit(folder/"launch.json",plan)
        (folder/state.name).symlink_to(state)
        (folder/"rig-input.txt").symlink_to(tape)
        shutil.copyfile(seed,folder/"probe.ps2")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(host.BUILD),MESA_SHADER_CACHE_DIR=str(host.BUILD),LP_NUM_THREADS="6")
        with (folder/"host.log").open("x") as log:
            subprocess.run(command,cwd=folder,env=env,stderr=log,stdout=subprocess.DEVNULL,check=True)
    text=(folder/"host.log").read_text(errors="replace")
    if (json.loads((folder/"launch.json").read_text())!=plan or file_hash(folder/state.name)!=plan["state"] or
            file_hash(folder/"rig-input.txt")!=dtm.AUTHOR_TAPE or (folder/"rig-recorded.txt").exists() or
            file_hash(folder/"rig-gif.bin")!=sample or file_hash(folder/"spu2.txt")!=matched["spu2"] or
            text.splitlines().count("[state] loaded frame 8000")!=1 or "llvmpipe" not in text or
            text.splitlines().count("[host-stop] frame limit reached")!=1 or ordered_receipt(text,43)!=matched["coverage"]):
        raise ValueError("different long timer workload")
    base=dtm.ROOT/"author"
    for name in ("rig-fields.txt","rig-polls.txt"):
        if file_hash(base/name)!=original["sources"][name]: raise ValueError("changed author trace")
        for a,b in zip((base/name).read_text().splitlines(),(folder/name).read_text().splitlines(),strict=True):
            x,y=a.split(),b.split()
            if x[0]!=y[0] or x[4:]!=y[4:] or name=="rig-polls.txt" and x[2]!=y[2]:
                raise ValueError(f"{x[0]}: different timer run {name}")
    times=folder/"clock-candidates.txt"
    candidates=clocks(times.read_text(),8700,dtm.LAST,50,HUD["dtm"])
    valid=[key for key,v in candidates.items() if v["steps"]==60000 and v["max_error_s"]<.001 and
           all(.029<offset<.051 for offset in v["hud_offsets_s"])]
    if not valid: raise ValueError("no continuous DTM race timer")
    receipt=folder/"timers-v1.json"
    names=("launch.json","host.log","rig-fields.txt","rig-polls.txt","spu2.txt","rig-gif.bin",times.name)
    save_audit(receipt,dict(artifacts={p:file_hash(folder/p) for p in names},candidates=candidates,valid=valid))
    print(receipt,file_hash(receipt),len(valid),valid[:4],valid[-4:],candidates[valid[0]])


def run(key,capture):
    game,mode,ref,_,sample,_=GAMES[key]
    minute=Minute(game,host.BUILD.parent)
    m=minute.matched
    first,last,hz=m["first"],m["end"],m["hz"]
    binary=host.BUILD/f"{key}-timer-v1"
    folder=host.BUILD/(binary.name+"-60s")
    iso,=(host.SRC.parents[1]/"Disc-Images"/ref.parents[2].name).glob("*.iso")
    checkpoint=ref.parent/("run-20261221-020726/rig-dtm-8000.state" if key=="dtm" else
                           "run-20261221-051318/rig-osc-5100.state")
    seed=ref.parent.parent/"qa/scale-race/blank-profile.ps2" if key=="dtm" else None
    original=minute.tape.parents[1]/"fixed/launch.json"
    if file_hash(original)!=json.loads((minute.tape.parents[1]/HOST[game][1]).read_text())["sources"]["fixed"]["launch.json"]:
        raise ValueError("changed fixed launch manifest")
    prior=json.loads(original.read_text())["inputs"]
    files=[checkpoint,ref/"rig-input.txt",host.BUILD/f"{key}-ee/libps2game.a",host.BUILD/f"{key}-vu/mobile.a",
           host.BUILD/"libps2runtime.a"]
    if seed: files.append(seed)
    if (any(file_hash(p)!=prior[p.name] for p in files) or
            any(file_hash(ref/f"test-{f}.png")!=sha for f,_,sha in HUD[key])):
        raise ValueError("different race or HUD reference")
    pad=latches(minute.tape,ref,last)
    command=[str(binary),str(iso),str(mode),"fixed",str(last)]
    plan=dict(command=command,binary=file_hash(binary),fixed=minute.source,tape=m["inputs"],
              hud=[list(row) for row in HUD[key]],rtc=1700000000)
    if capture:
        if not all(p.resolve().is_relative_to(Path.home()) for p in [*files,binary,iso,minute.tape]):
            raise ValueError("run in the private Linux workspace")
        folder.mkdir()
        save_audit(folder/"launch.json",plan)
        (folder/checkpoint.name).symlink_to(checkpoint)
        (folder/"rig-input.txt").symlink_to(minute.tape)
        if seed: shutil.copyfile(seed,folder/"probe.ps2")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(host.BUILD),MESA_SHADER_CACHE_DIR=str(host.BUILD),LP_NUM_THREADS="6")
        with (folder/"host.log").open("x") as log:
            subprocess.run(command,cwd=folder,env=env,stderr=log,stdout=subprocess.DEVNULL,check=True)
    text=(folder/"host.log").read_text(errors="replace")
    start=min(minute.host)-1
    if (json.loads((folder/"launch.json").read_text())!=plan or file_hash(folder/"rig-input.txt")!=m["inputs"] or
            file_hash(folder/checkpoint.name)!=prior[checkpoint.name] or (folder/"rig-recorded.txt").exists() or
            file_hash(folder/"rig-gif.bin")!=sample or file_hash(folder/"spu2.txt")!=m["spu2"] or
            text.splitlines().count(f"[state] loaded frame {start}")!=1 or "llvmpipe" not in text or
            text.splitlines().count("[host-stop] frame limit reached")!=1 or ordered_receipt(text,mode)!=m["coverage"]):
        raise ValueError("different timer workload")
    rows={start:0}
    for (f,expected),line in zip(minute.host.items(),(folder/"rig-fields.txt").read_text().splitlines(),strict=True):
        r=[float(v) if 6<=i<=9 else int(v) for i,v in enumerate(line.split())]
        if len(r)!=11 or r[0]!=f or r[4:10]!=expected or r[1]<=rows[f-1] or not 0<r[2]<=r[3]:
            raise ValueError(f"{f}: different timer producer")
        rows[f]=r[1]
    packets=[]
    for f,line in zip(range(start,last),(folder/"rig-polls.txt").read_text().splitlines(),strict=True):
        index,t,packet=line.split()
        if int(index)!=f or not rows[f]<=int(t)<rows[f+1]:
            raise ValueError(f"{f}: wrong poll")
        check_pad(bytes.fromhex(packet),pad[f])
        packets.append(packet)
    if digest(packets)!=m["wire"]: raise ValueError("changed controller replies")
    candidates=clocks((folder/"clock-candidates.txt").read_text(),first,last,hz,HUD[key])
    names=("launch.json","host.log","rig-fields.txt","rig-polls.txt","spu2.txt","rig-gif.bin","clock-candidates.txt")
    out=dict(artifacts={p:file_hash(folder/p) for p in names},fixed=minute.source,candidates=candidates)
    receipt=folder/"timers-v1.json"
    save_audit(receipt,out)
    print(receipt,file_hash(receipt),len(candidates))
    for name,c in list(candidates.items())[:12]: print(name,c)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=[*HUD,"dtm-16"])
    p.add_argument("--capture",action="store_true")
    args=p.parse_args()
    if args.key=="dtm-16": endurance(args.capture)
    else: run(args.key,args.capture)
