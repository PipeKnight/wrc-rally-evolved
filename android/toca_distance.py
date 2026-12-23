"""Extend the pinned TOCA latches in a private host run, then replay without the driver."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from audio_budget import EE,RATE
import dtm_host as dtm
from gs_series import ordered_receipt
from ordered_live import FEEDBACK_PRESENTS,ROUTES,TOUR_PRESENTS
import osc_host as osc
from pilot_manifest import file_hash
from rig_report import check_pad,records,save_audit
from rig_route import osc_edges,osc_line


GAMES={"dtm":("toca2",43,dtm.STEERING,dtm.DTM_ROUTE,dtm.SAMPLE,FEEDBACK_PRESENTS),
       "osc":("toca3",47,osc.STEERING,osc.ROUTES[True],osc.SAMPLES[True],TOUR_PRESENTS[47])}
ROADS={"dtm":"d71b1ad9c6f12eb6a65ccbf522ca1b05aa69562526faebb8d8c5b2127dfdde00",
       "osc":"7b67683c32e9cf066681a04b794712f22ecc8aafe5c144bcf0d05a921c647881"}
FILES=("host.log","rig-fields.txt","rig-polls.txt","spu2.txt","rig-gif.bin")


def digest(data):
    return hashlib.sha256(json.dumps(data,separators=(",",":")).encode()).hexdigest()


def dtm_edges(points):
    """Reconstruct the two outside QA lanes from the local Hockenheim route."""
    sys.path.insert(0,str(dtm.SRC.parents[1]/"toca-race-driver-3/scripts"))
    try:
        from Rd2AssetCatalog import read_index
    finally:
        sys.path.pop(0)
    iso,=(dtm.SRC.parents[1]/"Disc-Images/toca-race-driver-2").glob("*.iso")
    with iso.open("rb") as f:
        package=read_index(f,1864258*2048,iso.stat().st_size,1)
        if not package: raise ValueError("missing Hockenheim QA package")
        (offset,size),=[(at,n) for name,at,n in package.entries if name=="hoc.aid"]
        f.seek(package.sector*2048+offset)
        raw=f.read(size)
    n=len(points)
    if n!=314 or raw[:8]!=bytes.fromhex("060d012000053a01") or len(raw)<12+40*n:
        raise ValueError("unexpected QA lane table")
    a,b=[struct.iter_unpack("<2f",raw[12+i*8*n:12+(i+1)*8*n]) for i in (0,4)]
    edges=list(zip(a,b,strict=True))
    if [tuple((x+y)*.5 for x,y in zip(u,v)) for u,v in edges]!=points:
        raise ValueError("QA line is not centered between lanes 0 and 4")
    return edges


def sources(key,binary):
    game,mode,ref,route,sample,_=GAMES[key]
    meta,rows,_,_=records(ref)
    if key=="dtm":
        qa=dtm.ROOT.parent/"qa/scale-race"
        road=qa/"race-line.txt"
        seed=qa/"blank-profile.ps2"
        state=dtm.ROOT/"run-20261221-020726/rig-dtm-8000.state"
        if file_hash(seed)!=meta["route"]["rig-seed.ps2"] or file_hash(state)!=dtm.DTM_STATE:
            raise ValueError("unmatched DTM checkpoint or seed card")
        raw=ref/"rig-gif.bin"
    else:
        osc.controls(ref,True)
        state=osc.CHECK
        road=osc.ROOT/"run-20261221-063413/rig-road.txt"
        if road.read_bytes()!=osc_line(osc.ROOT): raise ValueError("different road on disc")
        seed=None
        raw=dtm.BUILD/"osc-map-v8-15/rig-gif.bin"
    if (meta["game"]!=game or meta["route_id"]!=route or file_hash(state)!=meta["inputs"]["initial_state_sha256"]
            or file_hash(road)!=ROADS[key] or file_hash(raw)!=sample):
        raise ValueError("wrong producer inputs")
    files=[binary,state,road,ref/"rig-input.txt",ref/"run.json",ref/"rig-fields.txt",ref/"rig-polls.txt",
           raw,dtm.BUILD/f"{key}-ee/libps2game.a",dtm.BUILD/f"{key}-vu/mobile.a",dtm.BUILD/"libps2runtime.a"]
    if seed: files.append(seed)
    return state,seed,road,raw,rows,{p.name:file_hash(p) for p in files}


def execute(key,binary,folder,limit,phase,*,grid=None,fixed_tape=None,raster=None):
    if key=="clio" and not grid: raise ValueError("use the dedicated Clio Cup checkpoint")
    if fixed_tape and phase!="fixed": raise ValueError("a fixed tape cannot drive the author")
    game,mode,ref,route,sample,_=GAMES["osc" if key=="clio" else key]
    iso,=(dtm.SRC.parents[1]/"Disc-Images"/ref.parents[2].name).glob("*.iso")
    if grid:
        ref,route,sample,_,controls=grid
    else:
        controls=sources(key,binary)
    state,seed,road,raw,_,hashes=controls
    target=folder/phase
    target.mkdir()
    tape=ref/"rig-input.txt" if phase=="author" else fixed_tape or folder/"author/rig-recorded.txt"
    command=[binary,iso,str(mode),phase,str(limit)]
    save_audit(target/"launch.json",dict(route=route,command=list(map(str,command)),inputs=hashes,
                                         tape=file_hash(tape),driver=phase=="author"))
    env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
             XDG_RUNTIME_DIR=str(dtm.BUILD),MESA_SHADER_CACHE_DIR=str(dtm.BUILD),LP_NUM_THREADS="6")
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        work=Path(tmp)
        (work/state.name).symlink_to(state)
        if seed: shutil.copyfile(seed,work/"probe.ps2")
        if phase=="author": (work/"rig-road.txt").symlink_to(road)
        (work/"rig-input.txt").symlink_to(tape)
        print(target,phase,limit,flush=True)
        with (target/"host.log").open("x") as log:
            subprocess.run(command,env=env,cwd=work,stderr=log,stdout=raster or subprocess.DEVNULL,check=True)
        if file_hash(work/"rig-gif.bin")!=sample or (work/"rig-recorded.txt").exists()!=(phase=="author"):
            raise ValueError("different GIF prefix or unexpected driver")
        if raster is None: (target/"rig-gif.bin").symlink_to(raw)
        else: (target/"rig-gif.bin").hardlink_to(raw)
        for name in (*FILES[1:-1],*(["rig-recorded.txt"] if phase=="author" else [])):
            (work/name).replace(target/name)
        if key=="clio": (work/"clio-time.txt").replace(target/"clio-time.txt")


def latches(path,ref,last):
    tape=path.read_bytes()
    if not tape.startswith((ref/"rig-input.txt").read_bytes()): raise ValueError("changed latch prefix")
    inputs=[None]
    for line in tape.splitlines():
        f,mask,lx,ly,gas,brake=map(int,line.split())
        if f!=len(inputs) or not 0<=mask<=65535 or not all(0<=v<=255 for v in (lx,ly,gas,brake)):
            raise ValueError(f"{f}: invalid latch")
        inputs.append((mask,lx,ly,gas,brake))
    if len(inputs)!=last+1: raise ValueError("incomplete tape")
    return inputs


def progress(points,positions,*,edges=None,first_field=None):
    """Unwrap nearest-segment projections on the closed QA line, including lap crossings."""
    segments=[]
    length=0.
    for i,((x,z),(u,v)) in enumerate(zip(points,points[1:]+points[:1])):
        dx,dz=u-x,v-z
        span=math.hypot(dx,dz)
        if not span: raise ValueError("duplicate QA waypoint")
        segments.append((x,z,dx/span,dz/span,span,length,i))
        length+=span
    results=[]
    for x,z,fx,fz in positions:
        if not math.isfinite(x+z+fx+fz) or not .75<math.hypot(fx,fz)<1.1:
            raise ValueError("missing player pose")
        best=math.inf
        for a,b,dx,dz,span,at,i in segments:
            u,v=x-a,z-b
            t=(u*dx+v*dz)
            t=0 if t<0 else span if t>span else t
            u-=dx*t
            v-=dz*t
            err=u*u+v*v
            if err<best:
                best=err
                projection=at+t
                j,ratio=i,t/span
        margin=None
        if edges is not None:
            half=(math.dist(*edges[j])*(1-ratio)+math.dist(*edges[(j+1)%len(edges)])*ratio)/2
            margin=half-math.sqrt(best)
        results.append((projection,math.sqrt(best),margin))
    steps=[math.remainder(b[0]-a[0],length) for a,b in zip(results,results[1:])]
    minimum=min(math.dist(a[:2],b[:2]) for a,b in zip(positions,positions[25:]))
    heading=[math.atan2(fx,fz) for x,z,fx,fz in positions]
    turn=max(abs(math.degrees(math.remainder(t-heading[0],math.tau))) for t in heading)
    output=dict(length_m=length,progress_m=sum(steps),reverse_m=-sum(min(v,0) for v in steps),
                min_move_25_m=minimum,max_step_m=max(map(abs,steps)),turn_deg=turn,
                max_offset_m=max(r[1] for r in results))
    if edges is not None:
        output.update(min_margin_m=min(r[2] for r in results),outside_fields=sum(r[2]<0 for r in results))
    if first_field is not None:
        output["forward_wraps"]=[first_field+i for i,(a,b) in enumerate(zip(results,results[1:]),1)
                                 if a[0]-b[0]>length/2]
    return output


def recorded_disc(path,iso,sha):
    """Keep immutable pre-migration commands as evidence, never as execution paths."""
    if file_hash(path)!=sha: raise ValueError("unrecognized historical launch")
    old=Path(json.loads(path.read_text())["command"][1])
    if old.name!=iso.name or old.parent.name!=iso.parent.name:
        raise ValueError("different source disc")
    return old


def inspect(key,binary,folder,last,phase,*,grid=None,archive=None,late=None,fixed_tape=None):
    game,mode,ref,route,sample,mobile=GAMES["osc" if key=="clio" else key]
    checkpoint,first,short,hz=ROUTES[game]
    if key=="clio":
        from clio_grid import CHECKPOINT,END,FIRST,disc
        if not grid: raise ValueError("missing Clio Cup restore")
        checkpoint,first,short=CHECKPOINT,FIRST,END
    iso,=(dtm.SRC.parents[1]/"Disc-Images"/ref.parents[2].name).glob("*.iso")
    if grid:
        ref,route,sample,mobile,controls=grid
    else:
        controls=sources(key,binary)
    state,seed,road,raw,base,hashes=controls
    target=folder/phase
    if fixed_tape and phase!="fixed": raise ValueError("a fixed tape cannot drive the author")
    tape=fixed_tape or folder/"author/rig-recorded.txt"
    inputs=latches(tape,ref,last)
    if archive: iso=recorded_disc(target/"launch.json",iso,archive)
    if late is None: late={}
    if late and (not grid or any(not short<f<=last or not 0<n<EE//hz for f,n in late.items())):
        raise ValueError("invalid pinned vblank schedule")
    launch=json.loads((target/"launch.json").read_text())
    if (launch!=dict(route=route,command=[str(binary),str(iso),str(mode),phase,str(last)],inputs=hashes,
                     tape=file_hash(ref/"rig-input.txt" if phase=="author" else tape),driver=phase=="author")
            or (target/"rig-recorded.txt").exists()!=(phase=="author") or file_hash(target/"rig-gif.bin")!=sample):
        raise ValueError("different launch or GIF sample")
    text=(target/"host.log").read_text(errors="replace")
    if ("llvmpipe" not in text or text.splitlines().count("[host-stop] frame limit reached")!=1 or
            text.splitlines().count(f"[state] loaded frame {checkpoint}")!=1):
        raise ValueError("incomplete host execution")
    coverage=ordered_receipt(text,mode,clio_end=last if key=="clio" else None)
    rows={}
    def lines(name):
        return (line.split() for line in (target/name).read_text().splitlines())
    for f,r in zip(range(checkpoint+1,last+1),lines("rig-fields.txt"),strict=True):
        row=[float(v) if 6<=i<=9 else int(v) for i,v in enumerate(r)]
        if (len(row)!=11 or row[0]!=f or not 0<row[2]<=row[3] or
                f>checkpoint+1 and (row[4]-rows[f-1][4]!=EE//hz+late.get(f,0) or row[1]<=rows[f-1][1] or
                                    row[2]<rows[f-1][3] or row[5]<rows[f-1][5]) or
                f<=short and (row[4]!=base[f][4] or row[6:10]!=base[f][6:10])):
            raise ValueError(f"{f}: clock, pose or submission divergence")
        rows[f]=row
    if digest([rows[f][5] for f in base])!=mobile or rows[last][5]!=coverage["batches"]["eligible"]:
        raise ValueError("changed prefix or dispatch coverage")
    reference=[line.split()[2] for line in (ref/"rig-polls.txt").read_text().splitlines()]
    polls=[]
    for f,(index,tick,packet) in zip(range(checkpoint,last),lines("rig-polls.txt"),strict=True):
        data=bytes.fromhex(packet)
        if (int(index)!=f or data[:2]!=b"\xff\x79" or not (rows[f][1] if f>checkpoint else 0)<=int(tick)<rows[f+1][1]
                or f<short and packet!=reference[f-checkpoint]):
            raise ValueError(f"{f}: SIO2 divergence")
        check_pad(data,inputs[f])
        polls.append(packet)
    for f,line in zip(rows,lines("spu2.txt"),strict=True):
        frames=(f-checkpoint)*(RATE//hz)
        if list(map(int,line))!=[f,frames,frames//32]: raise ValueError(f"{f}: inactive or missing SPU2 batch")
    positions=[rows[f][6:10] for f in range(first,last+1)]
    points=[tuple(map(float,s.split()[:2])) for s in road.read_text().splitlines()]
    if key=="clio": edges=disc()[2]
    elif key=="osc": edges=list(zip(*osc_edges(osc.ROOT),strict=True))
    else: edges=dtm_edges(points)
    move=progress(points,positions,edges=edges,first_field=first if key=="clio" and last-first==72000 else None)
    sticks=[v[1] for v in inputs[first:last]]
    move.update(steering_changes=sum(a!=b for a,b in zip(sticks,sticks[1:])),stick_range=[min(sticks),max(sticks)])
    matched=dict(coverage=coverage,fields=len(rows),sio2=len(polls),first=first,end=last,hz=hz,
                 inputs=file_hash(tape),wire=digest(polls),spu2=file_hash(target/"spu2.txt"),
                 guest=digest([r[4:10] for r in rows.values()]),cycles=rows[last][4]-rows[first][4],
                 race_frames=(last-first)*(RATE//hz),motion=move)
    if late:
        matched["vblank"]=dict(late=[[f,late[f]] for f in sorted(late)],extra_cycles=sum(late.values()),
                               clocks=digest([r[4] for r in rows.values()]))
    names=("launch.json",*FILES)
    if key=="clio":
        from toca_race_clock import clio_time
        matched["timer"]=clio_time(target,first,last)
        if any(a[:2]==b[:2] for a,b in zip(positions,positions[1:])):
            raise ValueError("missing Clio position update")
        names+=("clio-time.txt",)
    evidence={p:file_hash(target/p) for p in names}
    print(phase,matched["guest"],move,flush=True)
    return matched,evidence


def moving(move):
    return (move["progress_m"]>0 and move["reverse_m"]==0 and move["min_move_25_m"]>=.5
            and move["max_step_m"]<3 and move["turn_deg"]>=30 and move["steering_changes"]>0
            and move["outside_fields"]==0)


def run(key,seconds,version,*,build=False,capture=False):
    game=GAMES[key][0]
    _,first,_,hz=ROUTES[game]
    last=first+seconds*hz
    binary=dtm.BUILD/f"{key}-distance-v{version}"
    folder=dtm.BUILD/f"{binary.name}-{seconds}s"
    if build:
        if binary.exists(): raise FileExistsError(binary)
        dtm.build(binary.name,diagnostic=lambda work: None,osc=key=="osc")
    if capture: folder.mkdir()
    evidence={}
    for phase in ("author","fixed"):
        if capture: execute(key,binary,folder,last,phase)
        result,evidence[phase]=inspect(key,binary,folder,last,phase)
        if phase=="author": original=result
        elif original!=result: raise ValueError("fixed replay diverged from author")
    valid=moving(result["motion"])
    receipt=folder/("lanes-v2.json" if key=="dtm" else "audit.json")
    save_audit(receipt,dict(game=game,matched=result,sources=evidence,moving=valid))
    print(folder,file_hash(receipt),"moving",valid)
    if not valid: raise ValueError("inspect route before extending it")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=GAMES)
    p.add_argument("--version",type=int,default=1)
    p.add_argument("--seconds",type=int,choices=(60,1200),default=60)
    p.add_argument("--build",action="store_true")
    p.add_argument("--capture",action="store_true")
    args=p.parse_args()
    run(args.key,args.seconds,args.version,build=args.build,capture=args.capture)
