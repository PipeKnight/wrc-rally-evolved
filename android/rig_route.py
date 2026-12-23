"""Use the private desktop DTM recording and a disposable copy of its initial QA card."""
import hashlib
import math
import struct
import sys
from collections import Counter


def dtm_inputs(recording, limit, offset):
    rows = [[0, 128, 128, 0, 0] for _ in range(limit+1)]
    # These are guest latch fields from the four desktop setup segments.
    for first in (2850,3320,3670,4120,4490,4690,5080,5330,5590,5890,6180,6460,6780):
        for f in range(first,first+12):
            rows[f] = [8,128,128,0,0] if first==2850 else (
                [0,128,255,0,0] if first==4490 else [16384,128,128,255,0])
    lines=recording.read_text().splitlines()
    if "pal 1" not in lines or "start state next.state frame 7169" not in lines:
        raise ValueError("use the PAL laps01 desktop recording")
    previous=7169
    for line in lines:
        if not line.startswith("p1 "): continue
        _,number,mask,rx,ry,lx,ly,l2,r2,connected=line.split()
        f=int(number)
        if f>=8320: f+=offset
        if f>limit: break
        if f<=previous or (rx,ry,l2,r2,connected)!=("128","128","255","255","1"):
            raise ValueError("unsupported desktop pad change")
        for i in range(previous+1,f): rows[i]=rows[previous]
        m=int(mask,16)
        rows[f]=[m,int(lx),int(ly),255 if m&16384 else 0,255 if m&32768 else 0]
        previous=f
    if previous<=8320+offset: raise ValueError("no steering data")
    for i in range(previous+1,limit+1): rows[i]=rows[previous]
    return "".join(f"{i} {' '.join(map(str,row))}\n" for i,row in enumerate(rows) if i).encode()


def osc_edges(root):
    """Read the two World Tour track edges from the local SLUS-21182 QA disc."""
    repo=root.parents[1]
    sys.path.insert(0,str(repo/"scripts"))
    try:
        from BuildTrackMapIcons import read_route,member,REFERENCE_PACKAGES
    finally:
        sys.path.pop(0)
    iso,=(repo.parent/"Disc-Images"/repo.name).glob("*.iso")
    hug,sector,n=REFERENCE_PACKAGES["oschersleben-track"]
    with iso.open("rb") as f:
        f.seek(16*2048)
        pvd=f.read(2048)
        if pvd[:6]!=b"\x01CD001": raise ValueError("expected an ISO9660 QA disc")
        lba,length=struct.unpack_from("<I4xI",pvd,158)
        if not 0<length<=1024*1024: raise ValueError("unsupported root directory")
        f.seek(lba*2048)
        d=f.read(length)
        files={}
        i=0
        while i<len(d):
            if not d[i]:
                i+=2048-i%2048
                continue
            if d[i]<34 or i+d[i]>len(d): raise ValueError("bad directory record")
            files[d[i+33:i+33+d[i+32]].split(b";")[0]]=struct.unpack_from("<I4xI",d,i+2)
            i+=d[i]
        start,size=files[f"RDH_{hug}.HUG".encode()]
        if b"SLUS_211.82" not in files or sector*2048+n>size: raise ValueError("wrong QA disc")
        f.seek((start+sector)*2048)
        package=f.read(n)
    main,_,_=read_route(member(member(package,"osc1.big"),"osc1.ail"))
    if not main.loop or main.lane_ids[:2]!=[0,1] or len(main.events)!=231:
        raise ValueError("unexpected World Tour route")
    # Lanes 0 and 1 are the track edges; later lanes are alternative AI lines.
    return main.lanes[:2]


def osc_line(root):
    return center_line(zip(*osc_edges(root),strict=True),28)


