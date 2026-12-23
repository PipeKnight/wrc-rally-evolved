"""Verify the cold 16-lap grid restore, then author and replay 60,000 moving PAL fields."""
import argparse
import json
import os
import shutil
import subprocess

import dtm_host as dtm
from dtm_grid import menu
from gs_series import ordered_receipt
from pilot_manifest import file_hash
from rig_report import check_pad,save_audit
from rig_route import packets
from toca_distance import EE,FILES,digest,execute,inspect,latches,moving,recorded_disc,sources


GRID=dtm.BUILD/"dtm-grid-v1-16"
GRID_ID="e118b98c7be51a77be546a8db96d1931181de5b1c9eed78e6ccd16e64164adb0"
HOST=dtm.BUILD/"dtm-distance-v1"
HOST_ID="4b9ec2f4dd991e06650fcd710f3a40b6ec541006b89d185018026a0c6ec9f5ac"
ROOT=dtm.BUILD/"dtm-16-v1-1200s"
LAST=68700
# system.cpp reschedules each vblank from now(), not the previous deadline.
# Pin the complete author trace before the independent replay. No cycle tolerance.
RESTORE_LAUNCH="3a3787906d6cd959d29e2d22ba8ec964525862e733c8e0cfed4379228e57ee3d"
AUTHOR_LAUNCH="f5597c45a4d3658d12abddccf39c16b43057ea097f5c812fde5a76dc1849622a"
AUTHOR_FIELDS="a1b298764d748112da92726c293d15426c00f4d12ab6141ece890718b97ae40d"
AUTHOR_TAPE="65f62062194e148342cc1a14ea4ded6057b3c5919c6546d2a3641e5a5aa77a69"
MINUTE_TAPE="0bfb18c5717bb2b21e0334bbccb24ceb9db1617ad72f1d27a1ef51e0048f5e68"
DISTANCE="137489b1fa0f7dad21225cd03863f5c3ff50a1e79185bf98df2d34a25bba98c8"
CLOCKS="1a0b188a25399cfc82493dcbae56dea7364db61bdfa464a427daf13e01e4e3e3"
LATE={13344:134,19321:56,19322:303,25341:313,31348:42,37366:123,43353:285,49374:859,
      55374:201,55375:135,61375:1173,61377:7,67395:298}


