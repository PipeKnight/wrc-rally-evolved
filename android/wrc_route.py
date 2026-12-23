"""Reconcile WRC SS1 input, car transform, camera and the stage's own distance counters."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import struct

from android_rgb import compare_pngs
from floor_plan import sections
from gs_audit import maps
from pilot_manifest import file_hash
from rig_report import records
from wrc_stage import CHECKPOINT,tape


TRACK=0xf04f90
EXTENT=(512,510)
FLOOR_SHOTS=("test-14000.png","test-14500.png","test-14599.png")
PLAYER=0x1cf0920
STATION=0x1ccf890
CAMERA=0x5604c0
GRID=0x10205a0
OFFSETS=(PLAYER+48,PLAYER+32,PLAYER+144,STATION,CAMERA+48,CAMERA+32,STATION-32,STATION-16)
SAMPLE=struct.Struct("<32f")
FLOOR="6a52e9e7b681132cb0d923480e55b84eef130603896705be0793b69f966d133c"


def project(points,p):
    """Nearest projection in XZ. The guest uses a different curved interpolation."""
    x,z=p[0],p[2]
    best=(math.inf,)
    for i,(a,b) in enumerate(zip(points,points[1:])):
        dx,dz=b[0]-a[0],b[2]-a[2]
        t=max(0,min(1,((x-a[0])*dx+(z-a[2])*dz)/(dx*dx+dz*dz)))
        rx,rz=x-a[0]-t*dx,z-a[2]-t*dz
        best=min(best,(math.hypot(rx,rz),5*(i+t),(rz*dx-rx*dz)/math.hypot(dx,dz)))
    return best


def road(floor):
    meta=json.loads((floor/"run.json").read_text())
    if (meta["game"]!="wrc" or meta["floor"]!="record" or meta["plan_sha256"]!=FLOOR
            or meta["inputs"]["initial_state_sha256"]!=CHECKPOINT):
        raise ValueError("use the pinned two-snapshot SS1 floor control")
    anchors={}
    with ExitStack() as stack:
        plan=maps(stack,floor/"floor-plan.bin")
        if hashlib.sha256(plan).hexdigest()!=FLOOR: raise ValueError("different SS1 plan")
        parts=sections(plan)
        a,b=parts["guest"]
        prev=0
        for f,_,_,ee,io,upto in struct.iter_unpack("<6Q",plan[a:b]):
            if f in (14280,14590):
                start=parts["snapshots"][0]+8*(prev+(ee+7)//8+(io+7)//8)
                if start+(34<<20)>parts["snapshots"][0]+8*upto: raise ValueError("short RAM snapshot")
                def read(offset,size):
                    return plan[start+offset:start+offset+size]
                if (struct.unpack("<II",read(0xf0fc8c,8))!=(1095,TRACK)
                        or struct.unpack("<II",read(GRID-16,8))!=(316,15)):
                    raise ValueError("different SS1 data layout")
                tables=read(TRACK,1095*32),read(GRID,316*15*16)
                if not anchors: line,grid=tables
                elif (line,grid)!=tables: raise ValueError("course data changed")
                sample=b"".join(read(i,16) for i in OFFSETS)
                if (sample[:16]!=sample[96:112] or read(PLAYER,64)!=read(0x1d0b2c0,64)
                        or sample[32:48]!=read(0x1ccf8d0,16) or sample[64:80]!=read(0x1ccf840,16)):
                    raise ValueError("unconfirmed car/camera identity")
                anchors[f]=sample
            prev=upto
    if set(anchors)!={14280,14590}: raise ValueError("expected two car samples")
    points=list(struct.iter_unpack("<8f",line))
    lengths=[math.dist(a[:3],b[:3]) for a,b in zip(points,points[1:])]
    errors=[]
    for i,row in enumerate(points):
        if (not all(map(math.isfinite,row)) or row[3] or row[5] or row[7]
                or abs(math.hypot(row[4],row[6])-1)>1e-6):
            raise ValueError("invalid course station")
        if i and i+1<len(points):
            a,b=points[i-1],points[i+1]
            dx,dz=b[0]-a[0],b[2]-a[2]
            norm=math.hypot(dx,dz)
            errors.append(math.dist((-dz/norm,dx/norm),(row[4],row[6])))
    if max(errors)>1e-6 or max(abs(v-5) for v in lengths)>.0001:
        raise ValueError("invalid tangents or spacing")
    # Check the measured bends against the middle three columns of a second
    # grid. They are geometry samples, not verified lane boundaries.
    cross={}
    for col in (6,7,8):
        strip=list(struct.iter_unpack("<4f",grid[col*316*16:(col+1)*316*16]))
        dist=[project(strip,v)[0] for v in points[45:97]]
        cross[col]=[min(dist),median(dist),max(dist)]
    if cross[7][2]>.25 or min(cross[6][0],cross[8][0])<1.8: raise ValueError("grid disagreement")
    summary=dict(sha256=hashlib.sha256(line).hexdigest(),grid=hashlib.sha256(grid).hexdigest(),
                 count=len(points),span=sum(lengths),interval=[min(lengths),max(lengths)],
                 normal_error=max(errors),grid_check=cross,anchors={})
    for f,raw in anchors.items():
        s=SAMPLE.unpack(raw)
        distance,guest,offset,height=s[12:16]
        _,at,lat=project(points[:131],s)
        if abs(guest*5475-distance)>.001 or abs(at-distance)>1.5 or abs(lat-offset)>.10:
            raise ValueError("uncorroborated stage position")
        summary["anchors"][f]=dict(guest_m=distance,guest_offset=offset,projected_m=at,projected_offset=lat,
                                   speed=math.hypot(s[8],s[10]),height=height)
    (floor/"ss1-road.json").write_text(json.dumps(summary,indent=2)+"\n")
    return points,anchors,summary


def read(path):
    m,rows,polls,metrics=records(path)
    raw=(path/"wrc-stage.bin").read_bytes()
    limit=m["route"]["limit"]
    header=(0x31535257,1,13901,limit-13900,SAMPLE.size,PLAYER,TRACK,STATION)
    if (m["game"]!="wrc" or m["variant"] not in ("stage","stage-trace","gs-stream","pass","wire")
            or m["inputs"]["initial_state_sha256"]!=CHECKPOINT or m["observed"]["state"]!="loaded frame 13900"
            or m["route"]["start"]!=14300 or limit not in (14600,14900)
            or list(rows)!=list(range(13901,limit+1)) or len(polls)!=limit-14300
            or hashlib.sha256(raw).hexdigest()!=m["wrc_stage_sha256"]
            or struct.unpack_from("<8I",raw)!=header or len(raw)!=32+len(rows)*SAMPLE.size):
        raise ValueError("incomplete WRC stage probe")
    samples={}
    for f,s in enumerate(SAMPLE.iter_unpack(raw[32:]),13901):
        if not all(map(math.isfinite,s)) or struct.pack("<4f",*rows[f][6:10])!=struct.pack("<4f",s[0],s[2],-s[4],-s[6]):
            raise ValueError(f"{f}: invalid pose record")
        if f>=14300 and (abs(s[12]-5475*s[13])>.002 or abs(math.hypot(*s[4:7])-1)>.001
                or math.dist(s[:3],s[24:27])>.1 or abs(math.hypot(s[28],s[30])-1)>.001):
            raise ValueError(f"{f}: inconsistent transform and guest station")
        samples[f]=s
    wire={int(f):bytes.fromhex(v) for f,_,v in map(str.split,(path/"rig-polls.txt").read_text().splitlines())}
    if list(wire)!=list(range(13900,limit)) or len((path/"rig-polls.txt").read_text().splitlines())!=len(wire):
        raise ValueError("incomplete WRC controller sequence")
    expected=path/("rig-recorded.txt" if "recording_sha256" in m else "rig-input.txt")
    for line in tape(limit,expected).splitlines()[13899:-1]:
        f,mask,x,y,gas,brake=map(int,line.split())
        if wire[f]!=pressure(mask,x,y,gas,brake):
            raise ValueError(f"{f}: SS1 pressure-mode response differs from the tape")
    shots={f.name:file_hash(f) for f in path.glob("test-*.png")}
    if m["command"][m["command"].index("clean")+1]=="0":
        if set(shots)!={f"test-{n}.png" for n in [*range(13950,limit,50),limit-1]}:
            raise ValueError("missing stage image")
    elif shots: raise ValueError("timed run contains screenshots")
    return m,rows,wire,samples,shots,metrics


def pressure(mask,x,y,gas,brake):
    held=mask|(0x4000 if gas else 0)|(0x8000 if brake else 0)
    # SIO2 0x79: R,L,U,D,Triangle,Circle,Cross,Square,L1,R1,L2,R2.
    return struct.pack("<3BH16B",255,0x79,0x5a,held^65535,128,128,x,y,0,0,0,0,
                       255 if mask&0x1000 else 0,0,gas,brake,0,0,255 if mask&0x100 else 0,0)


def inspect(path,floor,reference=None):
    points,anchors,info=road(floor)
    m,rows,wire,samples,shots,metrics=read(path)
    limit=m["route"]["limit"]
    fixed=path/("rig-recorded.txt" if "recording_sha256" in m else "rig-input.txt")
    if tape(limit,fixed)!=fixed.read_bytes(): raise ValueError("malformed stage recording")
    if SAMPLE.pack(*samples[14280])!=anchors[14280]: raise ValueError("SS1 lead-in diverged")
    original=fixed.read_bytes()==tape(limit)
    if original:
        if (limit!=14600 or SAMPLE.pack(*samples[14590])!=anchors[14590] or
                not shots and not reference):
            raise ValueError("straight control differs from floor")
        if shots: compare_pngs(floor,path,FLOOR_SHOTS,EXTENT,subset=True)
        clocks=[(int(f[0]),int(f[4])) for f in map(str.split,(floor/"rig-fields.txt").read_text().splitlines())]
        if (clocks!=[(f,r[4]) for f,r in rows.items()] or
                wire!={int(f):bytes.fromhex(v) for f,_,v in map(str.split,(floor/"rig-polls.txt").read_text().splitlines())}):
            raise ValueError("straight control clocks or input changed")
    view=None
    if reference:
        rm,rr,rw,rs,images,_=read(reference)
        if (rm["inputs"]["staged_archives_sha256"]!=m["inputs"]["staged_archives_sha256"]
                or rm["observed"]!=m["observed"] or rr.keys()!=rows.keys()
                or "recording_sha256" in m):
            raise ValueError("unmatched stage controls")
        if rw==wire:
            if (rs!=samples or any(rr[f][4]!=r[4] for f,r in rows.items())
                    or m["route"]["rig-input.txt"]!=rm.get("recording_sha256",rm["route"]["rig-input.txt"])):
                raise ValueError("fixed SS1 replay diverged")
            if shots: compare_pngs(reference,path,shots,EXTENT)
        else:
            button=int.from_bytes(wire[14301][3:5],"little")^int.from_bytes(rw[14301][3:5],"little")
            prior=reference/("rig-recorded.txt" if "recording_sha256" in rm else "rig-input.txt")
            if (not button or fixed.read_bytes()!=tape(limit,prior,button) or not shots
                    or any(samples[f]!=rs[f] for f in range(13901,14301))):
                raise ValueError("not a matched change of view")
            shift=[math.dist(s[16:19],rs[f][16:19]) for f,s in samples.items() if f>=14350]
            changes=sum(images[n]!=digest for n,digest in shots.items() if int(n[5:-4])>=14350)
            view=dict(mask=button,changed_images=changes,eye_median=median(shift),eye_max=max(shift),
                      position_max=max(math.dist(s[:3],rs[f][:3]) for f,s in samples.items()),
                      pose_deltas=sum(s[:16]!=rs[f][:16] for f,s in samples.items()))
            view["distinct"]=view["eye_median"]>.5 and changes>=5 and not view["pose_deltas"]
    scene=[samples[i] for i in range(14300,limit+1)]
    projected=[project(points[:131],s) for s in scene]
    span=scene[-1][12]-scene[0][12]
    reverse=sum(max(0,a[12]-b[12]) for a,b in zip(scene,scene[1:]))
    heading=[math.degrees(math.atan2(s[4],-s[6])) for s in scene]
    offset=max(abs(s[14]) for s in scene)
    peak=max(abs(s[14]-p[2]) for s,p in zip(scene,projected))
    travel=max(abs(s[12]-p[1]) for s,p in zip(scene,projected))
    axes=[v[7] for f,v in wire.items() if f>=14300]
    turn=max(heading)-min(heading)
    estimated=[]
    measured=[]
    for i in range(len(scene)-25):
        a,b=scene[i],scene[i+25]
        estimated.append(math.hypot(b[0]-a[0],b[2]-a[2])*2)
        measured.append(sum(math.hypot(v[8],v[10]) for v in scene[i:i+25])/25)
    speed_errors=[abs(v-w) for v,w in zip(estimated,measured)]
    result=dict(run=path.name,apk=m["apk"],course=info["sha256"],reference=reference.name if reference else None,
                original=original,view=view,fields=len(rows),images=len(shots),window=[14300,limit],
                progress_m=span,reverse_m=reverse,peak_offset_m=offset,turn_deg=turn,
                line_error_m=peak,station_error_m=travel,steered=sum(x!=128 for x in axes),
                speed_error_mps=[median(speed_errors),max(speed_errors)],
                eye_distance_m=median(math.dist(v[:3],v[16:19]) for v in scene),
                stick=[min(axes),max(axes)],min_move_m=metrics["min_25_field_displacement"],
                controls=file_hash(fixed),samples={f:[round(x,4) for x in (*s[12:16],math.hypot(s[8],s[10]),wire[f][7])]
                                                 for f,s in samples.items() if 14300<=f<limit and f%25==0})
    # A strict center corridor, not an assertion about each tyre or road edge.
    result["moving_turn"]=(limit==14900 and span>=120 and reverse<.1 and offset<=1.75 and turn>=30
                           and peak<.2 and travel<.5 and result["min_move_m"]>=.5 and min(axes)<128<max(axes))
    print({k:v for k,v in result.items() if k!="samples"},flush=True)
    (path/"ss1-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("floor",type=Path)
    parser.add_argument("run",type=Path,nargs="?")
    parser.add_argument("--against",type=Path)
    args=parser.parse_args()
    if args.run: inspect(args.run,args.floor,args.against)
    else: print(road(args.floor)[2])
