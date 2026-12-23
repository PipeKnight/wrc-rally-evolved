"""Join the CT32/Z16S offscreen target to the original TOCA physical maps."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess

import check_ordered_host as replay
import dtm_host as dtm
import osc_host as osc
from gs_series import inset_population,receipt
from ordered_clock_audit import HEADER,ROW,decode,inset_dispatch,read
from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_columns import CASES
from toca_lanes import STREAMS,PHONE,build_replays,rendered,replays


ARMS={"dtm":(26,53),"osc":(15,54)}


def instrument(work,marker="rig_render_field"):
    """Keep enough information to check address ranges without storing game geometry twice."""
    path=work/"gpu.cpp"
    anchor="    g_shape_params.push_back(param);"
    code=r"""
    if(b.zpsm==58){
        using U=std::uint32_t;
        if(job || g_split || lists.strips || g_tile!=8 || g_commands.back().strips) std::abort();
        const bool mip=mip_offset!=~0u;
        U count=b.setups.size()/kSetupWords;
        U sig=2166136261u;
        auto mix=[&](const auto& words){
            for(size_t j=0;j<words.size();++j) sig=(sig^words.data()[j])*16777619u;
        };
        mix(b.prims);
        mix(b.setups);
        if(mip) mix(b.mips);
        U shapes=0;
        for(U j=0;j<prims;++j) shapes|=b.prims.data()[j*kPrimWords+1];
        std::fprintf(stdout,"Z16S %u %llu %zu %u %u %u %u %u %u %u %u %u %u %d %d %d %d %zu",
            @MARKER@,(unsigned long long)g_serial,g_commands.size()-1,sig,prims,lists.tiles,lists.total,
            count,U(mip),snapshot,shapes,b.fpsm,b.fbw,b.minx,b.miny,b.maxx,b.maxy,g_batch_reads.size());
        for(const auto& r:g_batch_reads)
            std::fprintf(stdout," %llu %llu",(unsigned long long)r.lo,(unsigned long long)r.hi);
        for(U j=0;j<count;++j){
            const auto* s=b.setups.data()+j*kSetupWords;
            for(U k:{0,1,2,3,4,5,6,7,14,15,16,18,19,23,24,30,31,32,33,34,35,36,37,38,39})
                std::fprintf(stdout," %u",s[k]);
        }
        std::fputc('\n',stdout);
    }
