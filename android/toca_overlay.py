"""Identify full-surface T8H sprites and their position in the original tile lists."""
import argparse
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import subprocess

import check_ordered_host as replay
import dtm_host as dtm
import osc_host as osc
from gs_series import overlay_population,receipt
from ordered_clock_audit import overlay_dispatch
from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_columns import CASES,bits
from toca_inset import diagnostic,pack
from toca_lanes import STREAMS,build_replays,rendered,replays


ARMS={"dtm":(26,55),"osc":(15,56)}


def instrument(work,marker="rig_render_field"):
    path=work/"gpu.cpp"
    anchor="    g_shape_params.push_back(param);"
    code=r"""
    if(b.fpsm==0 && b.zpsm==49){
        using U=std::uint32_t;
        const U count=b.setups.size()/kSetupWords;
        const bool mip=mip_offset!=~0u;
        for(U j=0;j<count;++j){
            const auto* s=b.setups.data()+j*kSetupWords;
            if(s[14]!=27) continue;
            static_assert(kSetupWords==40 && kPrimWords==28 && kMipWords==8);
            if(job || g_split || lists.strips || g_tile!=8 || lists.table!=2*(lists.tiles+1)) std::abort();
            const auto* tile=g_arena.data()+tile_offset;
            const auto* ids=tile+lists.table;
            U signature=2166136261u;
            auto mix=[&](const auto& words){
                for(size_t k=0;k<words.size();++k) signature=(signature^words.data()[k])*16777619u;
            };
            mix(b.prims);
            mix(b.setups);
            if(mip) mix(b.mips);
            std::fprintf(stdout,"T8H %u %llu %zu %u %u %u %u %u %u %u %u %u %u %u %u %u",
                @MARKER@,(unsigned long long)g_serial,g_commands.size()-1,signature,prims,lists.tiles,lists.total,
                count,j,U(g_commands.back().strips),U(g_commands.back().mip),snapshot,U(mip),
                mip?b.mips[j*kMipWords]:0u,kCachedWords+kDecodedWords,U(g_material!=nullptr));
            U single=0,first=0,last=0,any=0,duplicates=0,covered=0;
            for(U k=0;k<lists.tiles;++k){
                const U start=tile[2*k+1],end=tile[2*k+3];
                U hits=0;
                for(U h=start;h<end;++h){
                    const U idx=(ids[h/2]>>((h&1)*16))&65535;
                    if(idx>=prims) std::abort();
                    const auto* p=b.prims.data()+idx*kPrimWords;
                    if(p[0]!=j) continue;
                    ++hits;
                    const U xy=tile[2*k]*8;
                    covered+=((xy-p[2])|(p[3]-(xy+0x70007u)))>>15&1u ? 0u :
                        U((p[2]>>16)<=(xy>>16) && (p[3]>>16)>=(xy>>16)+7);
                    first+=h==start;
                    last+=h+1==end;
                }
                any+=hits!=0;
                duplicates+=hits>1;
                single+=hits && end==start+1;
            }
            std::fprintf(stdout," %u %u %u %u %u %u",any,first,last,single,duplicates,covered);
            for(U k=0;k<40;++k) std::fprintf(stdout," %u",s[k]);
            for(U k=0;k<prims;++k){
                const auto* p=b.prims.data()+k*kPrimWords;
                if(p[0]!=j) continue;
                std::fprintf(stdout," %u",k);
                for(U l=0;l<28;++l) std::fprintf(stdout," %u",p[l]);
            }
            std::fputc('\n',stdout);
        }
    }
"""
    path.write_text(once(path.read_text(),anchor,code.replace("@MARKER@",marker)+anchor))


