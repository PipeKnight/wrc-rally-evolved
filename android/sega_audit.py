"""Reconcile Sega GS writes, FIFO responses and host scheduling against the private PGS1 controls."""
import argparse
from collections import Counter,defaultdict
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import struct

from gs_audit import maps,messages,PICTURE,ROW,GS_BYTES
from gs_snapshot import CLUT,GS_SIZE,VRAM
from gs_series import receipt
from pilot_gs import SEGA_FIXED,window
from pilot_manifest import file_hash
from rig_report import quantile,records,save_audit


ORDER=(0,1,4,5,2,3,6,7,16,17,20,21,18,19,22,23)
WORDS=tuple(0x60600+i for i in ORDER)
FIELD=struct.Struct("<"+("8Q16s"*6)+"12Q4I")
MODE="2335f37726dddc2a47f0d438fb655350521d6dd60025f0a649b07c18b30091b4"


def clock_reads(stats,epoch):
    tags=[s for s in stats.splitlines() if s.startswith("[sega-clock]")]
    if tags!=[f"[sega-clock] epoch={epoch}"]: raise ValueError("unverified Sega clock")
    rows=[]
    for line in stats.splitlines():
        if not line.startswith("[sega-rtc]"): continue
        match=re.fullmatch(r"\[sega-rtc\] field=(\d+) cycles=(\d+) returned=(\d+)",line)
        if not match: raise ValueError("malformed RTC read")
        f,c,v=map(int,match.groups())
        if f>11200 or v!=epoch+c//294912000 or rows and (rows[-1][0]>f or rows[-1][1]>c):
            raise ValueError("wrong Sega clock response")
        rows.append([f,c,v])
    return rows