"""
    path.write_text(once(path.read_text(),anchor,code.replace("@MARKER@",marker)+anchor))


def pack(work):
    log=work/"raster.log"
    packed=work/"raster.log.gz"
    with log.open("rb") as src,gzip.open(packed,"xb",compresslevel=3) as out:
        shutil.copyfileobj(src,out)
    with gzip.open(packed,"rb") as src:
        if hashlib.file_digest(src,"sha256").hexdigest()!=file_hash(log):
            raise ValueError("inset compression mismatch")
    log.unlink()


def capture(game,*,tag="inset",probe=instrument):
    if game in CASES:
        mode=CASES[game][0]
        name=f"{game}-{tag}-v1"
        binary=dtm.BUILD/name
        if binary.exists() or (dtm.BUILD/f"{name}-{mode}").exists():
            raise ValueError("use the archived steering probe")
        dtm.build(name,osc=game=="osc",diagnostic=probe)
        (dtm if game=="dtm" else osc).drive(binary,mode)
        pack(dtm.BUILD/f"{name}-{mode}")
        return
    wgpu,=[Path(s.split("=",1)[1]) for s in (dtm.BUILD/"CMakeCache.txt").read_text().splitlines()
           if s.startswith("PS2_WGPU_DIR:PATH=")]
    name=f"toca-{tag}-pgs-v1"
    if (dtm.BUILD/name).exists(): raise ValueError("use the archived replay probe")
    binary=replay.build(dtm.ENGINE,wgpu,dtm.BUILD,name=name,
                         diagnostic=lambda w:probe(w,"ordered_strip::marker()"))
    for first,ref in STREAMS.items():
        work=dtm.BUILD/f"{name}-{first}"
        work.mkdir()
        meta=json.loads((ref/"run.json").read_text())
        if any(file_hash(ref/k)!=v for k,v in meta["stream"].items()):
            raise ValueError("unverified TOCA capture")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(work),MESA_SHADER_CACHE_DIR=str(work),LP_NUM_THREADS="6",
                 ORDERED_LOCAL_CONTROL="1")
        with (work/"raster.log").open("xb") as out,(work/"host.log").open("xb") as log:
            subprocess.run([binary,"26" if first==8700 else "15",ref],cwd=work,env=env,
                           stdout=out,stderr=log,check=True)
        pack(work)


def source(game,first):
    mode,start,end,_,reference=CASES[game]
    if not first:
        work=dtm.BUILD/f"{game}-inset-v1-{mode}"
        (dtm if game=="dtm" else osc).producer(work,mode)
        path=reference/"raster.log"
        draws=[]
        for line in path.read_text().splitlines():
            if not line.startswith("[batch-map] "): continue
            f,s,i,n,t,e,_,mobile,key,fb,z,bp,zb,sig,marked,*words=map(int,line.split()[1:])
            if z!=58: continue
            if (mobile,fb,bp,zb,marked)!=(0,0,12288,12544,0): raise ValueError("changed inset target")
            draws.append((f,s,i,sig,n,t,e,key,any(words[6::11])))
    else:
        start,end=first-4,first+100
        ref=STREAMS[first]
        work=dtm.BUILD/f"toca-inset-pgs-v1-{first}"
        meta=json.loads((ref/"run.json").read_text())
        text=(work/"host.log").read_text()
        def oracle(s):
            return [r for r in s.splitlines() if r.startswith("[host-control] ")]
        prior=dtm.BUILD/"sweep" if game=="dtm" else osc.COLUMNS
        if (any(file_hash(ref/k)!=v for k,v in meta["stream"].items()) or
                receipt(text,"verify")!=receipt((ref/"runtime-waits.txt").read_text(),"record") or
                len(oracle(text))!=105 or oracle(text)!=oracle((prior/f"{first}-0.txt").read_text())):
            raise ValueError("different inset capture or output")
        path=dtm.BUILD/"feedback"/f"{ref.name}-{mode}-map.json"
        draws=[(*(r[k] for k in ("field","serial","index","signature","prims","tiles","entries")),None,
                any(int(m[0].split("/")[6],16) for m in r["materials"]))
               for r in json.loads(path.read_text())["batches"] if r["z"]==58]
    if {r[0] or start for r in draws}!=set(range(start,end)): raise ValueError("missing Z16S field")
    return work,path,draws


def rows(path):
    with gzip.open(path,"rt") as src:
        for line in src:
            tag,*words=line.split()
            if tag!="Z16S": raise ValueError("mixed journal")
            *header,reads=map(int,words[:18])
            count=header[7]
            tail=list(map(int,words[18:]))
            if not 0<count<=header[4] or len(tail)!=2*reads+25*count:
                raise ValueError("incomplete texture or setup journal")
            yield header,list(zip(tail[:2*reads:2],tail[1:2*reads:2],strict=True)),[
                tail[j:j+25] for j in range(2*reads,len(tail),25)]


def diagnostic(first,mode,records):
    ref=STREAMS[first]
    device=ref.parent/("gs-clock-20261221-"+PHONE[first])
    phone=read(device,json.loads((device/"run.json").read_text()),first,mode)
    path=dtm.BUILD/"lanes-v12"/f"{ref.name}-{mode}-clock.bin"
    raw=path.read_bytes()
    control=decode(raw,first,mode,period=1)
    keys=("field","serial","index","signature","prims","setups","path","table")
    selected={tuple(r[:6]) for r in records if first<=r[0]<first+8}
    ticks=Counter()
    for a,b in zip(control["draws"],phone["draws"],strict=True):
        if any(a[k]!=b[k] for k in keys): raise ValueError("changed physical raster")
        if tuple(a[k] for k in keys[:6]) in selected:
            if a["path"]!="fallback" or not a["table"]: raise ValueError("different source")
            ticks[a["field"]]+=b["ticks"]
    _,_,_,_,_,_,n,words,_=HEADER.unpack_from(raw)
    end=HEADER.size+n*ROW.size
    labels=bytearray(raw[HEADER.size:end])
    counts=Counter()
    prims=0
    for index,row in enumerate(ROW.iter_unpack(labels)):
        key=(*row[:3],row[10],row[8],row[9])
        if row[4]!=5 or key not in selected: continue
        selected.remove(key)
        counts[row[0]]+=1
        prims+=row[8]
        if row[7]!=6: raise ValueError("unmatched mip selector")
        struct.pack_into("<I",labels,index*ROW.size+28,10)
    if selected or list(ticks)!=list(range(first,first+8)) or counts.keys()!=ticks.keys():
        raise ValueError("missing CT32/Z16S batch")
    return dict(control=control["descriptors"],candidate=hashlib.sha256(labels+raw[end+8*words:]).hexdigest(),
                counts=list(counts.values()),prims=prims,ms=sum(ticks.values())*phone["tick"]/8e6,
                phone=file_hash(device/"ordered-clock.bin"),host=file_hash(path))


def census(game,first=None):
    work,path,draws=source(game,first)
    stats=Counter()
    materials=Counter()
    records=[]
    log=work/"raster.log.gz"
    for draw,(h,ranges,states) in zip(draws,rows(log),strict=True):
        f,s,i,sig,n,t,e,count,mip,snapshot,shapes,fb,bw,x1,y1,x2,y2=h
        if (tuple(h[:7])!=draw[:7] or draw[7] not in (None,mip) or bool(shapes)!=draw[8] or fb):
            raise ValueError("different Z16S geometry")
        # Skip the initial ALWAYS blend and every sprite or mixed batch.
        if shapes or any((a[7]>>8)&3==1 for a in states): continue
        if ((bw,mip,snapshot)!=(2,1,0) or not (0<=x1<=x2<128 and 0<=y1<=y2<128) or
                not ranges or any(not 0<=a<b<=4194304 or a<12672*256 and b>12288*256 for a,b in ranges)):
            raise ValueError("unbounded inset target or aliased texture")
        decoded=0
        for a,b,c,d,mask,z,fmt,m,tex,size,clut,u,v,limit,dec,*table in states:
            if ((b,c,d,z,fmt,limit)!=(12288,2,0,12544,58,65535) or
                    table!=[3145728,2,0,86,0xffffffff,3211264,2,16384,614,65535] or
                    (a,m&0xffffff,mask) not in ((0x6b03,0x344206,0),(0x6b03,0x44206,0),
                    (0x6b43,0x44206,0),(0x6b0b,0x44206,0),(0x4b0b,0x44206,0xff000000)) or
                    m>>28 or tex not in (19,20) or clut):
                raise ValueError("unsupported CT32/Z16S material")
            for wrap,shift,bits in (((m>>24)&3,size&255,u),((m>>26)&3,size>>8,v)):
                lo,hi=bits&1023,bits>>16
                if shift>10 or wrap==2 and lo>hi or wrap==3 and (lo|hi)>=max(1<<shift,hi+1):
                    raise ValueError("unbounded mip footprint")
            materials[f"{a:x}/{m&0xffffff:x}/{mask:x}/{tex}"]+=1
            decoded+=dec!=0xffffffff
        stats.update(batches=1,prims=n,entries=e,tiles=t,setups=count,decoded=decoded)
        records.append([f,s,i,sig,n,count])
    result=dict(draws=records,coverage=stats,materials=materials,skipped=len(draws)-len(records),
                source=file_hash(path),journal=file_hash(log),host=file_hash(work/"host.log"))
    if first: result["clock"]=diagnostic(first,CASES[game][0],records)
    save_audit(work/"inset-v1.json",result)
    print(game,first,stats,result["skipped"],result.get("clock"),flush=True)
    coverage={key:value for key,value in stats.items() if key!="decoded"}
    if coverage!=inset_population(first or ("toca2" if game=="dtm" else "toca3")):
        raise ValueError("different CT32/Z16S census")
    return dict(result,coverage=coverage)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=(*CASES,"pgs"))
    action=parser.add_mutually_exclusive_group()
    action.add_argument("--capture",action="store_true")
    action.add_argument("--build",action="store_true")
    action.add_argument("--audit",action="store_true")
    args=parser.parse_args()
    os.umask(0o077)
    if args.capture: capture(args.game)
    if args.build or args.audit:
        config=dict(tag="inset",suite=13,arms=ARMS,census_fn=census)
        if args.game=="pgs":
            if args.build: build_replays(name="inset-v13",arms=ARMS)
            replays(**config,dispatch=inset_dispatch)
        else:
            if args.build:
                binary=dtm.BUILD/f"{args.game}-real-v13"
                if binary.exists() or any(dtm.BUILD.glob(binary.name+"-*")):
                    raise ValueError("audit the existing steering receipts")
                dtm.build(binary.name,osc=args.game=="osc",render=True)
                for mode in reversed(ARMS[args.game]):
                    (dtm if args.game=="dtm" else osc).drive(binary,mode,render=True)
            rendered(args.game,**config)
        raise SystemExit
    if args.game=="pgs":
        for first in STREAMS: census("dtm" if first==8700 else "osc",first)
    else: census(args.game)
