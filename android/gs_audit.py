"""Audit private GS streams, snapshots, FIFO bytes and matching CPU controls."""
import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
import mmap
from pathlib import Path
import struct
import zlib

import floor_plan
from floor_report import register_bytes
from gs_series import receipt
from gs_snapshot import audit, GS_BYTES, GS_SIZE, GIF_SIZE, VRAM, CLUT
from pilot_gs import window
from pilot_manifest import file_hash


MAGIC=0x31534750
HEADER=struct.Struct("<4I")
RANGE=struct.Struct("<8I")
PICTURE=struct.Struct("<3Q")
ROW=PICTURE.size+GS_BYTES+VRAM+CLUT
CURSOR=struct.Struct("<8s2IB13I")


def snapshot(data):
    offset=GS_SIZE+GIF_SIZE
    result=audit(data[:offset])
    tag,cbp0,cbp1,active,*cursor=CURSOR.unpack_from(data,offset)
    if (tag!=b"cursor\0\0" or active>1 or cursor[7]>cursor[6] or cursor[9]>7 or
        not 0<cursor[8]<=32 or offset+CURSOR.size+cursor[-1]+8!=len(data) or data[-8:]!=b"end\0\0\0\0\0"):
        raise ValueError("invalid cursor snapshot")
    return dict(result,cbp=[cbp0,cbp1],upload_active=active,upload_done=cursor[7],
                upload_total=cursor[6],lead_bits=cursor[9],pending_bytes=cursor[-1])


def messages(data):
    if len(data)<RANGE.size: raise ValueError("missing header")
    magic,version,start,first,end,scale,a,b=RANGE.unpack_from(data)
    if (magic,version,start+4,scale,a,b)!=(MAGIC,1,first,1,0,0) or not first<end<=20000:
        raise ValueError("invalid header")
    pos=RANGE.size
    f=start
    open_field=False
    fifo=None
    previous=0
    while pos<len(data):
        if f>=end or len(data)-pos<HEADER.size: raise ValueError(f"{pos}: unexpected header")
        kind,size,x,y=HEADER.unpack_from(data,pos)
        pos+=HEADER.size
        if pos+size>len(data): raise ValueError(f"{pos}: short payload")
        if fifo is not None:
            if (kind,size,x,y)!=(37,fifo*16,fifo,f): raise ValueError(f"{pos}: missing FIFO response")
            fifo=None
        elif not open_field:
            if (kind,size,x,y)!=(5,0,f,0): raise ValueError(f"{pos}: expected marker {f}")
            open_field=True
        elif kind==1:
            if not size or size!=y*16 or x not in (1,2,3): raise ValueError(f"{pos}: invalid GIF")
        elif kind==6:
            if (x,y,size)!=(f+1,0,48): raise ValueError(f"{pos}: wrong presentation")
            open_field=False
        elif kind in (32,33,34,35,36,38) and size==16 and y==f:
            tick,value=struct.unpack_from("<QQ",data,pos)
            if tick<previous: raise ValueError(f"{pos}: event clock moved backwards")
            previous=tick
            if kind==36:
                if not 0<x<=1<<20: raise ValueError(f"{pos}: invalid FIFO length")
                fifo=x
            if kind==34 and x not in (0x60,0x61,0x62): raise ValueError(f"{pos}: invalid signal")
        else: raise ValueError(f"{pos}: invalid command {kind}")
        yield f,kind,x,y,data[pos:pos+size]
        if kind==6: f+=1
        pos+=size
    if f!=end or open_field or fifo is not None: raise ValueError("missing final picture")


def maps(stack,path):
    return stack.enter_context(mmap.mmap(stack.enter_context(path.open("rb")).fileno(),0,access=mmap.ACCESS_READ))


