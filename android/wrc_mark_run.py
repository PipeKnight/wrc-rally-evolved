"""Attribute direct scene writes and counterfactual scanout changes to measured WRC chains."""
import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import struct
import time
import zlib

from armsx2_run import connection,control
from gs_audit import maps,messages,PICTURE,ROW,GS_BYTES
from gs_series import run
from pilot_manifest import file_hash
from verify_install import check
from wrc_lineage import audit,decode
from wrc_series import equivalent
from wrc_stage import directory,UNSEEN


HEADER=struct.Struct("<8I")
PACKET=struct.Struct("<4I")
DISPLAY=(0x8063,1,0x51000,0x51000,0x1ff9ff0204b2c4,0x1ff9ff0204a2c4)
PLANE=512*512*4
STRIDE=HEADER.size+PLANE+320*8192


def material(draw):
    _,_,_,_,_,_,prim,mode,ac,test,alpha,frame,zbuf,tex,tex1,clamp,pabe,scan,fba=draw
    attr=prim if ac&1 else (prim&7)|(mode&~7)
    if frame&0xffffffff!=0x80040 or zbuf&0xffffffff!=0x300000c0: return None
    # This is a material family, not a texture ID or a claim about its subject.
    return (attr,test,alpha if attr&64 else 0,frame>>32,zbuf>>32,
            (tex>>20)&63 if attr&16 else -1,tex1&0x1fd if attr&16 else 0,clamp&15,pabe,scan,fba)


def plan(t,gif,stream,first,classes=None):
    """Whole-packet classes only. Reject mixed materials and off-screen targets."""
    end=first+8
    draws=Counter()
    states={}
    for row in t["draws"]:
        if not first<=row[0]<end: continue
        packet=t["tags"].get(row[1])[1]
        draws[packet]+=row[4]
        state=material(row)
        if states.setdefault(packet,state)!=state: states[packet]=None
    totals=Counter()
    rows=[]
    counts=Counter()
    sizes=Counter()
    entries=iter((i,r) for i,r in enumerate(t["received"],1) if first<=r[0]<end)
    for f,k,x,y,p in messages(stream):
        if not first<=f<end: continue
        if k==6:
            if struct.unpack("<6Q",p)!=DISPLAY: raise ValueError("unexpected WRC TV registers")
            totals["pictures"]+=1
        if k!=1 or x!=1: continue
        i,r=next(entries)
        if r[:2]!=(f,y) or gif[r[2]:r[2]+16*y]!=p: raise ValueError(f"{i}: different PGS1 bytes")
        key=None
        if states.get(i):
            call=t["programs"].get(t["kicks"].get(i)[1])
            parent=t["programs"].get(call[1])
            key=(*parent[3:5],*call[3:5],*states[i])
            counts[key]+=draws[i]
            sizes[key]+=len(p)
        rows.append((f,y,draws[i],key))
        totals.update(packets=1,draws=draws[i],unclassified=draws[i] if key is None else 0)
    if next(entries,None) or totals["pictures"]!=8 or not counts: raise ValueError("incomplete sample")
    if classes is None:
        # Reserve one slot per suggested family, if it is actually present.
        order=[key for key,n in sizes.most_common()]
        classes=[]
        for pc in (0x1810,0x1540,0x1618,0x16a8):
            candidate=next((k for k in order if k[0]==pc and k not in classes),None)
            if candidate: classes.append(candidate)
        classes.extend(k for k in order if k not in classes)
        classes=classes[:8]
    if not 1<=len(classes)<=8 or len(set(classes))!=len(classes): raise ValueError("invalid categories")
    lookup={k:1<<i for i,k in enumerate(classes)}
    info=[dict(key=k,bit=bit,draws=counts[k],bytes=sizes[k]) for k,bit in lookup.items()]
    totals["classified"]=sum(v["draws"] for v in info)
    if not totals["classified"]: raise ValueError("no previously classified draws")
    body=b"".join(PACKET.pack(f,y,n,lookup.get(key,0)) for f,y,n,key in rows)
    return body,info,totals


def scanout_order():
    # 512x510 visible PAL pixels. In PSMCT16S the high horizontal bit
    # chooses a block in the second half of a page, x bit 3 selects a halfword.
    for y in range(510):
        by=((y&8)>>3)|((y&16)>>1)|((y&32)>>3)
        row=(y>>6)*8*4096+by*128+((y>>1)&3)*32+((y&1)<<2)
        for x in range(512):
            bx=((x&16)>>3)|((x&32)>>1)
            yield row+(x>>6)*4096+bx*128+((x&1)<<1)+((x&6)<<2)+((x>>3)&1)


def png(file,rgb):
    def chunk(t,data):
        return struct.pack(">I",len(data))+t+data+struct.pack(">I",zlib.crc32(t+data))
    if len(rgb)!=512*510*3: raise ValueError("unexpected scanout size")
    raw=b"".join(b"\0"+rgb[i:i+1536] for i in range(0,len(rgb),1536))
    file.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",512,510,8,2,0,0,0))+
                     chunk(b"IDAT",zlib.compress(raw))+chunk(b"IEND",b""))


