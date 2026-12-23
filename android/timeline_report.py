"""Verify single-producer TOCA traces. All host times in the files are ns."""
import argparse
from bisect import bisect_left
from collections import Counter, namedtuple
import hashlib
import json
from pathlib import Path
import re
import struct
from statistics import mean

from rig_report import match_images, quantile, records
from timing_report import report


POST=struct.Struct("<6Q6I")
TAKE=struct.Struct("<4Q4I")
LIMIT=struct.Struct("<2Q3I4x")
BATCH=struct.Struct("<8I")
PASS=struct.Struct("<11Q8I")
Submit=namedtuple("Submit","acquire acquired prepare written submit submitted complete t0 t1 t2 t3 "
                           "field packet offset commands arena params cache core")
KINDS=("upload","copy_read","copy_write","clut","display","raster","resolve","snapshot","decode")


def load(path,meta,name,layout):
    data=(path/f"timeline-{name}.bin").read_bytes()
    if hashlib.sha256(data).hexdigest()!=meta["timeline"][name]:
        raise ValueError(f"{name}: digest mismatch")
    if not data or len(data)%layout.size: raise ValueError(f"{name}: truncated record")
    return layout.iter_unpack(data)


def release(target,ends,starts,wraps,pops):
    """First tail store which covers the required byte, not the next wake-up."""
    i=bisect_left(ends,target)
    if i>=len(ends) or target<=starts[0]:
        raise ValueError("tail outside captured region")
    if target<=starts[i]:
        if not wraps[i]: raise ValueError("unobserved wrap")
        return i,wraps[i],"wrap"
    return i,pops[i],"pop"


def check_submit(s,picture,row,limit,slot,tick):
    if s.field+1!=picture or limit[2]!=picture or s.offset!=slot:
        raise ValueError(f"picture {picture}: broken submit, picture or command sequence")
    if not (0<limit[0]<=limit[1]<=row[1] and row[2]<=s.acquire<=s.acquired<=s.prepare<=s.written
            <=s.submit<=s.submitted<=row[10]<=row[3] and s.submitted<=s.complete):
        raise ValueError(f"picture {picture}: bad host time or missing completion")
    if not (tick>0 and 0<s.t0<s.t1<=s.t2<s.t3):
        raise ValueError(f"picture {picture}: missing or unordered GPU queries {s[7:11]}")


def check_commands(s,first,batches,*,present=True):
    if not s.commands or s.offset+s.commands>len(batches) or s.packet<first:
        raise ValueError(f"field {s.field}: missing packet or command range")
    last=first
    for i in range(s.offset,s.offset+s.commands):
        packet,kind,x,y,prims,tiles,loads,program=batches[i]
        if not (last<=packet<=s.packet and 0<=kind<len(KINDS) and x*y>0):
            raise ValueError(f"field {s.field}: invalid command, dimensions or emitting packet {packet}")
        if ((kind==4)!=(present and i==s.offset+s.commands-1) or (kind==4 and packet!=s.packet)
            or (kind==5)!=(prims>0) or (kind==5)!=(tiles>0) or (kind in (0,3))!=(loads>0)
            or program>3 or (kind!=5 and program)):
            raise ValueError(f"field {s.field}: inconsistent command metadata at {i+1}")
        last=packet
    if not present and sum(b[6] for b in batches[s.offset:s.offset+s.commands] if b[1]==3)!=2046:
        raise ValueError(f"field {s.field}: early submit without a full CLUT slot ring")


def group_passes(fields,passes,stats,clock):
    groups={f:[] for f in fields}
    previous=0
    prior_tick=0
    for s in passes:
        if s.field not in groups or s.field<previous or s.t0<prior_tick or not 0<s.t0<s.t1:
            raise ValueError("out-of-order device timestamps or field markers")
        if not s.acquire and (s.acquired or s.t2 or s.t3 or
                not 0<s.prepare<=s.written<=s.submit<=s.submitted<=s.complete):
            raise ValueError("invalid intermediate compute submit")
        groups[s.field].append(s)
        previous=s.field
        prior_tick=s.t3 if s.acquire else s.t1
    for f,group in groups.items():
        if not group or not group[-1].acquire or any(s.acquire for s in group[:-1]):
            raise ValueError(f"field {f}: expected a single final blit")
        if any(a.submitted>b.prepare or a.packet>b.packet for a,b in zip(group,group[1:])):
            raise ValueError(f"field {f}: reversed host submissions")
    if (len(passes)!=int(stats.get("passes",len(fields))) or
            len(passes)-len(fields)!=int(stats.get("palette",0)) or
            sum(len(groups[f]) for f in range(clock["first"],clock["last"]))!=clock["compute_passes"]):
        raise ValueError("pass count differs from runtime counters")
    return groups