def center_line(edges,maximum):
    """Derive speed targets from the circumradius of each three-point bend."""
    points=[((x+xx)/2,(z+zz)/2) for (x,z),(xx,zz) in edges]
    speeds=[]
    for i,b in enumerate(points):
        a,c=points[i-1],points[(i+1)%len(points)]
        twice_area=abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))
        radius=math.dist(a,b)*math.dist(b,c)*math.dist(a,c)/max(1e-6,2*twice_area)
        speeds.append(max(13,min(maximum,math.sqrt(6*radius))))
    return "".join(f"{x:.8f} {z:.8f} {v:.4f}\n" for (x,z),v in zip(points,speeds)).encode()


def prepare(adb,root,out,base,route,offset,drive,recording,*,prefix=False,osc=False):
    qa=root.parent/"qa/scale-race"
    seed=qa/"blank-profile.ps2"
    inputs=out/"rig-input.txt"
    if recording:
        data=recording.read_bytes()
    elif osc:
        # A step at vblank f is visible to the guest at f+1.
        data="".join(f"{i} 0 128 128 {255 if 5200<i<=6150 else 0} 0\n"
                     for i in range(1,route["limit"]+1)).encode()
    else:
        data=dtm_inputs(qa/"laps01/run.inputs",route["limit"],offset)
    if prefix: data=b"".join(data.splitlines(keepends=True)[:route["limit"]])
    lines=data.splitlines()
    if len(lines)!=route["limit"]: raise ValueError("wrong number of input rows")
    for i,line in enumerate(lines,1):
        f,mask,lx,ly,gas,brake=map(int,line.split())
        if f!=i or not 0<=mask<=65535 or not all(0<=a<=255 for a in (lx,ly,gas,brake)):
            raise ValueError(f"invalid controller recording at field {i}")
    inputs.write_bytes(data)
    files=[(inputs,inputs.name)]
    if not osc: files.insert(0,(seed,"rig-seed.ps2"))
    if drive:
        road=qa/"race-line.txt"
        if osc:
            road=out/"rig-road.txt"
            road.write_bytes(osc_line(root))
        files.append((road,"rig-road.txt"))
    for file,name in files:
        digest=hashlib.sha256(file.read_bytes()).hexdigest()
        adb("push",file,base+name)
        if adb("shell","sha256sum",base+name).split()[0]!=digest:
            raise ValueError("rig input transfer mismatch")
        route[name]=digest


def messages(file,first):
    """Only accept the single-producer, paced TOCA sample format, in wire order."""
    header=struct.Struct("<6I")
    field=first
    phase="vblank"
    if file.stat().st_size>96*1024*1024: raise ValueError("sample exceeds the rig buffer")
    with file.open("rb") as stream:
        while raw:=stream.read(header.size):
            if len(raw)!=header.size: raise ValueError("short queue header")
            marker,kind,n,a,b,length=header.unpack(raw)
            if marker!=field or field>=first+8:
                raise ValueError(f"unexpected render marker {marker}, expected {field}")
            if phase=="vblank" and (kind,n,a,b,length)==(5,0,field,0,0):
                phase="first GIF"
            elif phase!="vblank" and kind==1:
                if a not in (1,2,3) or length!=n or n!=16*b or not b or length>96*1024*1024:
                    raise ValueError(f"field {field}: unsupported GIF ticket, end packet or size")
                phase="GIF or present"
            elif phase=="GIF or present" and (kind,n,a,b,length)==(6,48,field+1,0,0):
                # The driver posts the next picture before the next kVblank.
                field+=1
                phase="vblank"
            else:
                raise ValueError(f"field {field}: expected {phase}, got queue header {kind,n,a,b,length}")
            data=stream.read(length)
            if len(data)!=length: raise ValueError("short GIF packet")
            yield marker,kind,n,a,b,data
    if phase!="vblank" or field!=first+8:
        raise ValueError("incomplete command sample")


def packets(file,first):
    paths=Counter()
    size=0
    for _,kind,n,a,_,_ in messages(file,first):
        if kind==1:
            paths[a]+=1
            size+=n
    return {"first":first,"paths":dict(paths),"bytes":size,
            "sha256":hashlib.sha256(file.read_bytes()).hexdigest()}
