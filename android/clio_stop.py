"""Reproduce the failed Clio drive through its first stopped timer and inspect the late HUD."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from clio_endurance import ROOT,HOST,disc,host,prefix
from gs_series import ordered_receipt
from pilot_manifest import file_hash
from rig_report import check_pad,save_audit
from toca_distance import digest,latches,moving,progress
from toca_race_clock import trajectory


SOURCE=ROOT/"1200s/author"
TARGET=ROOT/"stop-v1"
LAST=36700
PINS={"rig-fields.txt":"54d6be19a97be65806f5932aeca4d9916251518f6cd6b404f575cacf4d36a48d",
      "rig-recorded.txt":"4d62f26220a7abd04bd25392afc41cb2d7783c4eb6f6174ed4b557659b0253c3",
      "clio-time.txt":"0a4e3079116baad11353702b4052343dc2eb7f8fdcef0870563e3bc7806e5ec0",
      "host.log":"154a6a01a940abdef5b93fadd73551657a26e08658658e4aa8e60a106a030c10",
      "launch.json":"a857b207d1188f14001e46110523a8f5d909aaade02c59c43cbae41395c56833"}
PINS.update({"rig-polls.txt":"d23c4253c7d56a91d6326efa805207872ccdfa193d2ed9633f6df4f7f83eb67f",
             "spu2.txt":"45822c628dad36b3a8692f8edb5b29d031152407e950e15f35f3b8226b34f8aa",
             "rig-gif.bin":"e2d136b64dcd173955819296467c21027b86713fb7b69093c2381dbcb50265a1"})


def stopped(times,poses):
    seconds,_=trajectory(times[:36358-7100],7101,36358,60,7229)
    if len(times)!=len(poses) or len(times)<=36462-7100:
        raise ValueError("incomplete retirement")
    held=times[36358-7101].split()[1:]
    for f,line in enumerate(times[36358-7100:],36359):
        i,*words=line.split()
        # The primary stays frozen. Both lap mirrors are cleared as the
        # driving scene closes, on the first repeated position.
        if int(i)!=f or words!=(held if f<36463 else [held[0],"0","0"]):
            raise ValueError(f"{f}: different stopped clock")
    i=36462-7101
    if poses[i-1][:2]==poses[i][:2] or any(v[:2]!=poses[i][:2] for v in poses[i:]):
        raise ValueError("different terminal position")
    return seconds[36358]


def rejection(ref,route,sample,controls,iso,edges):
    """Document the failed author, including all fields after the last driving picture."""
    _,_,road,_,_,inputs=controls
    end=79700
    plan=dict(route=route,command=[str(HOST),str(iso),"47","author",str(end)],inputs=inputs,
              driver=True,tape=file_hash(ref/"rig-input.txt"))
    if (json.loads((SOURCE/"launch.json").read_text())!=plan or file_hash(SOURCE/"rig-gif.bin")!=sample
            or (SOURCE.parent/"fixed").exists() or (SOURCE.parent/"author-v1.json").exists()):
        raise ValueError("unmatched or already promoted author")
    pad=latches(SOURCE/"rig-recorded.txt",ref,end)
    text=(SOURCE/"host.log").read_text()
    try: ordered_receipt(text,47,clio_end=end)
    except ValueError as exc:
        if str(exc)!="incomplete palette ring interval": raise
    else: raise ValueError("unexpected full palette journal")
    cuts=[36463,*range(36473,36503)]
    missing=set(cuts)
    epochs=[int(s.split()[1]) for s in text.splitlines() if s.startswith("[ring-field] ")]
    if (epochs!=[i for i in range(7100,end) if i not in missing] or
            text.count("[pace] 72569 new pictures in 72600 refreshes")!=1 or
            text.splitlines().count("[host-stop] frame limit reached")!=1):
        raise ValueError("unexpected cadence or missing pictures")
    def rows(name): return (s.split() for s in (SOURCE/name).read_text().splitlines())
    poses=[]
    packets=[]
    previous=active=0
    # SPU2 kept delivering frames across the transition, but 887 batches
    # were silent. This signature belongs only to the rejected recording.
    transition={36431:14,**dict.fromkeys(range(36432,36467),0),36467:24}
    for f,row,poll,audio in zip(range(7101,end+1),rows("rig-fields.txt"),rows("rig-polls.txt"),rows("spu2.txt"),strict=True):
        index,tick,packet=poll
        active+=transition.get(f,25)
        if (len(row)!=11 or int(row[0])!=f or int(index)!=f-1 or not previous<=int(tick)<int(row[1]) or
                not packet.startswith("ff79") or list(map(int,audio))!=[f,(f-7100)*800,active]):
            raise ValueError(f"{f}: incomplete Clio author evidence")
        previous=int(row[1])
        check_pad(bytes.fromhex(packet),pad[f-1])
        poses.append(tuple(map(float,row[6:10])))
        packets.append(packet)
    seconds=stopped((SOURCE/"clio-time.txt").read_text().splitlines(),poses)
    points=[tuple(map(float,s.split()[:2])) for s in road.read_text().splitlines()]
    motion=progress(points,poses[7700-7101:36358-7100],edges=edges)
    motion["steering_changes"]=sum(a[1]!=b[1] for a,b in zip(pad[7700:36357],pad[7701:36358],strict=True))
    if not moving(motion): raise ValueError("earlier route failure")
    result=dict(accepted=False,route=route,sources=PINS,epochs=len(epochs),missing=cuts,wire=digest(packets),
                spu2=dict(frames=len(poses)*800,active=active,silent=len(poses)*25-active,
                          first_silent_batch_field=36431,last_silent_batch_field=36467),
                fields=len(poses),sio2=len(packets),last_timer_update=36358,seconds=seconds,last_motion=36462,
                secondary_timers_cleared=36463,
                prefix=dict(first=7700,last=36358,motion=motion))
    target=SOURCE.parent/"rejected-stop-v1.json"
    save_audit(target,result)
    print(target,file_hash(target),motion,flush=True)


def run(build,capture,reject=False):
    ref,route,sample,_,controls=prefix(False)
    state,seed,_,_,_,_=controls
    binary=host.BUILD/"clio-stop-v1"
    iso,_,edges=disc()
    if any(file_hash(SOURCE/k)!=v for k,v in PINS.items()): raise ValueError("wrong stopped drive")
    if reject: return rejection(ref,route,sample,controls,iso,edges)
    latches(SOURCE/"rig-recorded.txt",ref,79700)
    tape=b"".join((SOURCE/"rig-recorded.txt").read_bytes().splitlines(keepends=True)[:LAST])
    if build:
        if binary.exists(): raise FileExistsError(binary)
        host.build(binary.name,osc=True,clio=True,clio_stop=True)
    cmd=[str(binary),str(iso),"47","fixed",str(LAST)]
    original={k:v for k,v in PINS.items() if k not in ("rig-polls.txt","spu2.txt","rig-gif.bin")}
    plan=dict(command=cmd,binary=file_hash(binary),route=route,source=original,card=file_hash(seed),
              state=file_hash(state),full_dispatch_from=36280)
    if capture:
        if not all(p.resolve().is_relative_to(Path.home()) for p in (binary,state,seed,iso,TARGET)):
            raise ValueError("non-native replay path")
        TARGET.mkdir()
        save_audit(TARGET/"launch.json",plan)
        (TARGET/"rig-input.txt").write_bytes(tape)
        (TARGET/state.name).symlink_to(state)
        shutil.copyfile(seed,TARGET/"probe.ps2")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(host.BUILD),MESA_SHADER_CACHE_DIR=str(host.BUILD),LP_NUM_THREADS="6")
        with (TARGET/"host.log").open("x") as log:
            subprocess.run(cmd,cwd=TARGET,env=env,stdout=subprocess.DEVNULL,stderr=log,check=True)
    if (json.loads((TARGET/"launch.json").read_text())!=plan or file_hash(TARGET/state.name)!=plan["state"] or
            (TARGET/"rig-input.txt").read_bytes()!=tape or file_hash(TARGET/"rig-gif.bin")!=sample or
            (TARGET/"host.log").read_text().splitlines().count("[host-stop] frame limit reached")!=1):
        raise ValueError("wrong Clio retirement workload")
    files=["rig-fields.txt","rig-polls.txt","clio-time.txt","spu2.txt"]
    for name in files:
        a=(SOURCE/name).read_text().splitlines()[:LAST-7100]
        b=(TARGET/name).read_text().splitlines()
        for x,y in zip(a,b,strict=True):
            def stable(line):
                row=line.split()
                if name=="rig-fields.txt": return [row[0],*row[4:]]
                if name=="rig-polls.txt": return [row[0],row[2]]
                return row
            if stable(x)!=stable(y): raise ValueError(f"{name}: diverged at {x.split()[0]}")
    times=(TARGET/"clio-time.txt").read_text().splitlines()
    poses=[s.split()[6:8] for s in (TARGET/"rig-fields.txt").read_text().splitlines()]
    stopped(times,poses)
    for f in (36330,36365,36440,36580,36700):
        name=f"grid-{f}.ppm"
        head,size,peak,raw=(TARGET/name).read_bytes().split(b"\n",3)
        if (head,size,peak,len(raw))!=(b"P6",b"511 447",b"255",511*447*3): raise ValueError(name)
        files.append(name)
    result=dict(timer_stopped=36359,pose_stopped=36463,route=route,accepted=False,
                evidence={n:file_hash(TARGET/n) for n in [*files,"launch.json","host.log","rig-input.txt"]})
    save_audit(TARGET/"stopped-v1.json",result)
    print(TARGET,file_hash(TARGET/"stopped-v1.json"))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build",action="store_true")
    p.add_argument("--capture",action="store_true")
    p.add_argument("--reject",action="store_true",help="Reconstruct only the failed 20-minute author")
    args=p.parse_args()
    if args.reject and (args.build or args.capture): p.error("the rejection audit is read-only")
    run(args.build,args.capture,args.reject)