def controls(path,meta):
    opts=meta["command"]
    def option(key):
        return int(opts[opts.index(key)+1])
    start=option("timeline")
    variant="ordered-trace" if "ordered" in opts else "timeline"
    osc=meta["game"]=="toca3" and "osc" in opts and option("osc")==1 and variant=="ordered-trace"
    motegi=(meta["game"]=="rre" and variant=="timeline" and not option("dtm") and option("fastUntil")==5500
            and option("limit")==7000 and not option("rigState") and meta["observed"]["state"] is None
            and option("flight")==2 and option("handoff")==16 and "groupGif" not in opts)
    if (meta["variant"]!=variant or (meta["game"]!="toca2" and not osc and not motegi) or any(path.glob("*.png"))
        or start!=(5700 if osc else 8700 if option("dtm") else 6500) or not meta["observed"]["native32"]
        or not meta["observed"]["render_worker"] or meta["observed"]["vu_worker"]
        or meta["observed"]["submit_worker"] or option("waits") or not option("clean")):
        raise ValueError("wrong timeline configuration")
    text=(path/"runtime-waits.txt").read_text(errors="replace")
    if variant=="ordered-trace":
        from gs_series import ordered_receipt
        if meta["ordered"]!=ordered_receipt(text,option("ordered")):
            raise ValueError("unverified ordered timeline")
    logs=text.splitlines()
    line,=[l for l in logs if l.startswith("[timeline]")]
    stats=dict(item.split("=") for item in line.split()[1:])
    if (int(stats["first"]),int(stats["flight"]),int(stats["batchKiB"]),int(stats["invalid"]))!=(
            start,option("flight"),option("handoff"),0):
        raise ValueError("unexpected pipeline or submission count")
    if ("groupGif" in opts)!=(stats.get("group")=="1"):
        raise ValueError("unexpected publication mode")
    return start,stats


