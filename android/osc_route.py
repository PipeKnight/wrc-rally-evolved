"""Verify the Oschersleben recording against the disc and the actual controller latches."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from pilot_manifest import file_hash
from rig_report import records
from rig_route import osc_edges, osc_line


def projection(points,edges,x,z):
    # Along-track distance and lateral distance to the closer edge. A pose is
    # the car's reference point; this does not prove that every tyre is inside.
    best=None
    length=0
    for i,(a,b) in enumerate(zip(points,points[1:]+points[:1])):
        dx,dz=b[0]-a[0],b[1]-a[1]
        span=math.hypot(dx,dz)
        t=max(0,min(1,((x-a[0])*dx+(z-a[1])*dz)/(span*span)))
        error=math.hypot(x-a[0]-t*dx,z-a[1]-t*dz)
        if best is None or error<best[0]:
            j=(i+1)%len(points)
            half=(math.dist(*edges[i])*(1-t)+math.dist(*edges[j])*t)/2
            best=error,length+t*span,half-error,i
        length+=span
    return *best,length


def inspect(path,recording=None):
    m,rows,polls,metrics=records(path)
    if (m["game"]!="toca3" or m["route"].get("rtc")!=1700000000
            or m["observed"]["state"]!="loaded frame 5100"):
        raise ValueError("use the fixed-clock TOCA 3 checkpoint")
    root=path.resolve().parent
    edges=list(zip(*osc_edges(root),strict=True))
    line=osc_line(root)
    points=[tuple(map(float,s.split()[:2])) for s in line.splitlines()]
    line_hash=hashlib.sha256(line).hexdigest()
    if "recording_sha256" in m and (m["route"]["rig-road.txt"]!=line_hash or file_hash(path/"rig-road.txt")!=line_hash):
        raise ValueError("road does not match local disc")
    if recording:
        original,base,_,_=records(recording)
        if (m["route"]["rig-input.txt"]!=original["recording_sha256"] or "recording_sha256" in m
                or original["inputs"]!=m["inputs"] or m["apk"]!=original["apk"]
                or list(rows)!=list(base) or any(row[4]!=base[f][4] or row[6:10]!=base[f][6:10]
                                                  for f,row in rows.items())):
            raise ValueError("fixed input diverged from authoring run")
        for glob in ("test-*.png","rig-polls.txt"):
            def evidence(p):
                if glob.endswith("png"): return {i.name:file_hash(i) for i in p.glob(glob)}
                return [(s.split()[0],s.split()[2]) for s in (p/glob).read_text().splitlines()]
            if evidence(path)!=evidence(recording) or not evidence(path):
                raise ValueError("recording differs: "+glob)
    start,end=m["route"]["start"],m["route"]["limit"]
    distances=[]
    margins=[]
    headings=[]
    summary=[]
    prev=None
    for f in range(min(rows),end+1):
        x,z,fx,fz=rows[f][6:10]
        lateral,at,margin,segment,length=projection(points,edges,x,z)
        speed=math.dist((x,z),rows[f-25][6:8])*60/25 if f-25 in rows else 0
        if f>=start:
            headings.append(math.atan2(fx,fz))
            margins.append(margin)
            if prev is not None: distances.append(math.remainder(at-prev,length))
            prev=at
        if f%50==0:
            summary.append([f,segment,*[round(v,3) for v in (x,z,fx,fz,speed,lateral,margin,at)]])
    sticks=[bytes.fromhex(v)[7] for _,v in polls]
    deviation=max(abs(math.degrees(math.remainder(h-headings[0],math.tau))) for h in headings)
    result=dict(road=line_hash,first=start,end=end,progress_m=sum(distances),reverse_m=-sum(min(v,0) for v in distances),
                min_margin_m=min(margins),min_margin_field=start+margins.index(min(margins)),
                outside_fields=sum(v<0 for v in margins),turn_deg=deviation,stick_range=[min(sticks),max(sticks)],
                min_move_m=metrics["min_25_field_displacement"],matched_recording=recording.name if recording else None)
    result["moving_on_track"]=(deviation>=30 and result["min_move_m"]>=.5 and min(margins)>=0
                                and sum(distances)>0 and min(sticks)!=max(sticks))
    print(result)
    for row in summary: print(*row)
    result["columns"]="field segment x z fx fz speed_mps lateral_m margin_m position_m".split()
    result["samples"]=summary
    (path/"road-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--recording",type=Path)
    args=parser.parse_args()
    inspect(args.run,args.recording)