def capture(game):
    name=f"{game}-overlay-v1"
    binary=dtm.BUILD/name
    if binary.exists() or any(dtm.BUILD.glob(name+"-*")):
        raise ValueError("use the archived T8H journal")
    if game in CASES:
        mode=CASES[game][0]
        dtm.build(name,osc=game=="osc",diagnostic=instrument)
        (dtm if game=="dtm" else osc).drive(binary,mode)
        pack(dtm.BUILD/f"{name}-{mode}")
        return
    wgpu,=[Path(s.split("=",1)[1]) for s in (dtm.BUILD/"CMakeCache.txt").read_text().splitlines()
           if s.startswith("PS2_WGPU_DIR:PATH=")]
    replay.build(dtm.ENGINE,wgpu,dtm.BUILD,name=name,diagnostic=lambda w:instrument(w,"ordered_strip::marker()"))
    for first,ref in STREAMS.items():
        work=dtm.BUILD/f"{name}-{first}"
        work.mkdir()
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(work),MESA_SHADER_CACHE_DIR=str(work),LP_NUM_THREADS="6",
                 ORDERED_LOCAL_CONTROL="1")
        with (work/"raster.log").open("xb") as out,(work/"host.log").open("xb") as log:
            subprocess.run([binary,"26" if first==8700 else "15",ref],cwd=work,env=env,
                           stdout=out,stderr=log,check=True)
        pack(work)


def rows(path):
    with gzip.open(path/"raster.log.gz","rt") as src:
        for line in src:
            tag,*words=line.split()
            if tag!="T8H" or len(words)<62 or (len(words)-62)%29:
                raise ValueError("incomplete T8H setup or shape")
            values=list(map(int,words))
            yield values[:22],values[22:62],[values[i:i+29] for i in range(62,len(values),29)]


def source(game,first):
    mode,start,end,height,ref=CASES[game]
    if not first:
        work=dtm.BUILD/f"{game}-overlay-v1-{mode}"
        (dtm if game=="dtm" else osc).producer(work,mode)
        path=ref/"raster.log"
        draws=[]
        for line in path.read_text().splitlines():
            if not line.startswith("[batch-map] "): continue
            f,s,i,n,t,e,_,mobile,key,fb,z,bp,zb,sig,marked,*words=map(int,line.split()[1:])
            if 27 not in words[3::11]: continue
            if mobile or marked or len(words)%11: raise ValueError("unexpected T8H control")
            draws.append(([f,s,i,sig,n,t,e],key,fb,z,bp,zb,[words[j:j+11] for j in range(0,len(words),11)]))
        paths=[path]
    else:
        start,end=first-4,first+100
        work=dtm.BUILD/f"pgs-overlay-v1-{first}"
        stream=STREAMS[first]
        meta=json.loads((stream/"run.json").read_text())
        text=(work/"host.log").read_text()
        def oracle(s):
            return [r for r in s.splitlines() if r.startswith("[host-control] ")]
        prior=dtm.BUILD/"sweep" if game=="dtm" else osc.COLUMNS
        if (any(file_hash(stream/k)!=v for k,v in meta["stream"].items()) or
                receipt(text,"verify")!=receipt((stream/"runtime-waits.txt").read_text(),"record") or
                len(oracle(text))!=105 or oracle(text)!=oracle((prior/f"{first}-0.txt").read_text())):
            raise ValueError("different T8H stream or physical output")
        paths=[dtm.BUILD/"feedback"/f"{stream.name}-{m}-map.json"
               for m in (mode,43 if game=="dtm" else 45)]
        draws=[]
        for a,b in zip(*(json.loads(p.read_text())["batches"] for p in paths),strict=True):
            if not any(w[0].split("/")[3]=="1b" for w in a["materials"]): continue
            if a["path"]!="fallback" or b!=dict(a,path="feedback" if a["prims"]>64 else "fallback"):
                raise ValueError("different Feedback source, order or selection")
            materials=[[*map(lambda v:int(v,16),k.split("/")),dec,n,area] for k,dec,n,area in a["materials"]]
            draws.append(([a[k] for k in ("field","serial","index","signature","prims","tiles","entries")],
                          None,a["fb"],a["z"],a["fbp"],a["zbp"],materials))
    if [r[0][0] or start for r in draws]!=list(range(start,end)): raise ValueError("missing overlay field")
    return work,paths,draws


