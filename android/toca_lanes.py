"""Reconstruct the physical high-byte writes of both TOCA games from COL1."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
from functools import lru_cache
import hashlib
import json
import os
import struct

import check_ordered_host as replay
from dtm_check import pictures
import dtm_host as dtm
import osc_host as osc
from gs_series import lane_population,ordered_receipt,palette_coverage,receipt
from ordered_clock_audit import HEADER,ROW,decode,lane_dispatch,read,verify
from ordered_live import sweep_steering
from pilot_manifest import file_hash
from rig_report import save_audit
from toca_columns import CASES,bits,capture,columns,replay_capture


STREAMS={8700:dtm.ROOT/"run-20261221-034607",**osc.STREAMS}
PHONE={8700:"105839",5480:"134052",6100:"134257"}
WORK=dtm.BUILD/"lanes-v12"
REPLAY=WORK/"lanes-v12"
ARMS={"dtm":(26,51),"osc":(15,52)}


@lru_cache(None)
def tile_words(boxes):
    head=[]
    ids=[]
    for i,(x,y,h) in enumerate(boxes):
        for row in range(y//8,(y+h)//8):
            head.extend(((row<<16)+x//8,len(ids)))
            ids.append(i)
    if len(set(head[::2]))!=len(ids): raise ValueError("two shapes own the same CT16 word")
    return (*head,0,len(ids),*(a+(b<<16) for a,b in zip(ids[::2],ids[1::2],strict=True)))


def geometry(dt,p,s,table):
    """Derive the two rectangles and the source page for each strip in issue order."""
    split=dt and len(p)==64
    depth=len(p)>=32
    width=len(p)//4
    height=(512 if dt else 896) if depth else (640 if dt else 448)
    x0=p[0][2]&65535
    y0=0 if depth else (320 if dt else 384)
    z=8192 if dt else 7168
    fb=s[0][1]
    if (len(s)!=1+split or fb-(0 if depth else 256) not in (0,z//2) or
            (depth and (len(p)!=(64 if dt else 32) or x0!=8)) or
            not depth and (width not in (5,6,7) or x0%64!=8 or x0//64+width>8)):
        raise ValueError("unexpected CT16 page footprint")
    for j,a in enumerate(s):
        tb=(z+2048*(split and not j)) if depth else 12544
        if (a[:7]!=(0x2a32 if depth else 0x2a3a,fb,8,2,0x3fff,z,49) or
                a[7] not in ((0x144100,0x148100) if depth else (0x188200,)) or
                a[10:21]!=(511<<16,(1023 if dt else 895)<<16,tb,8,50 if depth else 2,0xa09,0,0,0,0,
                           0x8000 if depth else 0x802d if dt else 0x802e) or
                a[23:]!=(0xffffff,0xffffffff,tb*256,8,12288 if depth else 4096,0x266,65535,
                         fb*256,8,4096,0x266,65535,z*256,8,2048,86,0xffffff)):
            raise ValueError("different CT16 mask, alpha, Z test or address table")
    boxes=[]
    for j,r in enumerate(p):
        x=x0+(j%32)*16
        y=512 if split and j<32 else y0
        u=(x-8)*16+8
        v=y0*16+8
        if (r[:8]!=(j//32,1,x+(y<<16),x+7+((y+height-1)<<16),bits(x),bits(y),bits(8),bits(height)) or
                r[15:21]!=(bits(u),bits(v),bits(1),bits(u+128),bits(v+height*16),bits(1)) or
                r[24]!=(0 if depth else 0xffffffff)):
            raise ValueError("different high lane, depth or nearest source")
        boxes.append((x,y,height))
    if table!=tile_words(tuple(boxes)): raise ValueError("different CT16 tile order or coverage")
    return "depth" if depth else "blend"


def clock(first,mode,records):
    ref=STREAMS[first]
    timed=ref.parent/("gs-clock-20261221-"+PHONE[first])
    phone=read(timed,json.loads((timed/"run.json").read_text()),first,mode)
    source=dtm.BUILD/"sweep" if first==8700 else osc.COLUMNS
    path=source/f"{ref.name}-{mode}-clock.bin"
    raw=path.read_bytes()
    host=decode(raw,first,mode,period=1)
    keys=("field","serial","index","signature","prims","setups","path","table")
    if any(any(a[k]!=b[k] for k in keys) for a,b in zip(phone["draws"],host["draws"],strict=True)):
        raise ValueError("different Adreno and Mesa raster labels")
    selected={tuple(r[:5]):r[-1] for r in records if first<=r[0]<first+8}
    if len(selected)!=16: raise ValueError("missing primary or secondary CT16 draw")
    ticks=Counter()
    for d in phone["draws"]:
        key=tuple(d[k] for k in keys[:5])
        if key in selected:
            if d["path"]!="fallback" or d["table"]: raise ValueError("unexpected source shader")
            ticks[selected[key]]+=d["ticks"]
    _,_,_,_,_,_,n,words,_=HEADER.unpack_from(raw)
    end=HEADER.size+n*ROW.size
    labels=bytearray(raw[HEADER.size:end])
    for index,row in enumerate(ROW.iter_unpack(labels)):
        if row[4]!=5 or (*row[:3],row[10],row[8]) not in selected: continue
        selected.pop((*row[:3],row[10],row[8]))
        if row[7]: raise ValueError("unexpected original selector")
        struct.pack_into("<I",labels,index*ROW.size+28,8)
    if selected: raise ValueError("unmatched CT16 draw")
    return dict(control=host["descriptors"],candidate=hashlib.sha256(labels+raw[end+8*words:]).hexdigest(),
                ms={k:v*phone["tick"]/8e6 for k,v in ticks.items()},phone=file_hash(timed/"ordered-clock.bin"),
                host=file_hash(path))


def audit(game,first=None):
    mode,start,end,_,source=CASES[game]
    if first is None:
        work=dtm.BUILD/f"{game}-lanes-v1-{mode}"
        (dtm if game=="dtm" else osc).producer(work,mode)
        path=source/"raster.log"
        draws=[]
        for line in path.read_text().splitlines():
            if not line.startswith("[batch-map] "): continue
            f,serial,i,n,t,e,longest,mobile,key,fb,z,bp,zb,sig,marked,*_=map(int,line.split()[1:])
            if fb!=2: continue
            if (longest,mobile,key,z,marked)!=(1,0,0,49,0): raise ValueError("changed original raster")
            draws.append((f,serial,i,sig,n,t,e,bp,zb))
    else:
        start,end=first-4,first+100
        work=dtm.BUILD/f"toca-lanes-pgs-v1-{first}"
        path=dtm.BUILD/"feedback"/f"{STREAMS[first].name}-{mode}-map.json"
        draws=[tuple(r[k] for k in ("field","serial","index","signature","prims","tiles","entries","fbp","zbp"))
               for r in json.loads(path.read_text())["batches"] if r["fb"]==2]
    counts=Counter()
    records=[]
    for draw,(h,sig,p,s,table) in zip(draws,columns(work/"columns.gz",lanes=True),strict=True):
        _,f,serial,i,n,ns,t,e,m,key,snap,lo,hi,stride,run,bw=h
        if (draw!=(f,serial,i,sig,n,t,e,s[0][1],s[0][5]) or (m,key,bw)!=(0,0,8) or
                bool(snap)!=(n in (4,8))):
            raise ValueError("different CT16 physical record")
        if snap: continue
        if any((lo,hi,stride,run)): raise ValueError("unexpected snapshot ranges")
        kind=geometry(game=="dtm",p,s,table)
        counts.update(batches=1,prims=n,blocks=t,**{kind:n})
        records.append([f,serial,i,sig,n,kind])
    if [(r[0] or start,r[-1]) for r in records]!=[(f,k) for f in range(start,end) for k in ("blend","depth")]:
        raise ValueError("incomplete or reordered CT16 passes")
    result=dict(draws=records,coverage=counts,skipped=len(draws)-len(records),source=file_hash(path),
                hashes={p.name:file_hash(p) for p in (work/"columns.gz",work/"host.log")})
    if counts!=lane_population(first or ("toca2" if game=="dtm" else "toca3")):
        raise ValueError("different CT16 lane population")
    if first: result["clock"]=clock(first,mode,records)
    save_audit(work/"lanes-v1.json",result)
    print(game,first,counts,result["skipped"],result.get("clock"))
    return result


def replays(*,tag="lanes",suite=12,arms=ARMS,census_fn=audit,dispatch=lane_dispatch):
    """Audit the independent TOCA substitution census against both controls."""
    work=dtm.BUILD/f"{tag}-v{suite}"
    binary=work/work.name
    files=[binary]
    tests={}
    for mode in (0,4,26,15,arms["dtm"][1],arms["osc"][1]):
        path=work/f"micro-{mode}.txt"
        files.append(path)
        tests[mode]=ordered_receipt(path.read_text(),mode,suite=suite)
    palette_coverage(tests)
    windows={}
    for first,ref in STREAMS.items():
        dt=first==8700
        game="dtm" if dt else "osc"
        census=census_fn(game,first)
        control,trial=arms[game]
        source=dtm.BUILD/"sweep" if dt else osc.COLUMNS
        stream=json.loads((ref/"run.json").read_text())["stream"]
        expected=receipt((ref/"runtime-waits.txt").read_text(),"record")
        if expected["first"]!=first or any(file_hash(ref/k)!=v for k,v in stream.items()):
            raise ValueError("changed PGS1 input")
        def oracle(log):
            return [r for r in log.splitlines() if r.startswith("[host-control] ")]
        base=source/f"{first}-0.txt"
        old=source/f"{first}-{control}.txt"
        files.extend((base,old))
        images=oracle(base.read_text())
        coverage={}
        clocks={}
        for mode in (0,control,trial):
            path=work/f"{first}-{mode}.txt"
            journal=replay.clock_file(binary,ref,mode,first,first)
            files.extend((path,journal))
            log=path.read_text()
            if ("llvmpipe" not in log or receipt(log,"verify")!=expected or oracle(log)!=images or
                    len(images)!=105 or images[-1].split()[1]!="/gs-end.bin"):
                raise ValueError(f"{first}/{mode}: changed Mesa replay or closing state")
            coverage[mode]=ordered_receipt(log,mode)
            clocks[mode]=verify(journal.read_bytes(),log,coverage[mode],first,mode,period=1)
        palette_coverage(coverage)
        change=dispatch(clocks,first)
        if (coverage[control]!=ordered_receipt(old.read_text(),control) or
                coverage[trial][tag]!=census["coverage"] or
                clocks[control]["descriptors"]!=census["clock"]["control"] or
                change["descriptors"]!=census["clock"]["candidate"]):
            raise ValueError(f"changed {tag} control, selector or physical dispatch")
        windows[first]=dict(stream=stream,coverage=coverage[trial],workload=change["workload"],
                            descriptors=change["descriptors"],pictures=len(images)-1)
        print(first,change["matched"]["fallback -> "+tag]["commands"],change["descriptors"])
    save_audit(work/f"replay-v{suite}.json",dict(micro=tests,windows=windows,
                hashes={str(p.relative_to(dtm.BUILD)):file_hash(p) for p in files}))


def rendered(game,*,tag="lanes",suite=12,arms=ARMS,census_fn=audit):
    dt=game=="dtm"
    control,trial=arms[game]
    census=census_fn(game)
    start,end=CASES[game][1:3]
    binary=dtm.BUILD/f"{game}-real-v{suite}"
    prior=dtm.BUILD/("dtm-real-v7.json" if dt else "osc-real-v8.json")
    old=json.loads(prior.read_text())["runs"]
    path=dtm.BUILD/f"{prior.stem}-0/pictures.txt"
    if file_hash(path)!=old["0"]["hashes"]["pictures.txt"]: raise ValueError("different steering oracle")
    oracle=pictures(path,checkpoint=start,limit=end)
    runs={}
    for mode in (control,trial):
        work=dtm.BUILD/f"{binary.name}-{mode}"
        if dt:
            coverage,rows,audio,wire,_=dtm.producer(work,mode)
            sweep_steering(coverage,[int(r[5]) for r in rows])
            entry=dict(frames=audio[-1][1],active=audio[-1][2],sio2=len(wire),coverage=coverage,
                       hashes={k:file_hash(work/k) for k in (*old["0"]["hashes"],"rig-gif.bin")})
        else:
            entry=osc.producer(work,mode)
        path=work/"pictures.txt"
        if (pictures(path,checkpoint=start,limit=end)!=oracle or
                entry["hashes"]["spu2.txt"]!=old["0"]["hashes"]["spu2.txt"] or
                mode==control and entry["coverage"]!=old[str(control)]["coverage"] or
                mode==trial and entry["coverage"][tag]!=census["coverage"]):
            raise ValueError("different steering result, mixer or work")
        entry["hashes"][path.name]=file_hash(path)
        runs[mode]=entry
        print(game,mode,len(oracle[0]),file_hash(path),oracle[1])
    palette_coverage({k:v["coverage"] for k,v in runs.items()})
    save_audit(binary.with_suffix(".json"),dict(binary=file_hash(binary),reference=file_hash(prior),
               runs=runs,pictures=len(oracle[0]),closing=oracle[1]))


def build_replays(*,name="lanes-v12",arms=ARMS):
    work=dtm.BUILD/name
    work.mkdir()
    binary=work/name
    wgpu,=[dtm.Path(s.split("=",1)[1]) for s in (dtm.BUILD/"CMakeCache.txt").read_text().splitlines()
           if s.startswith("PS2_WGPU_DIR:PATH=")]
    replay.build(dtm.ENGINE,wgpu,dtm.BUILD,name=str(binary.relative_to(dtm.BUILD)))
    def save(mode,text,coverage):
        with (work/f"{tag}-{mode}.txt").open("x") as out: out.write(text)
    for tag in ("micro",*STREAMS):
        modes=[0,4,26,15,arms["dtm"][1],arms["osc"][1]] if tag=="micro" else [0,*arms["dtm" if tag==8700 else "osc"]]
        with (work/f"driver-{tag}.txt").open("x") as out,redirect_stdout(out):
            replay.test(binary,modes,STREAMS.get(tag),local=tag!="micro",clock=tag!="micro",inspect=save)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--capture",action="store_true")
    mode.add_argument("--build-replays",action="store_true")
    mode.add_argument("--audit-replays",action="store_true")
    mode.add_argument("--render",choices=CASES)
    mode.add_argument("--audit-render",choices=CASES)
    args=parser.parse_args()
    os.umask(0o077)
    if args.build_replays or args.audit_replays:
        if args.build_replays: build_replays()
        replays()
        raise SystemExit
    if game:=args.render or args.audit_render:
        if args.render:
            binary=dtm.BUILD/f"{game}-real-v12"
            if binary.exists() or any(dtm.BUILD.glob(binary.name+"-*")):
                raise ValueError("audit the existing steering receipts")
            dtm.build(binary.name,osc=game=="osc",render=True)
            for m in reversed(ARMS[game]):
                (dtm if game=="dtm" else osc).drive(binary,m,render=True)
        rendered(game)
        raise SystemExit
    if args.capture:
        for game in CASES: capture(game,lanes=True)
        replay_capture(lanes=True)
    for first in STREAMS: audit("dtm" if first==8700 else "osc",first)
    for game in CASES: audit(game)