def oracle(path):
    meta=json.loads((path/"run.json").read_text())
    stats=receipt((path/"runtime-waits.txt").read_text(),"record")
    first=stats["first"]
    if (meta["game"]!="sega" or meta["route_id"] not in (MODE,SEGA_FIXED) or first not in (10800,11020)
            or window(meta)!=(first,stats["end"])
            or stats["pictures"]!={10800:104,11020:12}[first] or stats["fifo"]!=3*stats["pictures"]
            or any(file_hash(path/name)!=sha for name,sha in meta["stream"].items())):
        raise ValueError("unexpected Sega stream")
    shots={}
    packets={}
    phases=Counter()
    with ExitStack() as stack:
        images=maps(stack,path/"gs-pictures.bin")
        initial=maps(stack,path/"gs-begin.bin")
        for n,(f,k,x,y,p) in enumerate(messages(maps(stack,path/"gs-packets.bin")),1):
            if k==5:
                row=shots[f]=dict(setup=None,consumer=[],ticks=[],data=b"",clear=[])
                pre=[]
            if k==1:
                packets[n]=(f,x)
                if not row["ticks"]: pre.append((x,y,n,p))
                if x==2 and y==36 and struct.unpack_from("<QQ",p)==(0x1000000000008023,14):
                    regs=list(struct.iter_unpack("<QQ",p[16:]))
                    if ((0x10000c0,0x4e) in regs and (0x30000,0x47) in regs and
                            (6,0) in regs and (0,5) in regs and (0x1e000400,5) in regs):
                        row["clear"].append(n)
            if k==36:
                t,o=struct.unpack("<QQ",p)
                if x!=1 or o!=len(row["data"]): raise ValueError(f"{n}: changed FIFO offset")
                row["consumer"].append(n)
                row["ticks"].append(t)
            if k==37: row["data"]+=p
            if k!=6: continue
            if [(a,b) for a,b,_,_ in pre]!=[(3,19),(2,6)]:
                raise ValueError(f"{f}: new producer before the transfer")
            _,_,blit,src=pre[0]
            _,_,setup,copy=pre[1]
            regs=list(struct.iter_unpack("<QQ",src))
            phase=regs[14][0]
            if (phase not in (0,0x100000) or regs!=[
                    (0x1000000000008012,14),(0x1080000,0x4c),(0x31001,0x47),(0xef000001ff0000,0x40),
                    (0xaa8120800,6),(5,8),(0x61,0x14),(0x710000007000,0x18),(0,0x3f),(0,1),(6,0),
                    (0x71007000,5),(0x100000080009000,5),(0x116,0),(phase,3),(0x71007000,5),
                    (0x1e002000+phase,3),(0x100000080009000,5),(0,0x3f)]
                    or list(struct.iter_unpack("<QQ",copy))!=[(0x1000000000008005,14),(0x31081800,0x50),
                      (0,0x51),(0x400000004,0x52),(0,0x61),(1,0x53)]):
                raise ValueError(f"{f}: review pre-read blit and transfer")
            phases[phase]+=1
            row.update(blit=blit,setup=setup)
            ticks=row["ticks"]
            if (len(ticks)!=3 or [t-ticks[0] for t in ticks]!=[0,10,20] or len(row["data"])!=48
                    or not blit<setup<row["consumer"][0] or len(row["clear"])!=1):
                raise ValueError(f"{f}: incomplete GS sequence")
            i=f-stats["from"]
            # Start with the GPU copy, after the CPU array and scale/length.
            # The blit uses PRIM, never writes depth (ATST=NEVER, AFAIL=FB_ONLY),
            # and the CT24 frame pages starting at zero do not include page 192.
            state,pos=(images,(i-1)*ROW+PICTURE.size) if i else (initial,8)
            base=pos+GS_BYTES if i else GS_SIZE-CLUT-4-VRAM
            if not struct.unpack_from("<Q",state,pos+16)[0]&1:
                raise ValueError(f"{f}: PRMODE override")
            prev=[struct.unpack_from("<I",state,base+4*w)[0] for w in WORDS]
            if b"".join(v.to_bytes(4,"little")[:3] for v in prev)!=row["data"]:
                raise ValueError(f"{f}: source differs between boundary and transfer")
            row["words"]=prev
        if len(shots)!=stats["pictures"] or sum(phases.values())!=len(shots):
            raise ValueError("incomplete tile coverage")
    report=dict(first=first,phases=dict(phases),tiles=len(shots),distinct=len({r["data"] for r in shots.values()}),
                sha256=hashlib.sha256(b"".join(r["data"] for r in shots.values())).hexdigest(),
                fields={f:{**row,"data":row["data"].hex()} for f,row in shots.items()})
    save_audit(path/"fifo-oracle.json",report)
    print(path.name,{k:v for k,v in report.items() if k!="fields"},flush=True)
    return shots,packets