def sega_downloads(data,initial=None,images=None):
    """The measured route reads one whole 4x4 Z24 tile per field in three FIFO calls."""
    digest=hashlib.sha256()
    first=None
    fields=0
    transfer=None
    values=[]
    # Each 4x4 Z24 source is in block 24 of the first page at SBP 0x1800.
    # Check all three slices against the last committed words independently
    # of the download function, including the two split texels.
    byte=0x1800*256+24*256
    def tile(memory,base):
        order=(0,1,4,5,2,3,6,7,16,17,20,21,18,19,22,23)
        return b"".join(memory[base+byte+4*i:base+byte+4*i+3] for i in order)
    for n,(f,k,x,y,p) in enumerate(messages(data),1):
        if k==1 and x==2 and len(p)==96:
            tag,desc=struct.unpack_from("<QQ",p)
            if tag&32767==5 and (tag>>58)==4 and desc&15==14:
                regs=list(struct.iter_unpack("<QQ",p[16:]))
                if regs[-1]==(1,0x53):
                    if transfer or values or regs!=[(0x31081800,0x50),(0,0x51),(0x400000004,0x52),
                                                    (0,0x61),(1,0x53)]:
                        raise ValueError(f"{n}: changed Z24 download setup")
                    transfer=n
        if k==36:
            if not transfer or len(values)>=3 or x!=1 or struct.unpack_from("<Q",p,8)[0]!=len(values)*16:
                raise ValueError(f"{n}: out-of-order Z24 slice")
        if k==37:
            values.append(p)
            if first is None: first=dict(marker=f,setup=transfer,request=n-1,response=n)
        if k==6:
            if not transfer or len(values)!=3: raise ValueError(f"{n}: incomplete Z24 tile")
            actual=b"".join(values)
            if initial is not None:
                previous=tile(images,(fields-1)*ROW+PICTURE.size+GS_BYTES) if fields else tile(initial,GS_SIZE-CLUT-4-VRAM)
                if actual!=previous: raise ValueError(f"{n}: Z24 tile changed since the preceding boundary")
            digest.update(actual)
            fields+=1
            transfer=None
            values=[]
    return dict(first=first,tiles=fields,bytes=fields*48,sha256=digest.hexdigest(),
                previous_tile_checks=fields if initial is not None else 0)


def controls(plan,start,end):
    ranges=floor_plan.sections(plan)
    def rows(name,layout):
        a,b=ranges[name]
        row=struct.Struct("<"+layout)
        for i in range(a,b,row.size): yield row.unpack_from(plan,i)
    packets=(r for r in rows("packets","4I") if start<=r[3]<end)
    reads=(r for r in rows("reads","IIQQ") if start<=r[1]<end)
    draws={row[0]+1:d for row,d in zip(rows("guest","6Q"),rows("draws","2Q"),strict=True)}
    return packets,reads,draws


