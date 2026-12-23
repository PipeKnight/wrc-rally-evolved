"""Prepare a private ARMSX2 v9 starting state for the unchanged PGS1 command file."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from gs_audit import snapshot
from gs_snapshot import CLUT, GS_BYTES, GS_SIZE, PRIVILEGED, VRAM
from pilot_manifest import file_hash


SERIAL={"toca2":"SLES-52638","toca3":"SLUS-21182","wrc":"SCES-53247","sega":"SLPM-66212"}
PRIV_OFFSETS=(0,16,32,48,64,80,96,112,144,128,160,176,192,208,224,4096,4112,4160,4224)
FREEZE_BYTES=VRAM+509
EXTRA_BYTES=16+1024+3*32


def privileged(data):
    values=PRIVILEGED.unpack_from(data,8+GS_BYTES)
    result=bytearray(8192)
    for offset,value in zip(PRIV_OFFSETS,values[:19],strict=True):
        if offset==4096: value|=values[-1]<<13
        struct.pack_into("<Q",result,offset,value)
    return result


def palette(raw):
    # The source records one word per logical entry. GSClut stores the low
    # and high halves of 256 32-bit entries in separate 16-bit banks.
    words=struct.unpack("<512I",raw)
    if any(words[256:]):
        if max(words)>65535: raise ValueError("ambiguous mixed CLUT banks; use an earlier cut")
        return struct.pack("<512H",*words)
    return struct.pack("<512H",*(v&65535 for v in words[:256]),*(v>>16 for v in words[:256]))


def vertex(data,at):
    x,y,z,rgba,q,s,t,u,v,f=struct.unpack_from("<9IB",data,at)
    if x>65535 or y>65535 or u>16383 or v>16383: raise ValueError("bad queued vertex")
    return struct.pack("<8I",s,t,rgba,q,x|(y<<16),z,u|(v<<16),f)


def freeze(data):
    info=snapshot(data)
    if (info["active_paths"] or info["active_scans"] or info["pending_bits"] or info["carried"] or
        info["upload_active"] or info["lead_bits"] or info["pending_bytes"] or info["finish_pending"]):
        raise ValueError("cut with unfinished work; capture an earlier complete prefix")
    r=struct.unpack_from("<45Q",data,8)
    prim=r[0] if r[2]&1 else (r[0]&7)|(r[1]&~7)
    words=[prim,*(r[k] for k in (2,7,8,9,10,11,12,13,14,15,18,16,17,17))]
    for at in (19,32):
        ctx=r[at:at+13]
        # GSState stores ZBUF.PSM after applying the color/depth swizzle rule.
        z=ctx[12]&~(0x30<<24)
        if (ctx[11]>>24)&0x30!=0x30: z|=0x30<<24
        words.extend([*(ctx[k] for k in (4,0,2,1,5,6,7,8,9,10,11)),z])
    out=bytearray(struct.pack("<I39Q",9,*words))
    out.extend(struct.pack("<QQIIQQ",r[3],r[4],r[5]&0x3fff3fff,r[6]>>56,0,0))
    write=r[18]&3==0
    if not write and info["transfer_active"] and info["transfer_xy"]!=[0,0]:
        raise ValueError("partial download; capture an earlier complete prefix")
    pos=r[16]>>(32 if write else 0)
    x,y=pos&2047,(pos>>16)&2047
    w,h=r[17]&4095,(r[17]>>32)&4095
    out.extend(struct.pack("<4i3Q7i?",x,y,w,h,r[15],r[16],r[17],x,y,x+w,y+h,0,0,0,write))
    out.extend(data[GS_SIZE-CLUT-4-VRAM:GS_SIZE-CLUT-4])
    out.extend(bytes(4*20))  # All four decoder paths idle at the cut.
    out.extend(data[8+360:8+364])
    if len(out)!=FREEZE_BYTES: raise ValueError("incorrect v9 layout")
    # Standard Defrost reloads TEX0 and drops strip history. The staged
    # reader consumes this extension instead; no synthetic GIF is injected.
    out.extend(struct.pack("<4s3I",b"PGX1",*info["cbp"],info["queued"]))
    out.extend(palette(data[GS_SIZE-CLUT:GS_SIZE]))
    for i in range(3):
        out.extend(vertex(data,8+364+40*i) if i<info["queued"] else bytes(32))
    if len(out)!=FREEZE_BYTES+EXTRA_BYTES: raise ValueError("invalid starting state")
    return out


def bootstrap(data,game):
    state=freeze(data)
    serial=SERIAL[game].encode("ascii")
    header=struct.pack("<9I",9,len(state),36,len(serial),0,0,0,36+len(serial),0)
    header+=serial+struct.pack("<II",0x564f5250,1)
    # One VSync token lets the stock reader recognize the container. The
    # private entry point loads its state and consumes PGS1 in place of it.
    return struct.pack("<II",0xffffffff,len(header))+header+state+privileged(data)+b"\x01\x00"


def convert(path):
    meta=json.loads((path/"run.json").read_text())
    audit=json.loads((path/"stream-audit.json").read_text())
    data=(path/"gs-begin.bin").read_bytes()
    if (hashlib.sha256(data).hexdigest()!=meta["stream"]["gs-begin.bin"] or
        snapshot(data)!=audit["begin"] or file_hash(path/"gs-packets.bin")!=meta["stream"]["gs-packets.bin"]):
        raise ValueError("source changed after audit")
    file=path/"initial.gs"
    file.write_bytes(bootstrap(data,meta["game"]))
    print(path.name,SERIAL[meta["game"]],file.stat().st_size,file_hash(file))
    return file


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    for run in parser.parse_args().run: convert(run)
