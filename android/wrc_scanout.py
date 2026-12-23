"""Verify the SS1 one-field delay, then project isolated CT32 omissions into the next PAL copy."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import struct

from gs_audit import GS_BYTES,PICTURE,ROW,maps,messages
from gs_series import receipt
from pilot_manifest import file_hash
from wrc_mark_audit import expand,load
from wrc_mark_run import DISPLAY,HEADER,PLANE,STRIDE,png,scanout_order


# PATH3: 12 setup writes and 16 sprites. Each copies 32 columns of CT32 at
# page 64 to CT16S at page 0. Check the actual RGB truncation on each pair.
COPY="42647d1490e4db330f1294d5f0c8c1f517fbe4d683c6998d1606525b8306f136"


def addresses():
    for y in range(510):
        row=(y>>5)*8*2048+((y&1)<<1)+((y&6)<<3)+((y&8)<<4)+((y&16)<<5)
        for x in range(512):
            yield row+(x>>6)*2048+(x&1)+((x&6)<<1)+((x&8)<<3)+((x&16)<<4)+((x&32)<<5)


def verify(ref):
    m=json.loads((ref/"run.json").read_text())
    r=receipt((ref/"runtime-waits.txt").read_text(),"record")
    if m["game"]!="wrc" or r["first"] not in (14300,14460,14800) or r["fifo"]:
        raise ValueError("use a verified SS1 PGS1 capture")
    for name in ("gs-pictures.bin","gs-packets.bin"):
        if file_hash(ref/name)!=m["stream"][name]: raise ValueError("modified SS1 capture")
    source=list(addresses())
    dest=list(scanout_order())
    for order in (source,dest):
        if len(set(order))!=512*510 or min(order)<0 or max(order)>=512*512:
            raise ValueError("invalid PAL address layout")
    copies={}
    previous=None
    with ExitStack() as stack:
        packets=maps(stack,ref/"gs-packets.bin")
        images=maps(stack,ref/"gs-pictures.bin")
        for n,(f,k,x,y,p) in enumerate(messages(packets),1):
            if k==1 and f not in copies:
                if (x,y)!=(3,38) or hashlib.sha256(p).hexdigest()!=COPY:
                    raise ValueError(f"{f}: changed scanout packet")
                copies[f]=n
            if k!=6: continue
            pos=(f-r["from"])*ROW
            if (struct.unpack("<6Q",p)!=DISPLAY or PICTURE.unpack_from(images,pos)[:2]!=(f+1,n)
                    or f not in copies):
                raise ValueError("missing copy or mismatched PAL picture")
            pos+=PICTURE.size+GS_BYTES
            if previous is not None:
                cur=memoryview(images[pos:pos+PLANE//2]).cast("H")
                for j,(a,b) in enumerate(zip(source,dest,strict=True)):
                    v=previous[a]
                    rgb=((v>>3)&31)|((v>>6)&992)|((v>>9)&31744)
                    if rgb!=cur[b]&32767:
                        raise ValueError(f"picture {f+1}, pixel {j%512},{j//512}: incorrect previous-scene copy")
            previous=memoryview(images[pos+PLANE//2:pos+3*PLANE//2]).cast("I")
    if list(copies)!=list(range(r["from"],r["end"])) or len(copies)!=r["pictures"]:
        raise ValueError("incomplete scanout command coverage")
    result=dict(capture=ref.name,copy_sha256=COPY,commands=copies,pairs=len(copies)-1,
                visible_pixels=(len(copies)-1)*len(source),different=0)
    print(ref.name,"verified adjacent CT32 -> CT16S",result["pairs"],result["visible_pixels"],flush=True)
    (ref/"ss1-scanout.json").write_text(json.dumps(result,indent=2)+"\n")
    return result,source


def project(folder):
    """Keep actual same-picture changes separate from the next-copy counterfactual."""
    data=load(folder)
    audit=json.loads((folder/"marker-audit.json").read_text())
    if any(data[k]!=audit[k] for k in ("plan","signature","trace","first")):
        raise ValueError("unverified marker attribution")
    proof,order=verify(folder.parent/data["capture"])
    first=data["first"]
    def unpack(buf):
        return [memoryview(buf)[at:at+PLANE].cast("I") for at in
                (j*STRIDE+HEADER.size+PLANE+PLANE//2 for j in range(8))]
    def read(arm,original=None):
        return expand(folder.parent/arm["name"]/"wrc-marks.bin.zlib",arm["sha256"],original)
    original=read(data["arms"][0])
    base=unpack(original)
    results={}
    for arm in data["arms"]:
        if arm["arm"]==1: continue
        bit=arm["drop"]
        rows=unpack(read(arm,original)) if bit else base
        fields=[]
        bands=[0]*10
        for j,(a,b) in enumerate(zip(base,rows,strict=True)):
            f=first+j
            if f+1 not in proof["commands"]: continue
            before=sum(bands)
            rgb=bytearray() if not fields else None
            for index,i in enumerate(order):
                c=a[i]
                changed=(c^b[i])&0xf8f8f8
                if changed: bands[index//(512*51)]+=1
                if rgb is not None:
                    r,g,blue=c&248,(c>>8)&248,(c>>16)&248
                    if bit: r,g,blue=(255,g//4,blue//4) if changed else (r//2,g//2,blue//2)
                    rgb.extend((r,g,blue))
            if rgb is not None: png(folder/f"next-copy-{f+2}-omit-{bit}.png",rgb)
            fields.append(dict(marker=f,picture=f+2,command=proof["commands"][f+1],rgb=sum(bands)-before))
        if len(fields)!=(8 if first==14320 else 7):
            raise ValueError("missing observed successor")
        results[bit]=dict(fields=fields,bands=bands,total=sum(bands))
        print(folder.name,bit,"projected RGB",sum(bands),bands,flush=True)
    summary=dict(capture=proof["capture"],first=first,plan=audit["plan"],next_rgb=results)
    (folder/"next-copy.json").write_text(json.dumps(summary,indent=2)+"\n")
    return summary


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths",type=Path,nargs="+")
    parser.add_argument("--markers",action="store_true")
    args=parser.parse_args()
    for path in args.paths: (project if args.markers else verify)(path.resolve())
