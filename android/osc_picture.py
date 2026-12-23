"""Inspect TOCA 3's native draw targets and the scanout in a private PGS1 oracle."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import struct
import zlib

from gs_audit import GS_BYTES, PICTURE, ROW, VRAM, maps, messages
from pilot_gs import window
from pilot_manifest import file_hash


def rgb_image(path,pixels):
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    data=b"".join(b"\0"+b"".join(pixels[i:i+3] for i in range(y,y+512*4,4))
                  for y in range(0,len(pixels),512*4))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",512,448,8,2,0,0,0))+
                     chunk(b"IDAT",zlib.compress(data))+chunk(b"IEND",b""))


def phone_scanlines(path,width,height):
    """Validate all chunks, deflate output and filter bytes before comparing identical files."""
    data=path.read_bytes()
    if (not 0<width<=4096 or not 0<height<=4096 or
            data[:16]!=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or len(data)<33 or
            struct.unpack_from(">2I5B",data,16)!=(width,height,8,2,0,0,0)):
        raise ValueError(f"{path.name}: expected {width}x{height} RGB PNG")
    off=8
    compressed=bytearray()
    while off<len(data):
        if off+12>len(data): raise ValueError("short PNG chunk")
        size,kind=struct.unpack_from(">I4s",data,off)
        end=off+8+size
        if (end+4>len(data) or kind==b"IHDR" and off!=8 or
                kind==b"IEND" and (size or end+4!=len(data))):
            raise ValueError("bad PNG chunk")
        if zlib.crc32(data[off+4:end])!=struct.unpack_from(">I",data,end)[0]:
            raise ValueError("bad PNG CRC")
        if kind==b"IDAT": compressed.extend(data[off+8:end])
        off=end+4
    stride=3*width+1
    stream=zlib.decompressobj()
    raw=stream.decompress(compressed,stride*height+1)
    if len(raw)!=stride*height or not stream.eof or stream.unused_data or kind!=b"IEND":
        raise ValueError("bad PNG size")
    if max(raw[::stride])>4: raise ValueError("bad PNG filter")
    return raw


def phone_rgb(path,width=511,height=447):
    """Decode an Android RGB PNG only at the requested native scanout extent."""
    raw=phone_scanlines(path,width,height)
    stride=3*width+1
    rgb=bytearray()
    above=bytes(stride+2)
    for y in range(0,len(raw),stride):
        op=raw[y]
        row=bytearray(stride+2)
        if op==0:
            row[3:]=raw[y+1:y+stride]
            rgb.extend(row[3:])
            above=row
            continue
        for i in range(3,len(row)):
            a,b,c=row[i-3],above[i],above[i-3]
            if op==4:
                da,db,dc=abs(b-c),abs(a-c),abs(a+b-2*c)
                prediction=a if da<=db and da<=dc else b if db<=dc else c
            else:
                prediction=(0,a,b,(a+b)//2)[op]
            row[i]=(raw[y+i-2]+prediction)&255
        rgb.extend(row[3:])
        above=row
    return rgb


def plane(data,base,height,depth=False):
    """Unswizzle a native CT32 or Z24 target at FBW 8."""
    if len(data)!=VRAM or height not in (448,512) or not 0<=base<=512-8*(height//32):
        raise ValueError("unexpected page range")
    buf=bytearray()
    for y in range(height):
        row=(base+(y//32)*8)*2048
        dy=((y&1)<<1)|((y&6)<<3)|((y&8)<<4)|((y&16)<<5)
        for x in range(512):
            dx=(x&1)|((x&6)<<1)|((x&8)<<3)|((x&16)<<4)|((x&32)<<5)
            offset=4*(row+(x//64)*2048+((dx|dy)^(1536 if depth else 0)))
            buf.extend(data[offset:offset+4])
    if len(buf)!=512*height*4 or not any(buf): raise ValueError("empty plane")
    return buf


def picture(path,field,reference=None):
    m=json.loads((path/"run.json").read_text())
    first,end=window(m)
    if m["game"]!="toca3" or not first-4<field<=end: raise ValueError("outside TOCA 3 stream")
    for name in ("gs-pictures.bin","gs-packets.bin"):
        if file_hash(path/name)!=m["stream"][name]: raise ValueError("wrong stream")
    with ExitStack() as stack:
        pics=maps(stack,path/"gs-pictures.bin")
        stream=maps(stack,path/"gs-packets.bin")
        at=(field-first+3)*ROW
        marker,seq,prims=PICTURE.unpack_from(pics,at)
        if marker!=field: raise ValueError("wrong picture marker")
        n,payload=next((n,p) for n,(f,k,x,y,p) in enumerate(messages(stream),1) if k==6 and x==field)
        if n!=seq: raise ValueError("wrong present command")
        pmode,smode,disp1,disp2,_,display=struct.unpack("<6Q",payload)
        regs=struct.unpack_from("<45Q",pics,at+PICTURE.size)
        draw,z=regs[30:32]
        if (pmode!=0x8023 or smode!=1 or disp1!=disp2 or disp1 not in (0x1000,0x1070)
                or regs[43:45]!=(draw,z) or draw&0xffffffff not in (0x80000,0x80070)
                or z&0xffffffff!=0x10000e0):
            raise ValueError("review framebuffer and Z24 layout")
        start=at+PICTURE.size+GS_BYTES
        data=pics[start:start+VRAM]
    pages={"display":disp1&511,"draw":draw&511,"z24":z&511}
    out=dict(field=field,command=seq,primitives=prims,pages=pages,sha256={})
    width=((display>>32&4095)+1)//((display>>23&15)+1)
    height=((display>>44&2047)+1)//((display>>27&3)+1)
    if (width,height)!=(511,447): raise ValueError("unexpected scanout extent")
    out["extent"]=[width,height]
    for label,base in pages.items():
        buf=plane(data,base,448,label=="z24")
        out["sha256"][label]=hashlib.sha256(buf).hexdigest()
        if label!="z24": rgb_image(path/f"oracle-{field}-{label}.png",buf)
        if label=="display" and reference:
            phone=phone_rgb(reference/f"test-{field}.png")
            rgb=b"".join(buf[i:i+3] for y in range(height) for i in range(2048*y,2048*y+width*4,4))
            out["reference"]=reference.name
            out["rgb_sha256"]=hashlib.sha256(rgb).hexdigest()
            out["different_pixels"]=sum(rgb[i:i+3]!=phone[i:i+3] for i in range(0,len(rgb),3))
    (path/f"oracle-{field}.json").write_text(json.dumps(out,indent=2)+"\n")
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("field",type=int)
    parser.add_argument("--reference",type=Path,help="Compare the visible RGB extent to an independent diagnostic")
    args=parser.parse_args()
    print(picture(args.run,args.field,args.reference))