def analyze(path):
    meta,rows,_,times=records(path)
    start,stats=controls(path,meta)
    end=start+100
    fields=range(start-4,end+2)
    tick=float(stats["tick"])
    acq=match_images(rows,list(map(int,(path/"rig-images.txt").read_text().splitlines())))
    clock=report((path/"timing.log").read_text().splitlines(),start,end)
    if (abs((clock["gpu_tick_ns"] or 0)-tick)>.0001 or
        abs((rows[end][1]-rows[start][1])/1e8-clock["wall_ms"])>.01):
        raise ValueError("timestamp scale, pass count or timing boundaries differ")
    passes=[Submit(*x) for x in load(path,meta,"pass",PASS)]
    limits=list(load(path,meta,"limit",LIMIT))
    batches=list(load(path,meta,"batch",BATCH))
    if len(limits)!=len(fields) or len(batches)!=int(stats["commands"]):
        raise ValueError("unexpected trace length")
    groups=group_passes(fields,passes,stats,clock)
    if stats.get("group")=="1" and (int(stats["held"])!=int(stats["posts"])-2*len(fields)
                                    or not 0<int(stats["publications"])<int(stats["held"])):
        raise ValueError("no verified grouped handoff")
    seq=0
    sample={f:Counter() for f in fields}
    for f,lim in zip(fields,limits):
        group=groups[f]
        s=group[-1]
        r=rows[f+1]
        if f+1 not in acq: raise ValueError(f"missing buffer {f+1}")
        v=sample[f]
        first_packet=groups[f-1][-1].packet+1 if f>fields.start else 1
        cursor=seq
        low=first_packet
        for part in group:
            if part.offset!=cursor: raise ValueError(f"field {f}: discontinuous command range")
            check_commands(part,low,batches,present=part is s)
            cursor+=part.commands
            low=part.packet
        check_submit(s,f+1,r,lim,s.offset,tick)
        v.update(field=f,picture=f+1,first_packet=first_packet,passes=len(group),
                 last_packet=s.packet,first_command=seq+1,commands=cursor-seq,arena_bytes=sum(p.arena for p in group),
                 cache_bytes=sum(p.cache for p in group),param_bytes=sum(p.params for p in group),
                 main_core=lim[4],render_core=s.core,pending=lim[3],
                 wall_ms=(r[1]-rows[f][1])/1e6,limit_ms=(lim[1]-lim[0])/1e6,
                 acquire_ms=(s.acquired-s.acquire)/1e6,writes_ms=sum(p.written-p.prepare for p in group)/1e6,
                 encode_ms=sum(p.submit-p.written for p in group)/1e6,submit_ms=sum(p.submitted-p.submit for p in group)/1e6,
                 surface_ms=(r[3]-r[10])/1e6,notify_ms=(s.complete-s.submitted)/1e6,
                 to_buffer_ms=(acq[f+1]-s.submitted)/1e6,compute_ms=sum(p.t1-p.t0 for p in group)*tick/1e6,
                 early_compute_ms=sum(p.t1-p.t0 for p in group[:-1])*tick/1e6,
                 between_ms=sum(b.t0-a.t1 for a,b in zip(group,group[1:]))*tick/1e6,
                 gap_ms=(s.t2-s.t1)*tick/1e6,blit_ms=(s.t3-s.t2)*tick/1e6)
        if lim[3]>int(stats["flight"])+1: raise ValueError(f"picture {f+1}: unexpected queue depth")
        for packet,kind,x,y,prims,tiles,loads,program in batches[seq:cursor]:
            v[KINDS[kind]]+=1
            if kind==5:
                v["raster_prims"]+=prims
                v["tiles"]+=tiles
                v["large"]+=int(tiles>8)
                # With both strip/split switches off this bit selects MOBILE32.
                v["mobile32"]+=int(bool(program&2))
            if kind==0: v["upload_records"]+=loads
            if kind==3: v["palettes"]+=loads
        if v["display"]!=1: raise ValueError(f"field {f}: missing or repeated display")
        seq=cursor
    if seq!=len(batches): raise ValueError("unused or missing commands")

    starts,ends,wraps,pops=[],[],[],[]
    tags=[]
    delays=[]
    occupied=[]
    waits=[]
    before=previous_tail=0
    f=fields.start
    fingerprint=hashlib.sha256()
    packet_key=struct.Struct("<7I")
    for n,(post,take) in enumerate(zip(load(path,meta,"post",POST),load(path,meta,"take",TAKE),strict=True),1):
        at,tail,attempt,blocked,resumed,ready,field,kind,size,arg,pad,cap=post
        read,begin,pop,wrap,prims,textured,images,image_bytes=take
        need=16+size
        head=at-pad
        if (at!=read or f!=field or f not in sample or cap!=8<<20 or (n>1 and head!=ends[-1])
            or size%16 or pad!=(cap-head%cap if head%cap+need>cap else 0)
            or not (previous_tail<=tail<=head<=tail+cap) or (n>1 and bool(wrap)!=bool(pad))):
            raise ValueError(f"packet {n}: invalid ring offset, capacity or marker")
        if not (before<=attempt<=ready<=begin<=pop and (not pops or pops[-1]<=begin)
                and (not wrap or wrap<=begin) and (not blocked and not resumed or attempt<=blocked<=resumed<=ready)):
            raise ValueError(f"packet {n}: invalid host clock")
        before,previous_tail=ready,tail
        starts.append(at)
        ends.append(at+need)
        wraps.append(wrap)
        pops.append(pop)
        tag=arg if kind==1 else kind
        tags.append((f,tag))
        v=sample[f]
        if n==v["first_packet"]:
            if (kind,size,arg)!=(5,0,f): raise ValueError(f"packet {n}: missing vblank")
        elif n==v["last_packet"]:
            if (kind,size,arg)!=(6,48,f+1) or not begin<=rows[f+1][2]<=rows[f+1][3]<=pop:
                raise ValueError(f"packet {n}: missing present")
        elif kind!=1 or arg not in (1,2,3) or size==0 or n>v["last_packet"]:
            raise ValueError(f"packet {n}: unexpected queue command {kind}/{arg}")
        v["packets"]+=1
        v["padding"]+=pad
        v["logical"]+=need
        v["prims"]+=prims
        v["textured"]+=textured
        v["images"]+=images
        v["image_bytes"]+=image_bytes
        if kind==1:
            v["gif_bytes"]+=size
            v[f"path{arg}"]+=size
            v["gif_handler_ms"]+=(pop-begin)/1e6
        if start<=f<end:
            fingerprint.update(packet_key.pack(kind,size,arg,prims,textured,images,image_bytes))
            occupied.append(head-tail)
            delays.append((begin-ready)/1e6)
            if blocked:
                target=at+need-cap
                idx,freed,how=release(target,ends,starts,wraps,pops)
                if tail>=target or freed>resumed: raise ValueError(f"packet {n}: impossible release")
                wait=(resumed-blocked)/1e6
                v["ring_ms"]+=wait
                v["blocks"]+=1
                waits.append(dict(field=f,packet=n,kind=tag,ms=wait,required=target,tail=tail,release=idx+1,
                                  by=how,released_field=tags[idx][0],released_kind=tags[idx][1],
                                  wait_begin=blocked,wait_end=resumed,release_time=freed))
        if kind==6: f+=1
    if f!=fields.stop or len(ends)!=int(stats["posts"]) or len(ends)!=int(stats["takes"]):
        raise ValueError("unpaired packets or incomplete ending")
    for f,v in sample.items():
        if v["prims"]!=v["raster_prims"] or v["images"]!=v["upload_records"]:
            raise ValueError(f"field {f}: unmatched source primitives or transfers: "
                             f"{v['prims']}/{v['raster_prims']} {v['images']}/{v['upload_records']}")
    # A full ring can block while the consumer is inside an older surface
    # call even when the tail threshold itself falls in a later GIF packet.
    for w in waits:
        overlap=0
        for g in range(max(fields.start,w["field"]-4),w["field"]+1):
            r=rows[g+1]
            duration=min(r[3],w["wait_end"])-max(r[10],w["wait_begin"])
            if duration>0:
                overlap+=duration
                w["surface_picture"]=g+1
        sample[w["field"]]["ring_surface_ms"]+=overlap/1e6
        w["surface_overlap_ms"]=overlap/1e6
    measured=[sample[f] for f in range(start,end)]
    keys="wall_ms ring_ms limit_ms ring_surface_ms blocks gif_handler_ms acquire_ms writes_ms encode_ms submit_ms surface_ms notify_ms to_buffer_ms compute_ms early_compute_ms between_ms gap_ms blit_ms".split()
    totals="packets logical padding gif_bytes path1 path2 path3 prims textured images image_bytes arena_bytes param_bytes cache_bytes commands passes tiles large palettes mobile32".split()+list(KINDS)
    return dict(first=start,last=end,apk=meta["apk"],settings=stats,timing=clock,
                packet_shape_sha256=fingerprint.hexdigest(),batch_sha256=meta["timeline"]["batch"],
                avg={k:round(mean(v[k] for v in measured),5) for k in keys},
                total={k:sum(v[k] for v in measured) for k in totals},
                cores={k:dict(Counter(v[k] for v in measured)) for k in ("main_core","render_core")},
                occupancy_p95=quantile(occupied,.95),occupancy_max=max(occupied),
                packet_age_p95_ms=round(quantile(delays,.95),4),
                route_buffer_p95_ms=times["poll_to_next_buffer_p95_ms"],
                worst=max(waits,key=lambda w:w["ms"],default=None),fields=measured,waits=waits)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    parser.add_argument("--save",action="store_true",help="Save the derived report next to each private trace")
    args=parser.parse_args()
    for path in args.run:
        data=analyze(path)
        if args.save: (path/"timeline.json").write_text(json.dumps(data,indent=2)+"\n")
        print(path.name)
        for key,value in data.items():
            if key not in ("fields","waits"): print(key,value)