def writers(path,source,packets):
    raw=(path/"sega-writes.bin").read_bytes()
    magic,v,first,end,shapes,commands,n,submits=struct.unpack_from("<8I",raw)
    if ((magic,v)!=(0x31575a53,1) or first not in (10820,11020) or end!=first+8 or not 0<n<=65536
            or min(shapes,commands,submits)<=0 or len(raw)!=32+36*shapes+24*commands+32*n):
        raise ValueError("invalid physical writer journal")
    log=(path/"gs-replay.txt").read_text()
    tag=f"[sega-writes] first={first} shapes={shapes} commands={commands} stores={n} submits={submits} invalid=0"
    if [v for v in log.splitlines() if v.startswith("[sega-writes] ")]!=[tag]:
        raise ValueError("unmatched writer receipt")
    start=32+36*shapes
    cmds=list(struct.iter_unpack("<6I",raw[start:start+24*commands]))
    seen=cursor=0
    last=first-1
    for f,packet,submit,kind,offset,count in cmds:
        if (f not in (last,last+1) or not first-1<=f<end or submit not in (seen,seen+1) or not submit
                or kind>8 or bool(count)!=(kind==5) or (offset!=cursor if count else offset!=0)):
            raise ValueError("inconsistent dispatch order")
        cursor+=count
        last,seen=f,submit
    if (last,seen,cursor)!=(end-1,submits,shapes): raise ValueError("incomplete dispatch journal")
    events=defaultdict(list)
    for dispatch,shape,addr,mask,old,new,z,xy in struct.iter_unpack("<8I",raw[start+24*commands:]):
        if (not 1<=dispatch<=commands or addr not in WORDS or not mask or (old^new)&~mask or z>1):
            raise ValueError("invalid store")
        f,emit,submit,kind,offset,count=cmds[dispatch-1]
        event=dict(command=dispatch,submit=submit,emitted=emit,old=old,new=new,mask=mask)
        if kind==5:
            if not offset<shape<=offset+count: raise ValueError("wrong raster range")
            packet,prim,lo,hi,flags,modes,fbp,zbp,formats=struct.unpack_from("<9I",raw,32+36*(shape-1))
            if (packet not in packets or packets[packet][0]!=f or packet>emit
                    or not (lo&65535)<=xy&65535<=(hi&65535) or not lo>>16<=xy>>16<=hi>>16):
                raise ValueError("unexpected pixel or emitting packet")
            event.update(packet=packet,path=packets[packet][1],shape=shape,primitive=prim&3,xy=xy,
                         flags=flags,modes=modes,fbp=fbp,zbp=zbp,formats=formats,kind="z" if z else "color")
            if z and (not flags&512 or flags&32 or not (modes>>8)&3 or
                      flags&64 and not modes&7 and (modes>>4)&3!=2):
                raise ValueError("impossible depth write")
            if z and zbp==0x1800 and formats>>8&255==0x31:
                i=WORDS.index(addr)
                if xy!=((i%4)|((i//4)<<16)) or mask!=0xffffff:
                    raise ValueError("non-native Z24 addressing")
        elif kind in (0,2) and not (z or xy or shape):
            event.update(kind="upload" if kind==0 else "local-copy")
        else: raise ValueError("unknown VRAM writer")
        events[f,addr].append(event)
    pixel_rows=[]
    for f in range(first,end):
        for i,word in enumerate(WORDS):
            # Writes between two picture boundaries must form a continuous
            # chain. Per-word ordering is required; unrelated lanes are free.
            chain=events[f-1,word]
            value=source[f-1]["words"][i]
            previous=0
            for step in chain:
                if step["old"]!=value or step["command"]<previous: raise ValueError("lost or reordered store")
                value,previous=step["new"],step["command"]
            if value!=source[f]["words"][i]: raise ValueError(f"{f}/{i}: unaccounted producer")
            if any(e["emitted"]<=source[f]["setup"] for e in events[f,word]):
                raise ValueError("new physical write before transfer")
            clears=[e for e in chain if e["kind"]=="z" and e["packet"] in source[f-1]["clear"]
                    and e["primitive"]==1 and e["modes"]>>8&3==1 and not e["new"]&0xffffff]
            if len(clears)!=1: raise ValueError(f"{f}/{i}: ambiguous depth clear")
            lo,hi=i*3//16,(i*3+2)//16
            pixel_rows.append(dict(field=f,point=i,address=4*word,clear=clears[0],last=chain[-1],writes=len(chain),
                                   copy=source[f]["setup"],first=source[f]["consumer"][lo],
                                   final=source[f]["consumer"][hi],cycle=source[f]["ticks"][lo]))
    result=dict(first=first,shapes=shapes,commands=commands,submits=submits,stores=n,
                sha256=hashlib.sha256(raw).hexdigest(),points=pixel_rows)
    save_audit(path/"writer-audit.json",result)
    print(path.name,first,len(pixel_rows),"points",n,"stores",Counter(a["last"]["kind"] for a in pixel_rows),flush=True)
    return result


def correlate(raw,marked,source,points):
    """Keep pass durations, gaps and the copy separate; never add CPU and GPU timelines."""
    head=struct.unpack_from("<8I",raw)
    magic,v,first,end,shapes,commands,copies,submits=head
    expected=struct.unpack_from("<8I",marked)
    at=32+36*shapes
    pos=at+24*commands
    if ((magic,v,copies)!=(0x31435a53,1,9) or first not in (10820,11020) or end!=first+8
            or head[1:6]!=expected[1:6] or submits!=expected[7] or expected[0]!=0x31575a53
            or len(raw)!=pos+8+32*(commands+copies) or raw[32:pos]!=marked[32:pos]
            or len(points)!=128 or not min(shapes,commands,submits)):
        raise ValueError("the stock GPU profile and physical writer descriptors differ")
    tick,=struct.unpack_from("<d",raw,pos)
    if not math.isfinite(tick) or abs(tick-52.083332062)>.00001:
        raise ValueError("unexpected Adreno timestamp period")
    rows={}
    previous=total=index=0
    transfers={}
    for f,packet,command,kind,a,b in struct.iter_unpack("<4I2Q",raw[pos+8:]):
        if (not first-1<=f<end or not 0<a<=b or a<previous or kind>9 or b-a>1e9):
            raise ValueError("invalid or overlapping GPU interval")
        previous=b
        if kind==9:
            if packet!=source[f]["setup"] or command!=index or f in transfers:
                raise ValueError("copy does not match TRXDIR")
            transfers[f]=dict(start=a,end=b,after=index,work=total)
            continue
        if index>=commands or command!=index+1: raise ValueError("out of order dispatch")
        field,emit,submit,pipeline,offset,count=struct.unpack_from("<6I",raw,at+24*index)
        if (f,packet,kind)!=(field,emit,pipeline) or not b-a: raise ValueError("incorrect dispatch stamp")
        index+=1
        rows[index]=dict(start=a,end=b,work=total,submit=submit,kind=kind,field=field)
        total+=b-a
    if index!=commands or set(transfers)!=set(range(first-1,end)):
        raise ValueError("incomplete GPU trace")
    result={}
    for f in range(first,end):
        begin=transfers[f-1]
        copy=transfers[f]
        selected=[p for p in points if p["field"]==f]
        if [p["point"] for p in selected]!=list(range(16)): raise ValueError("missing depth point")
        timings=[]
        for p in selected:
            clear=p["clear"]["command"]
            last=p["last"]["command"]
            if (not begin["after"]<clear<=last<=copy["after"] or rows[last]["field"]!=f-1
                    or rows[clear]["field"]!=f-1 or rows[clear]["kind"]!=5
                    or p["last"]["submit"]!=rows[last]["submit"]):
                raise ValueError("writer outside the current transfer")
            duration=rows[last]["end"]-rows[last]["start"]
            # Last write can occur anywhere inside this dispatch. Attribute
            # the full dispatch once, even when it contains all sixteen points.
            timings.append(dict(point=p["point"],clear=clear,last=last,
                before_ms=(rows[last]["work"]-begin["work"])*tick/1e6,
                dispatch_ms=duration*tick/1e6,
                after_ms=(copy["work"]-rows[last]["work"]-duration)*tick/1e6))
        work=copy["work"]-begin["work"]
        span=copy["start"]-begin["end"]
        if not 0<work<=span: raise ValueError("unaccounted transfer interval")
        result[f]=dict(dispatches=copy["after"]-begin["after"],gpu_ms=work*tick/1e6,
                       gaps_ms=(span-work)*tick/1e6,copy_ms=(copy["end"]-copy["start"])*tick/1e6,
                       points=timings,last=max(timings,key=lambda r:r["last"]))
    return dict(tick_ns=tick,fields=result)


def profile(path,marked,source,packets):
    proof=writers(marked,source,packets)
    raw=(path/"sega-cost.bin").read_bytes()
    result=correlate(raw,(marked/"sega-writes.bin").read_bytes(),source,proof["points"])
    m=json.loads((path/"run.json").read_text())
    base=json.loads((marked/"run.json").read_text())
    log=(path/"gs-replay.txt").read_text()
    tag,=[s for s in log.splitlines() if s.startswith("[sega-cost] ")]
    items=dict(p.split("=") for p in tag.split()[1:])
    if (not math.isclose(float(items.pop("tick")),result["tick_ns"]) or
            {k:int(v) for k,v in items.items()}!={k:proof[k] for k in ("first","shapes","commands","submits")}|dict(copies=9,invalid=0)
            or any(m[k]!=base[k] for k in ("game","reference","stream","summary","observed","command"))
            or receipt(log,"verify")!=m["summary"] or m.get("timing") or m["apk"]==base["apk"]):
        raise ValueError("mismatched stock dispatch validation")
    result.update(writers=marked.name,writer_sha256=proof["sha256"],sha256=hashlib.sha256(raw).hexdigest())
    save_audit(path/"cost-audit.json",result)
    for f,r in result["fields"].items():
        print(f,r["dispatches"],r["last"],"copy_us",round(r["copy_ms"]*1000,3),flush=True)
    return result


def route(path,reference):
    meta,rows,polls,metrics=records(path)
    base,original,pad,_=reference
    if (meta["route_id"]!=base["route_id"] or meta["route_id"] not in (MODE,SEGA_FIXED)
            or meta["route"]!=base["route"] or meta["observed"]!=base["observed"]
            or meta["inputs"]["staged_archives_sha256"]!=base["inputs"]["staged_archives_sha256"]
            or meta["scale"]!=1 or meta["audio"] or meta["surface"]!="ImageReader"
            or polls!=pad or [f for f,_ in polls]!=list(range(10000,11200))
            or any(not v.startswith("ff795a") for _,v in polls) or metrics["poll_to_next_buffer_samples"]!=1200
            or list(rows)!=list(original) or len(rows)!=11200):
        raise ValueError(f"{path.name}: Sega route or controls differ")
    if meta["route_id"]==SEGA_FIXED:
        reads=clock_reads((path/"runtime-waits.txt").read_text(),1700000000)
        if (meta["route"]["rtc"]!=1700000000 or reads!=meta["rtc_reads"] or reads!=base["rtc_reads"]
                or meta["command"][meta["command"].index("segaEpoch")+1]!="1700000000"):
            raise ValueError(f"{path.name}: different RTC responses")
    for f,r in rows.items():
        if r[4]!=original[f][4]:
            raise ValueError(f"{path.name}: field {f}, guest cycles {r[4]} vs {original[f][4]}")
    return meta,rows,metrics


def decode(raw,mode,rows,tiles):
    head=struct.unpack_from("<8I",raw)
    if (head[:6]!=(0x31444653,1,mode,10000,11200,FIELD.size) or head[7] or mode not in range(4)
            or len(raw)!=32+1200*FIELD.size): raise ValueError("wrong FIFO journal")
    timings={}
    counts=Counter()
    h=hashlib.sha256()
    for f,row in enumerate(FIELD.iter_unpack(raw[32:]),10000):
        events=[row[i:i+9] for i in range(0,54,9)]
        client,worker=events[:3],events[3:]
        begin,copy,submitted,mapped,wait,ready,collected,serial,offset,size,armed,early=row[54:66]
        issued,served,requests,invalid=row[66:]
        if not requests and not (issued or served or invalid) and f not in tiles: continue
        if ((issued,served,requests,invalid)!=(3,3,1,0) or not serial or (offset,size)!=(0x180000,8192)
                or not 0<begin<=copy<=submitted<=worker[0][0]<=wait<=ready<=collected<=worker[0][1]
                or not submitted<=mapped<=ready or armed not in (0,2) or (early or armed) and not mode&2):
            raise ValueError(f"{f}: incorrect download, calibration or copy timing")
        counts.update(transfers=1,issued=issued,served=served,armed=int(bool(armed)),early=int(bool(early)))
        data=b"".join(r[-1] for r in client)
        ticks=[r[4] for r in client]
        if f in tiles and (data!=tiles[f]["data"] or ticks!=tiles[f]["ticks"]):
            raise ValueError(f"{f}: bytes or guest cycles differ from PGS1")
        h.update(struct.pack("<I3Q",f,*ticks)+data)
        for i,(c,w) in enumerate(zip(client,worker)):
            enter,post,posted,returned,cycles,o,qwords,action,part=c
            take,done,x,y,active,carried,carry,how,actual=w
            n=16*(i+1)
            pixel=(n+2)//3
            if (not rows[f][1]<=enter<=post<=posted<=returned<=rows[f+1][1]
                    or not rows[f][4]<=cycles<rows[f+1][4] or cycles!=ticks[0]+10*i
                    or (o,qwords,action,how)!=(16*i,1,(1 if i==0 else 2) if mode&1 else 0,action)
                    or not post<=take<=done or action!=2 and done>returned
                    or i and (take<worker[i-1][1] or enter<client[i-1][3])
                    or (x,y,active,carried)!=(pixel%4,pixel//4,int(i<2),3*pixel-n)
                    or carry!=int.from_bytes(data[3*pixel-3:3*pixel],"little") or part!=actual):
                raise ValueError(f"{f}.{i}: invalid queue order, cursor or returned texel")
            counts.update(prime=int(action==1),hits=int(action==2))
        take,done=worker[0][:2]
        timings[f]=dict(request=client[2][3]-client[0][0],queue=take-client[0][1],prepare=copy-begin,
                        copy_submit=submitted-copy,submit_to_map=mapped-submitted,blocked=ready-wait,
                        collect=collected-ready,wakeup=client[0][3]-done,tail=client[2][3]-client[0][3])
    if (len(timings)!=head[6] or not set(tiles)<=timings.keys() or bool(counts["early"])!=bool(mode&2)
            or any(f not in timings for a in (10800,11000) for f in range(a,a+100))):
        raise ValueError("missing FIFO or adaptive submission coverage")
    def summary(a,b):
        return {k:[median(ns)/1e6,quantile(ns,.95)/1e6] for k in timings[a]
                for ns in [[timings[f][k] for f in range(a,b)]]}
    return dict(counts=dict(counts),sha256=h.hexdigest(),windows={a:summary(a,a+100) for a in (10800,11000)},
                detail_ns={f:timings[f] for a in (10820,11020) for f in range(a,a+8)})


def live(path,ref,tiles,mode,apk):
    meta,rows,metrics=route(path,ref)
    raw=(path/"sega-fifo.bin").read_bytes()
    log=(path/"runtime-waits.txt").read_text()
    command=meta["command"]
    if (meta["variant"]!="fifo" or meta["apk"]!=apk or meta["fifo"]!=dict(mode=mode,sha256=hashlib.sha256(raw).hexdigest())
            or any(command[command.index(k)+1]!=v for k,v in dict(segaFifo=str(mode),fastUntil="9400",rig="1",
                clean="1",trace="0",worker="1",waits="0",native32="1",submit="0").items())
            or ("[gpu] Adaptive 1x FIFO scheduling enabled" in log)!=bool(mode&2)
            or "[wait-stats]" in log or list(path.glob("test-*.png"))):
        raise ValueError(f"{path.name}: incorrect live controls")
    info=decode(raw,mode,rows,tiles)
    expected="[sega-fifo] mode="+str(mode)+" "+" ".join(f"{k}={info['counts'][k]}" for k in
             ("transfers","issued","served","prime","hits","armed","early"))+" invalid=0"
    if [v for v in log.splitlines() if v.startswith("[sega-fifo] ")]!=[expected]:
        raise ValueError("journal does not match process counters")
    info.update(mode=mode,metrics=metrics,run=path.name)
    save_audit(path/"fifo-audit.json",info)
    print(path.name,mode,info["counts"],info["sha256"],metrics["wall_ms"],
          [w["request"] for w in info["windows"].values()],flush=True)
    return info


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("references",nargs="+",type=Path)
    for path in parser.parse_args().references: oracle(path)