def visible(original,changed,order,file=None):
    # The scene may be resampled or blended into the final display. Removing
    # one family also changes occlusion. Measure its net effect in RGB only.
    a=memoryview(original)[:PLANE//2].cast("H")
    b=memoryview(changed)[:PLANE//2].cast("H")
    overlay=original!=changed
    count=peak=over16=0
    rgb=bytearray()
    for i in order:
        x,y=a[i]&32767,b[i]&32767
        if x!=y:
            delta=8*max(abs((x>>s&31)-(y>>s&31)) for s in (0,5,10))
            peak=max(peak,delta)
            over16+=delta>16
            count+=1
        if file:
            color=((x&31)<<3,(x>>2)&248,(x>>7)&248)
            if x!=y: color=(255,color[1]//4,color[2]//4)
            elif overlay: color=tuple(c//2 for c in color)
            rgb.extend(color)
    if file: png(file,rgb)
    def delta_words(offset):
        return sum(x!=y for x,y in zip(memoryview(original)[offset:offset+PLANE].cast("I"),
                                       memoryview(changed)[offset:offset+PLANE].cast("I"),strict=True))
    return dict(rgb=count,over16=over16,peak=peak,scene_rgba=delta_words(PLANE//2),
                scene_z=delta_words(3*PLANE//2))


def planes(raw,mask):
    hist=Counter(memoryview(raw).cast("I"))
    out={1<<i:Counter() for i in range(8) if mask>>i&1}
    for word,n in hist.items():
        cover,color,z,rgb=word.to_bytes(4,"little")
        if cover&~mask or (color|z)&~cover or rgb&~color:
            raise ValueError("writes without coverage, dropped or unknown class")
        for bit,stats in out.items():
            if cover&bit:
                stats.update(cover=n,color=n*bool(color&bit),z=n*bool(z&bit),rgb=n*bool(rgb&bit))
    return out


def inspect(raw,oracle,summary,first,arm,drop,info,totals,out,order,original=None):
    if len(raw)!=8*STRIDE: raise ValueError("short marker target")
    results=[]
    last=[0]*4
    for j in range(8):
        start=j*STRIDE
        h=HEADER.unpack_from(raw,start)
        f=first+j
        if (h[:4]!=(0x314d5257,f,arm,drop) or any(x<y for x,y in zip(h[4:],last)) or
                h[6]+h[7]>h[5] or (original and h[4:]!=HEADER.unpack_from(original,start)[4:])):
            raise ValueError("inconsistent marker counters")
        last=h[4:]
        pos=(f-summary["from"])*ROW
        if PICTURE.unpack_from(oracle,pos)[0]!=f+1: raise ValueError("incorrect picture index")
        pos+=PICTURE.size+GS_BYTES
        ref=oracle[pos:pos+320*8192]
        start+=HEADER.size
        markers=raw[start:start+PLANE]
        actual=raw[start+PLANE:start+PLANE+320*8192]
        if arm!=2 and actual!=ref: raise ValueError("unmodified scene changed")
        if arm==1 and markers!=original[start:start+PLANE]: raise ValueError("reset perturbed coverage")
        row=dict(marker=f,planes=planes(markers,sum(v["bit"] for v in info if v["draws"])&~drop))
        if arm==2 or (arm==0 and not j):
            file=out/f"scanout-{f+1}-omit-{drop}.png" if j in (0,7) else None
            row["difference"]=visible(ref,actual,order,file)
        results.append(row)
    if last[:2]!=(totals["packets"],totals["draws"]) or sum(last[2:])!=totals["classified"] or not last[2]:
        raise ValueError("marker coverage does not match the trace")
    return results,last


def series(args):
    path=args.trace.resolve()
    ref=args.capture.resolve()
    root=ref.parent
    meta,summary,verified=control(ref)
    first={14300:14320,14460:14460,UNSEEN:UNSEEN}[summary["first"]]
    unseen=first==UNSEEN
    if meta["game"]!="wrc" or path.parent!=root or (first!=14320)!=(args.classes is not None):
        raise ValueError("freeze the first window classifier before running the second")
    lineage=json.loads((path/"lineage.json").read_text())
    trace=json.loads((path/"run.json").read_text())
    if trace["matrix"]["mode"]!=7 or trace["route_id"]!=meta["route_id"] or any(
            trace["inputs"][k]!=meta["inputs"][k] for k in ("initial_state_sha256","staged_archives_sha256")):
        raise ValueError("different live trace or checkpoint")
    for name,value in trace["wrc_trace"].items():
        if file_hash(path/name)!=value: raise ValueError("journal changed")
    classes=None
    if args.classes:
        matched=json.loads((args.classes/"series.json").read_text())
        if matched["first"]!=14320 or not matched.get("complete") or args.classes.resolve().parent!=root:
            raise ValueError("unverified first window")
        if unseen:
            training=json.loads((root/matched["trace"]/"lineage-both.json").read_text())
            if (matched["signature"]!=training["semantic_sha256"] or path!=ref
                    or training["oracles"]["14320"]!=matched["capture"] or "14460" not in training["oracles"]):
                raise ValueError("use frozen classes verified on both original windows")
            verified_trace=audit(path,ref)
        else:
            if matched["trace"]!=path.name or matched["signature"]!=lineage["semantic_sha256"]:
                raise ValueError("different first-window trace")
            verified_trace=audit(path,root/matched["capture"],ref)
        if lineage["semantic_sha256"]!=verified_trace["semantic_sha256"]:
            raise ValueError("second-window journal differs from first-window classifier")
        classes=[tuple(c["key"]) for c in matched["classes"]]
    adb=connection(args)
    base="/sdcard/Android/data/org.pipeknight.wrc.pilot/files/"+("wrc-14460/" if first==14460 else "")
    if unseen: base+=directory(int(meta["command"][meta["command"].index("ss1View")+1]))
    for name,value in meta["stream"].items():
        if file_hash(ref/name)!=value or adb("shell","sha256sum",base+name).split()[0]!=value:
            raise ValueError("different PGS1 data: "+name)
    with ExitStack() as stack:
        gif=maps(stack,path/"wrc-path1.bin")
        stats,t=decode(maps(stack,path/"wrc-lineage.bin"),(path/"runtime-waits.txt").read_text(),gif,unseen=unseen)
        if stats!=lineage["receipt"]: raise ValueError("different trace receipt")
        body,info,totals=plan(t,gif,maps(stack,ref/"gs-packets.bin"),first,classes)
    for v in info: print(v,flush=True)
    order=list(scanout_order())
    if len(set(order))!=512*510 or min(order)<0 or max(order)>=512*512: raise ValueError("bad TV layout")
    apk=root/("wrc-view-marks.apk" if unseen else "wrc-marks.apk")
    out=root/time.strftime("wrc-marks-%Y%m%d-%H%M%S")
    out.mkdir()
    state=dict(first=first,trace=path.name,signature=lineage["semantic_sha256"],capture=ref.name,verified=verified,
               apk=file_hash(apk),classes=info,totals=totals,plan=hashlib.sha256(body).hexdigest(),arms=[])
    if args.classes: state["frozen_from"]=args.classes.name
    print(out,state["apk"],totals,flush=True)
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    original=baseline=None
    try:
        if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
        with ExitStack() as stack:
            oracle=maps(stack,ref/"gs-pictures.bin")
            for arm,drop in [(0,0),(1,0),*((2,c["bit"]) for c in info if c["draws"])]:
                planfile=out/"wrc-mark-plan.bin"
                planfile.write_bytes(HEADER.pack(0x31524b4d,1,first,first+8,arm,drop,totals["packets"],0)+body)
                adb("push",planfile,base+planfile.name)
                if adb("shell","sha256sum",base+planfile.name).split()[0]!=file_hash(planfile):
                    raise ValueError("different classifier on phone")
                folder,m=run(adb,root,"wrc",apk,ref,"verify",summary,matrix=3,marker=("verify","restore","omit")[arm])
                if baseline is None: baseline=m["matrix"]
                if (m["apk"]!=state["apk"] or m["observed"]["driver"]!=meta["observed"]["driver"]
                        or not equivalent(baseline,m["matrix"])):
                    raise ValueError("different commands, GPU or build")
                name="wrc-marks.bin"
                adb("pull",base+name,folder/name)
                digest=file_hash(folder/name)
                if adb("shell","sha256sum",base+name).split()[0]!=digest: raise ValueError("marker transfer")
                raw=(folder/name).read_bytes()
                rows,last=inspect(raw,oracle,summary,first,arm,drop,info,totals,out,order,original)
                if not arm: original=raw
                tag,=[s for s in (folder/"gs-replay.txt").read_text().splitlines() if s.startswith("[wrc-marks] ")]
                if tag!=(f"[wrc-marks] first={first} end={first+8} arm={arm} drop={drop} packets={last[0]} "
                         f"draws={last[1]} selected={last[2]} other={last[3]} invalid=0"):
                    raise ValueError("different marker receipt")
                archive=folder/(name+".zlib")
                archive.write_bytes(zlib.compress(raw,1))
                if hashlib.sha256(zlib.decompress(archive.read_bytes())).hexdigest()!=digest:
                    raise ValueError("unverified archive")
                (folder/name).unlink()
                state["arms"].append(dict(name=folder.name,arm=arm,drop=drop,counts=last,sha256=digest,rows=rows))
                save()
                print("arm",arm,"omit",drop,"first",rows[0],"last",rows[-1],flush=True)
        state["complete"]=True
        save()
    finally:
        check(adb,"wrc",True)
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("trace",type=Path)
    parser.add_argument("--classes",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    series(parser.parse_args())