def check(h,s,shapes,draw,height):
    header,key,fb,z,bp,zb,materials=draw
    tiles,pixels=height*8,height*512
    mask=0 if height==512 else 0xff000000
    decoded=s[24]!=0xffffffff
    if (header!=h[:7] or key not in (None,h[12]) or (fb,z,zb)!=(0,49,2*tiles) or bp not in (0,tiles)
            or h[5]!=tiles or not 1<=h[7]<=h[4] or h[8:16]!=[0,0,h[12],0,h[12],0,12<<20,0]
            or h[12] not in (0,1) or decoded!=(h[4]>64) or decoded and (not h[12] or
            not 8<<20<=s[24]<=(12<<20)-512*512)):
        raise ValueError("different physical T8H setup, table or decode")
    if (h[16:]!=[tiles,tiles,h[19],h[19],0,tiles] or not 0<=h[19]<=tiles or
            h[6]<2*tiles-h[19] or len(shapes)!=16 or
            [v for v in materials if v[3]==27]!=[[0x2a3a,0x101300,mask,27,0,0,1,1,int(decoded),16,pixels]] or
            sum(v[9] for v in materials)!=h[4]):
        raise ValueError("T8H prefix must cover every 8x8 tile first and exactly once")
    if (not 0<=s[22]<2048 or s!=[0x2a3a,bp,8,0,mask,zb,49,0x101300,0,0,511<<16,(height-1)<<16,
            bp,8,27,0x909,0,0,0,0,32768,12314111 if height==512 else 16770491,s[22],0xffffff,s[24],
            bp*256,8,0,49238,255,bp*256,8,0,86,0xffffffff,zb*256,8,2048,86,0xffffff]):
        raise ValueError("different T8H state or framebuffer")
    for j,p in enumerate(shapes):
        x=j*32
        if p!=[j,0,1,x,((height-1)<<16)+x+31,bits(x),0,bits(32),bits(height),0,0,0,0,0x80808080,
               0x80808080,0,bits(x*16+8),bits(8),bits(1),bits(x*16+520),bits(height*16+8),bits(1),
               0,0,0,65535,0,0,0]:
            raise ValueError("different T8H sprite order, depth or nearest FST mapping")
    return decoded


def census(game,first=None):
    work,paths,draws=source(game,first)
    stats=Counter()
    suffix=Counter()
    records=[]
    alone=0
    for draw,(h,s,shapes) in zip(draws,rows(work),strict=True):
        if not check(h,s,shapes,draw,CASES[game][3]): continue
        for flags,modes,mask,fmt,clut,mip,shape,cls,dec,n,area in draw[-1]:
            if fmt==27: continue
            if fmt not in (19,20) or shape not in (0,1) or clut:
                raise ValueError("unreviewed T8H suffix")
            suffix[f"{flags:x}/{modes:x}/{mask:x}/{fmt}/{mip:x}/{shape}/{dec}"]+=n
        stats.update(batches=1,prims=h[4],tiles=h[5],entries=h[6],setups=h[7])
        alone+=h[19]
        records.append([*h[:5],h[7]])
    result=dict(draws=records,coverage=stats,skipped=len(draws)-len(records),alone=alone,suffix=suffix,
                hashes={p.name:file_hash(p) for p in (*paths,work/"host.log",work/"raster.log.gz")})
    if stats!=overlay_population(first or ("toca2" if game=="dtm" else "toca3")):
        raise ValueError("different decoded overlay coverage")
    if first: result["clock"]=diagnostic(first,CASES[game][0],records)
    save_audit(work/"overlay-v1.json",result)
    print(game,first,stats,result["skipped"],alone,result.get("clock"),flush=True)
    return result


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
        config=dict(tag="overlay",suite=14,arms=ARMS,census_fn=census)
        if args.game=="pgs":
            if args.build: build_replays(name="overlay-v14",arms=ARMS)
            replays(**config,dispatch=overlay_dispatch)
        else:
            if args.build:
                binary=dtm.BUILD/f"{args.game}-real-v14"
                if binary.exists() or any(dtm.BUILD.glob(binary.name+"-*")):
                    raise ValueError("audit the existing steering receipts")
                dtm.build(binary.name,osc=args.game=="osc",render=True)
                for mode in reversed(ARMS[args.game]):
                    (dtm if args.game=="dtm" else osc).drive(binary,mode,render=True)
            rendered(args.game,**config)
    elif args.game=="pgs":
        for first in STREAMS: census("dtm" if first==8700 else "osc",first)
    else: census(args.game)
