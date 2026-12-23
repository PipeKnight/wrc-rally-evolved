"""Verify the native-scale graphics sections of private ARM64 checkpoints."""
import argparse
import hashlib
import json
import mmap
from pathlib import Path
import struct


GS_BYTES=2536
VRAM=4*1024*1024
CLUT=512*4
PATH=struct.Struct("<B3x5IQBB6x")
PRIVILEGED=struct.Struct("<19QIQB")
TRANSFER=struct.Struct("<B3x4I4sQ")
GS_SIZE=8+GS_BYTES+PRIVILEGED.size+TRANSFER.size+VRAM*2+12+CLUT
GIF_SIZE=8+8*PATH.size+4+16*8


def tag(name):
    return name.ljust(8,b"\0")


def locate(data):
    """Do not use the first 'gs' string: guest RAM can contain it too."""
    if data[:8]!=b"PS2STATE" or data[12:20]!=tag(b"ee") or data[-8:]!=tag(b"end"):
        raise ValueError("unrecognized checkpoint")
    version=struct.unpack_from("<I",data,8)[0]
    if version not in (11,12): raise ValueError("unverified state version")
    found=[]
    pos=20
    while (pos:=data.find(tag(b"gs"),pos))!=-1:
        gif=pos+GS_SIZE
        end=gif+GIF_SIZE
        if data[gif:gif+8]==tag(b"gif") and data[end:end+8]==tag(b"iop"):
            found.append((pos,end))
        pos+=8
    if len(found)!=1: raise ValueError("missing or ambiguous native GS/GIF sections")
    return version,found[0]


def audit(blob):
    if len(blob)!=GS_SIZE+GIF_SIZE or blob[:8]!=tag(b"gs") or blob[GS_SIZE:GS_SIZE+8]!=tag(b"gif"):
        raise ValueError("incorrect GS/GIF layout")
    pos=8+GS_BYTES
    queued,=struct.unpack_from("<i",blob,8+484)
    *priv,finish,prims,odd=PRIVILEGED.unpack_from(blob,pos)
    pos+=PRIVILEGED.size
    active,x,y,bits,pending,carry,carried=TRANSFER.unpack_from(blob,pos)
    if not (0<=queued<=3 and odd<=1 and active<=1 and bits<=32 and carried<=3):
        raise ValueError("invalid GS queue, parity or transfer")
    pos+=TRANSFER.size
    cpu=blob[pos:pos+VRAM]
    pos+=VRAM
    scale,words=struct.unpack_from("<II",blob,pos)
    pos+=8
    gpu=blob[pos:pos+VRAM]
    pos+=VRAM
    entries,=struct.unpack_from("<I",blob,pos)
    if (scale,words,entries)!=(1,VRAM//4,CLUT//4) or cpu!=gpu:
        raise ValueError("non-native, incomplete or divergent VRAM")
    palette=blob[pos+4:pos+4+CLUT]
    # The CPU rasterizer can be disabled. Never replace the GPU palette with
    # the stale palette in State, even when both VRAM copies are identical.
    different=sum(a!=b for a,b in zip(struct.iter_unpack("<I",blob[8+488:8+GS_BYTES]),
                                       struct.iter_unpack("<I",palette)))
    def paths(at):
        live=[]
        for i in range(1,4):
            busy,nloop,loop,nreg,reg,mode,regs,eop,ad=PATH.unpack_from(blob,at+i*PATH.size)
            if busy>1 or eop>1 or ad>1 or mode>3 or (busy and not (loop<nloop<=32767 and reg<nreg<=16)):
                raise ValueError(f"invalid GIF path {i}")
            if busy: live.append(i)
        return live
    return dict(gs_bytes=GS_SIZE,gif_bytes=GIF_SIZE,queued=queued,primitives=prims,odd=odd,
                finish_pending=finish,transfer_active=active,transfer_xy=[x,y],pending_bits=bits,carried=carried,
                active_paths=paths(GS_SIZE+8),active_scans=paths(GS_SIZE+8+4*PATH.size+4+128),
                different_palette_words=different,vram_sha256=hashlib.sha256(gpu).hexdigest(),
                palette_sha256=hashlib.sha256(palette).hexdigest(),graphics_sha256=hashlib.sha256(blob).hexdigest())


def verify(path):
    with path.open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        version,(start,end)=locate(data)
        return dict(version=version,offset=start,state_sha256=hashlib.sha256(data).hexdigest(),
                    **audit(data[start:end]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint",type=Path,nargs="+")
    for path in parser.parse_args().checkpoint:
        print(path.name,json.dumps(verify(path),indent=2))