def prefix(capture):
    proof=GRID/"grid-v1.json"
    if file_hash(proof)!=GRID_ID or file_hash(HOST)!=HOST_ID:
        raise ValueError("unverified cold grid or host producer")
    cold=json.loads(proof.read_text())
    if any(file_hash(GRID/name)!=sha for name,sha in cold["artifacts"].items()):
        raise ValueError("changed grid evidence")
    state=GRID/"rig-dtm-8000.state"
    _,seed,road,_,_,inputs=sources("dtm",HOST)
    original=(dtm.STEERING/"rig-input.txt").read_bytes()
    tape=menu(original)
    if (GRID/"rig-input.txt").read_bytes()!=tape or file_hash(state)==dtm.DTM_STATE:
        raise ValueError("wrong menu or original three-lap checkpoint")
    tape+=b"".join(original.splitlines(keepends=True)[8200:])
    ref=ROOT/"restore"
    iso,=(dtm.SRC.parents[1]/"Disc-Images/toca-race-driver-2").glob("*.iso")
    if not capture: iso=recorded_disc(ref/"launch.json",iso,RESTORE_LAUNCH)
    command=[str(HOST),str(iso),"43"]
    plan=dict(command=command,grid=GRID_ID,producer=HOST_ID,seed=file_hash(seed),state=file_hash(state),
              original=file_hash(dtm.STEERING/"rig-input.txt"),rtc=1700000000,limit=9700)
    if capture:
        ROOT.mkdir()
        ref.mkdir()
        save_audit(ref/"launch.json",plan)
        (ref/"rig-input.txt").write_bytes(tape)
        (ref/state.name).symlink_to(state)
        shutil.copyfile(seed,ref/"probe.ps2")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(dtm.BUILD),MESA_SHADER_CACHE_DIR=str(dtm.BUILD),LP_NUM_THREADS="6")
        print(ref,"restore",flush=True)
        with (ref/"host.log").open("x") as log:
            subprocess.run(command,env=env,cwd=ref,stderr=log,stdout=subprocess.DEVNULL,check=True)
    if (json.loads((ref/"launch.json").read_text())!=plan or file_hash(ref/state.name)!=plan["state"]
            or (ref/"rig-input.txt").read_bytes()!=tape or (ref/"rig-recorded.txt").exists()):
        raise ValueError("changed grid restore")
    text=(ref/"host.log").read_text(errors="replace")
    if ("llvmpipe" not in text or text.splitlines().count("[state] loaded frame 8000")!=1 or
            text.splitlines().count("[host-stop] frame limit reached")!=1):
        raise ValueError("incomplete restore")
    coverage=ordered_receipt(text,43)
    def fields(path):
        for line in (path/"rig-fields.txt").read_text().splitlines():
            yield [float(v) if 6<=i<=9 else int(v) for i,v in enumerate(line.split())]
    base=list(fields(GRID))[7999:]
    rows={}
    for f,row in zip(range(8001,9701),fields(ref),strict=True):
        if (len(row)!=11 or row[0]!=f or row[4]!=base[0][4]+(f-8000)*(EE//50) or
                not 0<row[2]<=row[3] or f<=8200 and row[6:10]!=base[f-8000][6:10]):
            raise ValueError(f"{f}: failed restore clock or pose")
        rows[f]=row
    if rows[9700][5]!=coverage["batches"]["eligible"]:
        raise ValueError("restore mobile coverage")
    pad=latches(ref/"rig-input.txt",ref,9700)
    expected=[s.split()[2] for s in (GRID/"rig-polls.txt").read_text().splitlines() if int(s.split()[0])>=8000]
    if len(expected)!=200: raise ValueError("incomplete cold SIO2 tail")
    for f,line in zip(range(8000,9700),(ref/"rig-polls.txt").read_text().splitlines(),strict=True):
        index,t,packet=line.split()
        if (int(index)!=f or not packet.startswith("ff79") or f<8200 and packet!=expected[f-8000] or
                not (rows[f][1] if f>8000 else 0)<=int(t)<rows[f+1][1]):
            raise ValueError(f"{f}: changed SIO2 response")
        check_pad(bytes.fromhex(packet),pad[f])
    for i,line in enumerate((ref/"spu2.txt").read_text().splitlines(),1):
        if list(map(int,line.split()))!=[8000+i,960*i,30*i]: raise ValueError("missing restore audio")
    if i!=1700: raise ValueError("incomplete restore audio")
    raw=ref/"rig-gif.bin"
    sample=packets(raw,9430)
    mobile=digest([r[5] for r in rows.values()])
    artifacts={p:file_hash(ref/p) for p in ("launch.json","rig-input.txt",*FILES)}
    route=digest([plan,artifacts["rig-input.txt"],sample["sha256"],mobile])
    receipt=ref/"restore-v1.json"
    save_audit(receipt,dict(grid=GRID_ID,route=route,artifacts=artifacts,coverage=coverage,gif=sample,
                            mobile=mobile,cold_fields=200,fields=len(rows)))
    hashes={k:inputs[k] for k in (HOST.name,"libps2game.a","mobile.a","libps2runtime.a",seed.name,road.name)}
    hashes.update(artifacts)
    hashes.update({proof.name:GRID_ID,state.name:plan["state"],receipt.name:file_hash(receipt)})
    print(receipt,file_hash(receipt),route,sample,flush=True)
    return ref,route,sample["sha256"],mobile,(state,seed,road,raw,rows,hashes)


def minute(capture):
    """Price the 16-lap HUD separately, on precisely the first minute of the long tape."""
    grid=prefix(False)
    if file_hash(ROOT/"distance-v1.json")!=DISTANCE or file_hash(ROOT/"author/rig-recorded.txt")!=AUTHOR_TAPE:
        raise ValueError("unverified 16-lap recording")
    source=json.loads((ROOT/"distance-v1.json").read_text())
    last=11700
    root=ROOT/"prefix-60s"
    tape=root/"rig-input.txt"
    data=b"".join((ROOT/"author/rig-recorded.txt").read_bytes().splitlines(keepends=True)[:last])
    if capture:
        root.mkdir()
        tape.write_bytes(data)
    if file_hash(tape)!=MINUTE_TAPE or data!=tape.read_bytes():
        raise ValueError("different long-grid prefix")
    if capture: execute("dtm",HOST,root,last,"fixed",grid=grid,fixed_tape=tape)
    result,evidence=inspect("dtm",HOST,root,last,"fixed",grid=grid,fixed_tape=tape)
    for name in ("rig-fields.txt","rig-polls.txt","spu2.txt"):
        full=ROOT/"fixed"/name
        if file_hash(full)!=source["sources"]["fixed"][name]: raise ValueError("changed long replay")
        with full.open() as stream:
            for i,line in enumerate((root/"fixed"/name).read_text().splitlines()):
                a,b=line.split(),stream.readline().split()
                start={"rig-fields.txt":4,"rig-polls.txt":2,"spu2.txt":1}[name]
                if a[0]!=b[0] or a[start:]!=b[start:]: raise ValueError(f"{name}: different prefix row {i}")
    if result["cycles"]!=60*EE or not moving(result["motion"]) or grid[1]!=source["route"]:
        raise ValueError("incomplete first minute on the long grid")
    receipt=root/"distance-v1.json"
    save_audit(receipt,dict(game="toca2",route=grid[1],matched=result,sources=dict(fixed=evidence),moving=True,long=DISTANCE))
    print(receipt,file_hash(receipt),flush=True)


def run(capture,restore_only):
    grid=prefix(capture and not (ROOT/"restore/restore-v1.json").exists())
    if restore_only: return
    evidence={}
    if (file_hash(ROOT/"author/rig-fields.txt")!=AUTHOR_FIELDS or
            file_hash(ROOT/"author/rig-recorded.txt")!=AUTHOR_TAPE):
        raise ValueError("wrong 16-lap author recording")
    for phase in ("author","fixed"):
        if capture and phase=="fixed" and not (ROOT/phase).exists():
            execute("dtm",HOST,ROOT,LAST,phase,grid=grid)
        result,evidence[phase]=inspect("dtm",HOST,ROOT,LAST,phase,grid=grid,late=LATE,
                                      archive=AUTHOR_LAUNCH if phase=="author" else None)
        if (result["vblank"]["clocks"]!=CLOCKS or result["cycles"]!=1200*EE+sum(LATE.values()) or
                result["race_frames"]!=1200*48000):
            raise ValueError("different 20-minute clock or audio schedule")
        if phase=="author":
            save_audit(ROOT/"author-v1.json",dict(result=result,sources=evidence[phase]))
            if not moving(result["motion"]): raise ValueError("inspect 16-lap driving before replay")
            original=result
        elif original!=result: raise ValueError("fixed 16-lap drive diverged")
    receipt=ROOT/"distance-v1.json"
    save_audit(receipt,dict(game="toca2",route=grid[1],matched=result,sources=evidence,moving=True))
    print(receipt,file_hash(receipt),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture",action="store_true")
    group=p.add_mutually_exclusive_group()
    group.add_argument("--restore-only",action="store_true")
    group.add_argument("--minute",action="store_true")
    args=p.parse_args()
    if args.minute: minute(args.capture)
    else: run(args.capture,args.restore_only)
