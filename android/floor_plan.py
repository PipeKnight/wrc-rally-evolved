"""Audit the recorded streams independently of the phone's comparison counters."""
import argparse
from collections import Counter
import hashlib
import json
import mmap
from pathlib import Path
import struct


WINDOWS={"toca2":(8700,8800),"wrc":(14300,14500),"rre":(6500,6900)}


def sections(data):
    offset=0
    result={}
    for name in ("packets","ops","guest","reads","wire","draws","snapshots"):
        if offset+8>len(data): raise ValueError(f"{name}: missing length")
        n,=struct.unpack_from("<Q",data,offset)
        offset+=8
        if n>64*1024*1024 or offset+n*8>len(data): raise ValueError(f"{name}: invalid length")
        result[name]=(offset,offset+n*8)
        offset+=8*n
    if offset!=len(data): raise ValueError("unexpected data at end of plan")
    return result


def audit(data,first,last,wire):
    ranges=sections(data)
    def rows(name,layout):
        begin,end=ranges[name]
        item=struct.Struct("<"+layout)
        if (end-begin)%item.size: raise ValueError(f"{name}: incomplete row")
        for at in range(begin,end,item.size):
            yield item.unpack_from(data,at)

    start=first-30
    f=start
    begun=False
    counts=Counter()
    for size,tag,crc,marker in rows("packets","4I"):
        kind=tag>>24
        arg=tag&0xffffff
        if f>=last or marker!=f: raise ValueError("packet outside interval")
        if not begun:
            if (kind,arg,size,crc)!=(5,f,0,0): raise ValueError(f"{f}: expected vblank")
            begun=True
        elif kind==1 and arg in (1,2,3) and size and size%16==0:
            counts["gif"]+=1
            counts["bytes"]+=size
            if first<=f<last-100: counts[f"path{arg}"]+=size
        elif kind==6 and arg==f+1 and size==48:
            f+=1
            begun=False
        else: raise ValueError(f"{f}: unexpected queue item")
    if f!=last or begun: raise ValueError("missing presents")
    clocks={}
    snapshot_words=0
    for f,ee,io,ee_size,io_size,upto in rows("guest","6Q"):
        if f!=start+len(clocks) or not ee_size or not io_size or upto<=snapshot_words:
            raise ValueError("bad guest boundary")
        if clocks and (clocks[f-1][0]>=ee or clocks[f-1][1]>=io):
            raise ValueError("guest clock did not advance")
        clocks[f]=(ee,io)
        snapshot_words=upto
    if len(clocks)!=last-start or snapshot_words*8!=ranges["snapshots"][1]-ranges["snapshots"][0]:
        raise ValueError("missing guest snapshot")
    reads=Counter()
    previous=0
    for addr,f,tick,value in rows("reads","IIQQ"):
        if (f not in clocks or tick<previous or tick<clocks[f][0]
            or (f+1 in clocks and tick>=clocks[f+1][0])):
            raise ValueError("out-of-order privileged read")
        reads[hex(addr)]+=1
        previous=tick
    pos,end=ranges["wire"]
    polls=0
    for line in wire:
        field,_,response=line.split()
        if not start<=int(field)<last: continue
        if pos+8>end: raise ValueError("missing controller response")
        size,f=struct.unpack_from("<II",data,pos)
        pos+=8
        if not 0<size<=32 or f!=int(field) or data[pos:pos+size]!=bytes.fromhex(response):
            raise ValueError(f"{field}: different controller response")
        pos+=8*((size+7)//8)
        polls+=1
    if pos!=end or not polls: raise ValueError("unexpected SIO2 coverage")
    draws=[n for n,_ in rows("draws","QQ")]
    if len(draws)!=last-start or any(b<a for a,b in zip(draws,draws[1:])):
        raise ValueError("bad primitive counter")
    return dict(fields=len(clocks),polls=polls,reads=dict(reads),**counts,
                primitives=draws[-101]-draws[29],
                ops=(ranges["ops"][1]-ranges["ops"][0])//8,
                snapshots=snapshot_words*8,ee_cycles=clocks[last-100][0]-clocks[first][0],
                iop_cycles=clocks[last-100][1]-clocks[first][1])


def verify(path):
    meta=json.loads((path/"run.json").read_text())
    if meta["floor"]!="record": raise ValueError("use a record directory")
    first,end=WINDOWS[meta["game"]]
    if meta["route"]["limit"]!=end+100: raise ValueError("wrong floor range")
    with (path/"floor-plan.bin").open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        if hashlib.sha256(data).hexdigest()!=meta["plan_sha256"]: raise ValueError("incorrect plan digest")
        result=audit(data,first,meta["route"]["limit"],(path/"rig-polls.txt").read_text().splitlines())
    line,=[v for v in (path/"runtime-waits.txt").read_text(errors="replace").splitlines() if v.startswith("[floor] ")]
    stats=dict(v.split("=") for v in line.split()[1:])
    if (any(result[k]!=int(stats[k]) for k in ("bytes","fields","ops","snapshots"))
        or result["gif"]+2*result["fields"]!=int(stats["messages"])
        or sum(result["reads"].values())!=int(stats["reads"])):
        raise ValueError("plan disagrees with device counters")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    for path in parser.parse_args().run:
        print(path.name,verify(path))