def verify(path,reference=None,*,z24_control=None):
    meta=json.loads((path/"run.json").read_text())
    if meta["variant"]!="gs-stream" or meta["scale"]!=1 or "after" not in meta:
        raise ValueError("incomplete capture")
    for kind in ("begin","end","pictures","packets"):
        name=f"gs-{kind}.bin"
        if file_hash(path/name)!=meta["stream"][name]: raise ValueError(name+": digest mismatch")
    stats=receipt((path/"runtime-waits.txt").read_text(errors="replace"),"record")
    first,end=window(meta)
    start=first-4
    initial=(path/"gs-begin.bin").read_bytes()
    final=(path/"gs-end.bin").read_bytes()
    begin,finish=map(snapshot,(initial,final))
    with ExitStack() as stack:
        stream=maps(stack,path/"gs-packets.bin")
        images=maps(stack,path/"gs-pictures.bin")
        if RANGE.unpack_from(stream)[2:5]!=(start,first,end) or len(images)!=(end-start)*ROW:
            raise ValueError("incorrect coverage")
        if reference:
            base=json.loads((reference/"run.json").read_text())
            if (base["game"]!=meta["game"] or base["route"]!=meta["route"]):
                raise ValueError("different route or checkpoint")
            if meta["game"]=="rre":
                if (any(m["observed"]["state"] is not None or "initial_state_sha256" in m["inputs"]
                        for m in (base,meta)) or base["motegi_producer"]!=meta["motegi_producer"] or
                        base["inputs"]["staged_archives_sha256"]!=meta["inputs"]["staged_archives_sha256"]):
                    raise ValueError("different cold Motegi producer")
            elif base["inputs"]["initial_state_sha256"]!=meta["inputs"]["initial_state_sha256"]:
                raise ValueError("different checkpoint")
            for name,columns in (("rig-polls.txt",(0,2)),("rig-fields.txt",(0,4,6,7,8,9))):
                def rows(root):
                    return [tuple(line.split()[c] for c in columns) for line in (root/name).read_text().splitlines()]
                if rows(path)!=rows(reference): raise ValueError("control differs: "+name)
            plan=maps(stack,reference/"floor-plan.bin")
            if hashlib.sha256(plan).hexdigest()!=base["plan_sha256"]: raise ValueError("wrong floor plan")
            named=maps(stack,reference/"floor-gs.bin")
            if hashlib.sha256(named).hexdigest()!=base["gs_sha256"]: raise ValueError("wrong GS reference")
            packets,reads,draws=controls(plan,start,end)
            # The floor snapshot array begins at the plan's first picture,
            # even if this oracle covers a later subwindow of the route.
            base_picture=min(draws)
            if (len(named)!=len(draws)*GS_BYTES or list(draws)!=list(range(base_picture,base_picture+len(draws)))
                    or start+1<base_picture or end>max(draws)):
                raise ValueError("uncovered floor register range")
        counts=Counter()
        volume=Counter()
        fifo_sizes=Counter()
        offsets=Counter()
        nonzero=0
        read_digest=hashlib.sha256()
        first_read=None
        padding=0
        gif=0
        primitives=begin["primitives"]
        wire=hashlib.sha256()
        for n,(f,k,x,y,p) in enumerate(messages(stream),1):
            counts[k]+=1
            if k==1:
                gif+=len(p)
                if f>=first: volume[x]+=len(p)
                wire.update(struct.pack("<II",x,len(p)))
                wire.update(p)
            if reference and k in (1,5,6):
                if next(packets,None)!=(len(p),(k<<24)|x,zlib.crc32(p),f):
                    raise ValueError(f"command {n}: different control packet")
            if k in (32,36,37):
                read_digest.update(struct.pack("<4I",n,k,x,y))
                read_digest.update(p)
                if first_read is None: first_read=dict(marker=f,command=n,kind=k,arg=x)
            if k==32 and reference:
                if next(reads,None)!=(x,y,*struct.unpack("<QQ",p)):
                    raise ValueError(f"command {n}: different read")
            if k==36:
                offsets[struct.unpack("<QQ",p)[1]]+=1
            if k==37:
                fifo_sizes[len(p)]+=1
                nonzero+=int(any(p))
            if k==6:
                offset=(f-start)*ROW
                field,command,total=PICTURE.unpack_from(images,offset)
                if (field,command)!=(x,n) or total<primitives: raise ValueError(f"command {n}: invalid picture")
                primitives=total
                offset+=PICTURE.size
                raw=images[offset:offset+GS_BYTES]
                regs=register_bytes(raw)
                if reference and draws[field]!=(total,zlib.crc32(regs)): raise ValueError(f"{field}: different GS state")
                if reference:
                    pos=(field-base_picture)*GS_BYTES
                    prior=named[pos:pos+GS_BYTES]
                    if register_bytes(prior)!=regs: raise ValueError(f"{field}: different named register bytes")
                    padding+=sum(a!=b for a,b in zip(prior,raw))
        if reference and (next(packets,None) or next(reads,None)): raise ValueError("missing control messages")
        if (primitives!=finish["primitives"] or regs!=register_bytes(final[8:8+GS_BYTES]) or
                images[-VRAM-CLUT:-CLUT]!=final[GS_SIZE-CLUT-4-VRAM:GS_SIZE-CLUT-4] or
                images[-CLUT:]!=final[GS_SIZE-CLUT:GS_SIZE]):
            raise ValueError("last picture differs from closing snapshot")
        if stats!=dict(first=first,end=end,**{"from":start},pictures=counts[6],commands=n,gif=gif,
                       reads=counts[32],fifo=counts[37],invalid=0):
            raise ValueError("device summary differs")
        z24=sega_downloads(stream,initial,images) if meta["game"]=="sega" else None
        if z24 and not nonzero:
            # The late 4x4 source can be entirely clear. Still require real
            # responses, all physical source comparisons and a varied primary.
            if (first!=11020 or z24_control is None or z24["tiles"]!=12 or
                    z24["previous_tile_checks"]!=12 or counts[37]!=36):
                raise ValueError("missing nonzero FIFO control")
            other=json.loads((z24_control/"run.json").read_text())
            if (any(other[k]!=meta[k] for k in ("game","route","route_id","apk","inputs","observed","rtc_reads"))
                    or window(other)!=(10800,10900)):
                raise ValueError("wrong nonzero Z24 companion")
            primary=verify(z24_control)
            if primary["z24"]["tiles"]!=104 or not primary["nonzero_responses"]:
                raise ValueError("incomplete nonzero primary")
            z24["nonzero_control"]=z24_control.name
        measured_primitives=primitives-PICTURE.unpack_from(images,(first-start-1)*ROW)[2]
    return dict(begin=begin,finish=finish,commands=dict(counts),measured_bytes=dict(volume),
                measured_primitives=measured_primitives,gif_sha256=wire.hexdigest(),floor_checked=bool(reference),
                padding_deltas=padding if reference else None,fifo_sizes=dict(fifo_sizes),fifo_offsets=dict(offsets),
                nonzero_responses=nonzero,first_read=first_read,reads_sha256=read_digest.hexdigest(),z24=z24)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--floor",type=Path)
    args=parser.parse_args()
    result=verify(args.run,args.floor)
    (args.run/"stream-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print(args.run.name,json.dumps(result,indent=2))
