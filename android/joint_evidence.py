"""Audit both P/Q differential receipts and attribute differences between two GS producers."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import struct

from floor_report import register_bytes
from gs_audit import GS_BYTES,PICTURE,ROW,VRAM,maps,messages
from osc_picture import phone_rgb
from pilot_gs import window
from pilot_manifest import file_hash
from vu_shadow import KEYS


def corpus(path,stage):
    root=path.parent
    meta=json.loads((root/"run.json").read_text())
    record=json.loads(path.read_text())
    files=[stage/v for v in ("vu-efu-joint","arm64-v8a-toca3-vu.a","arm64-v8a-toca3-vu-joint.a")]
    files+=[root/"vu-cases.bin",root/"vu-missing/3AEB87CCF81C9054_2888.bin"]
    files+=[root.parent/"recorded-vu1"/f"{key}_{pc}.bin" for pc,key in KEYS.items()]
    hashes={p.name:file_hash(p) for p in files}
    if (hashes!=record["hashes"] or record["status"] or meta["variant"]!="vu-probe"
            or hashes["vu-cases.bin"]!=meta["vu_probe"]["vu-cases.bin"]
            or any(meta["before"][k]!=record["device"][k] for k in ("model","android","build"))):
        raise ValueError("unmatched EFU inputs, executable or phone")
    data=(root/"vu-cases.bin").read_bytes()
    if struct.unpack_from("<8I",data)!=(0x31435556,17024,2048,46,5500,6200,3754796,0) or len(data)!=32+2094*17024:
        raise ValueError("wrong World Tour corpus")
    cases=Counter()
    for i in range(32,len(data),17024):
        key,f,pc,top,itop,efu,size=struct.unpack_from("<Q6I",data,i)
        code=f"{pc:04X}"
        if (not 5500<=f<6200 or size!=608 or efu!=int(code in KEYS)
                or efu and KEYS[code]!=f"{key:016X}"):
            raise ValueError("invalid EFU case descriptor")
        if efu: cases[code]+=1
    lines=record["report"].splitlines()
    if (lines.count("fixed_archive=exact")!=1 or
            lines.count("fallback=2888 nested_branch=1 registered=0 efu=0")!=1):
        raise ValueError("missing fixed archive or branch rejection")
    entries={}
    total=Counter()
    for line in lines:
        if not line.startswith("entry="): continue
        parts=dict(kv.split("=") for kv in line.split())
        pc=parts.pop("entry")
        row={k:int(v) for k,v in parts.items()}
        if (pc in entries or pc not in KEYS or row["cases"]!=cases[pc] or row["kicks"]!=cases[pc]
                or row["immediate_change"]!=cases[pc] or row["joint_diff"] or row["joint_trace"]
                or row["stock_regs"] or not 0<=row["stock_diff"]==row["stock_mem"]==row["stock_kick"]<=cases[pc]
                or not 0<=row["stock_trace"]<=cases[pc] or row["events"]<=0):
            raise ValueError("invalid differential receipt: "+line)
        entries[pc]=row
        total.update(row)
    if (entries.keys()!=KEYS.keys() or (total["cases"],total["events"],total["stock_diff"],total["stock_trace"])
            !=(364,12838,349,352)):
        raise ValueError("missing lighting or negative control evidence")
    print(root.name,path.name,hashes["vu-cases.bin"],dict(total))
    return data,dict(path=path.name,run=root.name,hashes=hashes,entries=entries,totals=total)


def differential(left,right,stage):
    a,x=corpus(left,stage)
    b,y=corpus(right,stage)
    comparison=json.loads((right.parent/"joint-audit.json").read_text())
    if (comparison["control"]!=left.parent.name or comparison["corrected"]!=right.parent.name
            or x["entries"]!=y["entries"] or x["hashes"]["arm64-v8a-toca3-vu.a"]!=comparison["stock"]
            or y["hashes"]["arm64-v8a-toca3-vu-joint.a"]!=comparison["joint"]):
        raise ValueError("different builds or controls")
    inputs=Counter()
    for i in range(32,len(a),17024):
        if a[i:i+32]!=b[i:i+32]: raise ValueError("sample order changed")
        changed=a[i+640:i+17024]!=b[i+640:i+17024]
        inputs.update(cases=1,regs=a[i+32:i+640]!=b[i+32:i+640],memory=changed,
                      efu_memory=changed and struct.unpack_from("<I",a,i+24)[0])
    regions={}
    for field in (5500,6199):
        name=f"test-{field}.png"
        u,v=(phone_rgb(p.parent/name) for p in (left,right))
        xy=[(i//3%511,i//1533) for i in range(0,len(u),3) if u[i:i+3]!=v[i:i+3]]
        if len(xy)!=comparison["images"][name]["changed"]: raise ValueError("wrong RGB count")
        regions[field]=dict(changed=len(xy),row231=sum(y==231 for x,y in xy),
                            rear_box=sum(140<=x<=362 and 240<=y<=406 for x,y in xy),
                            above_box=sum(y<240 for x,y in xy),below404=sum(y>404 for x,y in xy))
    result=dict(original=x,corrected=y,input_differences=inputs,regions=regions)
    (right.parent/"efu-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print("sample input differences",inputs,"visible changes",regions)
    return result


def copy_source(sequence):
    """Decode the four CT32 sprites that reuse part of the main Z allocation."""
    setup,test,draw=(list(struct.iter_unpack("<QQ",p)) for p in sequence)
    if (len(setup)!=7 or setup[1:5]!=[(0x1bf000001ff0000,0x40),(0x1bf000001ff0000,0x41),
                                     (0x720000007000,0x18),(0x720000007000,0x19)]
            or len(test)!=3 or test[1:]!=[(0x50000,0x47),(0x1310000e0,0x4e)]
            or len(draw)!=23 or draw[1:4]!=[(0x80100,0x4c),(0,0x14),(0x28,0x42)]
            or draw[4] not in ((0x664020000,6),(0x664020e00,6))
            or draw[5:7]!=[(0x3f80000080808080,1),(0x40ab400000008004,0x5353)]):
        raise ValueError("unrecognized Z-region color pass")
    base=(draw[4][0]&16383)//32
    for i in range(4):
        for endpoint in range(2):
            uv,xyz=draw[7+4*i+2*endpoint:9+4*i+2*endpoint]
            x=min(153+32*(i+endpoint),254)
            y=282+108*endpoint
            u=(x-128)*16+5*(i+endpoint) if x<254 else 127*16
            v=(y+endpoint)*16
            if uv!=(u|(v<<32),0) or xyz!=((0x7000+16*x)|((0x7200+16*y)<<32),0xffffffff):
                raise ValueError("different CT32 sprite or texture coordinates")
    return base


def packet_delta(a,b,copies=None):
    # A PATH1 transfer can contain more than one packed tag. Count different
    # register words independently of the decoded pictures, including unused bits.
    c=Counter()
    paths={}
    previous=[]
    for n,(left,right) in enumerate(zip(messages(a),messages(b),strict=True),1):
        f,k,path,qwc,p=left
        q=right[4]
        if left[:4]!=right[:4] or len(p)!=len(q): raise ValueError(f"{n}: changed command shape")
        if k!=1:
            if p!=q: raise ValueError(f"{n}: changed event or display")
            continue
        c["packets"]+=1
        changed=p!=q
        if copies is not None:
            if path==2 and p[16:32]==struct.pack("<QQ",0x80100,0x4c):
                if changed or f+1 in copies: raise ValueError("changed or repeated color copy")
                copies[f+1]=(n,copy_source([*previous,p]))
            previous=(previous+[p])[-2:]
        if changed: c[f"path{path}"]+=1
        pos=0
        while pos<len(p):
            if path not in paths:
                tag,regs=struct.unpack_from("<QQ",p,pos)
                if p[pos:pos+16]!=q[pos:pos+16]: raise ValueError(f"{n}: changed GIF tag")
                pos+=16
                loops,nr,fmt=tag&32767,(tag>>60) or 16,(tag>>58)&3
                if not loops: continue
                paths[path]=(fmt,nr,regs,0,loops if fmt>=2 else loops*nr)
                continue
            fmt,nr,regs,reg,left_count=paths[path]
            stride=8 if fmt==1 else 16
            take=min(left_count,(len(p)-pos)//stride)
            if not take: raise ValueError("split register or short packet")
            end=pos+stride*take
            if changed and p[pos:end]!=q[pos:end]:
                for j,off in enumerate(range(pos,end,stride)):
                    x,y=p[off:off+stride],q[off:off+stride]
                    if x==y: continue
                    r=(regs>>(4*((reg+j)%nr)))&15
                    c[f"fmt{fmt}_reg{r:x}"]+=1
                    if fmt==0 and r==1:
                        c["rgb"]+=any(x[i]!=y[i] for i in (0,4,8))
                        c["alpha"]+=x[12]!=y[12]
                        c["unused"]+=any(x[i]!=y[i] for i in range(16) if i%4)
            if take==left_count: del paths[path]
            else: paths[path]=(fmt,nr,regs,(reg+take)%nr,left_count-take)
            pos=(end+15)&~15
            if p[end:pos]!=q[end:pos]: raise ValueError("changed register-list padding")
    if paths: raise ValueError("partial GIF transfer")
    return c


def color_aliases(x,y,mem,base):
    # Independent PSMCT32 inverse mapping of the CT32 destination. The same
    # physical words have different XY coordinates in PSMZ24.
    def word(u,v):
        dx=(u&1)|((u&6)<<1)|((u&8)<<3)|((u&16)<<4)|((u&32)<<5)
        dy=((v&1)<<1)|((v&6)<<3)|((v&8)<<4)|((v&16)<<5)
        return (u//64+8*(v//32))*2048+dx+dy
    changed=[]
    for page in range(224,336):
        at=mem+page*8192
        if x[at:at+8192]==y[at:at+8192]: continue
        if page!=331: raise ValueError(f"unexplained Z page {page}")
        for v in range(288,320):
            for u in range(192,256):
                dst=mem+4*(256*2048+word(u,v))
                if x[dst:dst+4]==y[dst:dst+4]: continue
                src=mem+4*(base*2048+word(u-128,v))
                if u>=254 or any(p[dst:dst+4]!=p[src:src+4] for p in (x,y)):
                    raise ValueError(f"unexplained word at {u},{v}")
                changed.append((u,v))
    return changed


def producer(left,right):
    a,b=[json.loads((p/"run.json").read_text()) for p in (left,right)]
    if (a["game"]!="toca3" or a.get("joint_vu") or not b.get("joint_vu") or window(a)!=window(b)
            or any(a[k]!=b[k] for k in ("route_id","observed","command"))
            or a["inputs"]["initial_state_sha256"]!=b["inputs"]["initial_state_sha256"]):
        raise ValueError("different World Tour captures")
    for root,meta in ((left,a),(right,b)):
        for name,digest in meta["stream"].items():
            if file_hash(root/name)!=digest: raise ValueError("invalid producer stream")
    first,end=window(a)
    planes=Counter()
    copies={} if first==6100 else None
    aliases={}
    with ExitStack() as stack:
        packets=packet_delta(*[maps(stack,p/"gs-packets.bin") for p in (left,right)],copies)
        if (not packets["rgb"] or packets["rgb"]!=packets["fmt0_reg1"]
                or set(k for k,v in packets.items() if v)!={"packets","path1","fmt0_reg1","rgb"}):
            raise ValueError("expected only PATH1 packed RGB changes")
        if copies is not None and list(copies)!=list(range(first-3,end+1)):
            raise ValueError("incomplete CT32 pass")
        x,y=[maps(stack,p/"gs-pictures.bin") for p in (left,right)]
        if not len(x)==len(y)==ROW*(end-first+4): raise ValueError("incomplete oracle")
        for at in range(0,len(x),ROW):
            f,seq,count=PICTURE.unpack_from(x,at)
            if (f,seq,count)!=PICTURE.unpack_from(y,at) or f!=first-3+at//ROW:
                raise ValueError("different primitive sequence")
            regs=at+PICTURE.size
            mem=regs+GS_BYTES
            planes["pictures"]+=1
            planes["named_gs"]+=register_bytes(x[regs:mem])!=register_bytes(y[regs:mem])
            for name,lo,hi in (("rgba0",0,112),("rgba1",112,224),("z24",224,336),("other",336,512)):
                i,j=mem+lo*8192,mem+hi*8192
                planes[name]+=x[i:j]!=y[i:j]
            planes["palette"]+=x[mem+VRAM:at+ROW]!=y[mem+VRAM:at+ROW]
            if copies is not None:
                cmd,base=copies[f]
                xy=color_aliases(x,y,mem,base)
                if xy:
                    aliases[f]=dict(command=cmd,source=base,words=len(xy),
                                    xy=[[min(t),max(t)] for t in zip(*xy)])
    if planes["named_gs"] or planes["palette"] or len(aliases)!=planes["z24"]:
        raise ValueError("unexplained register, palette or Z allocation differences")
    result=dict(original=left.name,corrected=right.name,first=first,end=end,packets=packets,
                pictures_with_differences=planes,color_passes=len(copies or {}),
                copied_words=sum(a["words"] for a in aliases.values()),page331=aliases)
    (right/"producer-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original",type=Path)
    parser.add_argument("corrected",type=Path)
    parser.add_argument("--stage",type=Path,help="Use two EFU JSON receipts instead of GS directories")
    args=parser.parse_args()
    if args.stage: differential(args.original,args.corrected,args.stage)
    else: producer(args.original,args.corrected)
