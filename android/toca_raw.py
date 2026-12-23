"""Check physical inputs of the small raw CT32 sprite prefixes on both TOCA routes."""
import argparse
from collections import Counter
from functools import lru_cache
import gzip
import json
import os
import struct

import dtm_host as dtm
import osc_host as osc
from gs_series import receipt
from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_columns import CASES,PRIM,SETUP,bits
from toca_inset import capture
from toca_lanes import STREAMS


HEADER=struct.Struct("<16I")
MIP=struct.Struct("<8I")
READ=struct.Struct("<QQ")
U32=0xffffffff
ZERO=(0,)*8
PHONE={
    8700:("144458","8cc81c99694f57ed9748858f949afa3c10d18bb2f4bba43416c7d89d19da8482"),
    5480:("135225","fe6d16836fd2b9d1734ddda555048872f31bebb6de4b03eff6cb607483c0ada5"),
    6100:("135606","f609a3b0d088395778b14358b9aca14d39df8c211ec6c3505774d78a42732f97"),
}
JOURNALS={
    "dtm":"22937a2519da6526800a512970b8a926e5fe9b75d903c06e01acdd6f0fd699da",
    "osc":"dff4605f32ecc67865d042d2153681b67762401909d34d1f1280a68888f537d1",
    8700:"056dd3d83dd81409c56bf8c1e2edce769d7cf201c2bea8270de7e2742b9f298a",
    5480:"20da8e2444df263eb47654fea9bffdd7fed3f141483810d9226a322ee750c954",
    6100:"9106289bc23337161be2c2d231f319a6854a37fed904760e9db47f51d46407ee",
}


@lru_cache(None)
def nearest(start,length):
    """Check each coordinate, not just the first and last texels of a column."""
    def f32(x): return struct.unpack("<f",struct.pack("<f",x))[0]
    error=0.
    for i in range(length):
        for t in (f32(i/length),f32(i*f32(1/length))):
            # Both inputs have at most 24 significant bits. The products
            # and sums here fit exactly in binary64 before binary32 rounding.
            a=start*16+8
            for value in (f32(a+f32(16*length*t)),f32(a+16*length*t)):
                texel=value/16
                if not 0<=start+i<=texel<start+i+1<=512:
                    raise ValueError("non-identity nearest CT32 sample")
                error=max(error,abs(texel-start-i-.5))
    return error


def suffix_range(s,mip):
    """Reconstruct region() independently for the observed level-zero sources."""
    fmt=s[14]
    if (s[16:20]!=(0,0,0,0) or s[22]>=2048 or s[7]>>24!=5 or s[23]!=0xffffff or
            s[13] not in (2,4) or s[15] not in (0x306,0x607,0x707,0x708)):
        raise ValueError("unknown texture footprint")
    # 0x80000010 changes only nearest/bilinear selection. MXL=0, so
    # nonzero addresses in words 1..6 on the OSC tape cannot be read.
    if mip!=ZERO and (mip[0]!=0x80000010 or mip[7]):
        raise ValueError("unexpected mip sampling")
    if (s[0],s[7],fmt,mip[0],s[24]!=U32) not in (
            (0x6b4b,0x5044306,20,0,False),(0x6b4b,0x5044306,19,0,False),
            (0x6b6b,0x5044206,19,0x80000010,False),(0x6b0b,0x5009206,1,0x80000010,False),
            (0x6b4b,0x5044206,19,0,False),(0x6b0b,0x5044216,19,0,True)):
        raise ValueError("unexpected suffix material")
    pw,ph,offset,shift,mask={1:(64,32,0,86,0xffffff),19:(128,64,20480,871,255),
                            20:(128,128,28672,1911,15)}[fmt]
    w,h=1<<(s[15]&255),1<<(s[15]>>8)
    if s[24]!=U32 and s[24]+w*h>12<<20: raise ValueError("decoded source out of range")
    lo=s[12]*256
    pitch=s[13]*64//pw
    hi=lo+8192*(1+(w-1)//pw+((h-1)//ph)*pitch)
    if s[25:30]!=(lo,pitch,offset,shift,mask) or hi>4<<20:
        raise ValueError("packed texture address or VRAM wrap")
    return lo,hi


def prove(h,prims,states,mips,reads,snap):
    fb,z=h[-2:]
    height=z//16
    row=states[0]
    if (snap or z not in (7168,8192) or fb not in (0,z//2) or
            row[:20]!=(0x3a3a,fb,8,0,0,z,49,0x89200,0,128,511<<16,(height-1)<<16,
                       fb,8,0,0x909,0,0,0,0) or row[22]>=2048 or
            row[23:30]!=(0xffffff,U32,fb*256,8,0,86,U32) or mips and mips[0]!=ZERO or
            {p[0] for p in prims}!=set(range(len(states)))):
        raise ValueError("wrong CT32 prefix state")
    # 64x32 CT32 and Z24 pages occupy 8192 bytes. The base, pitch,
    # swizzle table and mask of the raw source must equal the actual FB.
    # The nominal 512-line source may reach Z on OSC. Bound the accessed
    # rows by the proved box and identity sample, not the nominal size.
    expected=[(fb*256,fb*256+(1<<20))]
    for i,s in enumerate(states):
        if (s[1:7]!=(fb,8,0,0,z,49) or s[10:12]!=row[10:12] or
                s[30:]!=(fb*256,8,0,86,U32,z*256,8,2048,86,0xffffff)):
            raise ValueError("different color or depth address")
        if not i: continue
        lo,hi=suffix_range(s,mips[i] if mips else ZERO)
        if lo<z*256+height*512*4: raise ValueError("suffix reads the draw or depth plane")
        if not any(a<=lo and hi<=b for a,b in expected): expected.append((lo,hi))
    if reads!=expected: raise ValueError("different physical texture ranges")
    sprites=area=0
    error=0.
    left,top=prims[0][2]&65535,prims[0][2]>>16
    for j,p in enumerate(prims):
        x,y,a,b=p[2]&65535,p[2]>>16,p[3]&65535,p[3]>>16
        if not (x<=a<512 and y<=b<height): raise ValueError("box outside native pages")
        if p[0]:
            if p[1]: raise ValueError("non-triangle after raw prefix")
            continue
        if (j!=sprites or p[1]!=1 or x!=left+32*j or x%32 or a!=x+31 or y!=top or b!=height-1 or
                p[4:8]!=tuple(map(bits,(x,y,32,height-y))) or p[13]!=0x80302010 or p[24]!=U32 or
                p[15:21]!=tuple(map(bits,(16*x+8,16*y+8,1,16*(x+32)+8,16*height+8,1)))):
            raise ValueError("non-identity, reordered or overlapping raw sprite")
        error=max(error,nearest(x,32),nearest(y,height-y))
        area+=32*(height-y)
        sprites+=1
    # The straight OSC tape also reaches 14 columns at 6105 and ten at
    # 6147/6148. These are not on the DTM or OSC steering tapes.
    if sprites not in (range(11,14) if z==8192 else range(10,15)):
        raise ValueError("unexpected raw prefix width")
    return sprites,area,error


def phone_cost(first,path,selected,*,pipeline="fallback"):
    """Join every raster by field, submission and command, including repeated indices."""
    from ordered_clock_audit import read
    from ordered_live import check_operating_range
    from ordered_series import settings
    suffix,digest=PHONE[first]
    ref=STREAMS[first]
    trial=ref.parent/("gs-clock-20261221-"+suffix)
    meta=json.loads((trial/"run.json").read_text())
    if file_hash(trial/"run.json")!=digest or meta["reference"]!=ref.name:
        raise ValueError("different Adreno clock")
    check_operating_range(meta)
    settings([meta])
    clock=read(trial,meta,first,26 if first==8700 else 15)
    draws=[r for r in json.loads(path.read_text())["batches"] if first<=r["field"]<first+8]
    matches=[]
    for a,b in zip(draws,clock["draws"],strict=True):
        if (any(a[k]!=b[k] for k in ("field","serial","index","signature","prims")) or
                ("general" if a["path"]=="other" else a["path"])!=b["path"]):
            raise ValueError("different physical raster on Adreno")
        key=(b["field"],b["serial"],b["index"])
        if key in selected:
            if (b["path"]!=pipeline or selected[key]!=(b["signature"],b["prims"],b["setups"],b["table"])
                    or not b["ticks"]):
                raise ValueError("material clock mismatch")
            matches.append(b)
    if len(matches)!=len(selected): raise ValueError("unmatched raw dispatch")
    return dict(name=trial.name,manifest=digest,clock=meta["clock_sha256"],descriptors=clock["descriptors"],
                rasters=len(draws),matched=matches,ms_per_field=sum(r["ticks"] for r in matches)*clock["tick"]/8e6)


def instrument(work,marker="rig_render_field",*,predicate="s[0]==0x3a3a && !s[14] && s[24]==~0u",
               magic=0x31574152):
    path=work/"gpu.cpp"
    anchor="    g_shape_params.push_back(param);"
    code=r"""
    if(b.fpsm==0 && b.zpsm==49){
        using U=std::uint32_t;
        static_assert(kSetupWords==40 && kMipWords==8 && kPrimWords==28);
        const auto count=b.setups.size()/kSetupWords;
        bool raw=false;
        for(U j=0;j<prims;++j){
            const auto* p=b.prims.data()+j*kPrimWords;
            if(p[0]>=count) std::abort();
            const auto* s=b.setups.data()+p[0]*kSetupWords;
            raw|=@PREDICATE@;
        }
        if(raw){
            if(job || g_split || lists.strips || g_tile!=8) std::abort();
            const bool mip=mip_offset!=~0u;
            const auto& c=g_commands.back();
            const U header[]={@MAGIC@,@MARKER@,U(g_serial),U(g_commands.size()-1),
                U(prims),U(count),lists.tiles,lists.total,U(c.strips),U(c.mip),U(mip),
                snapshot,U(g_batch_reads.size()),U(b.fbw),U(b.fbp),U(b.zbp)};
            const auto write=[](const void* p,size_t bytes){
                if(bytes && std::fwrite(p,1,bytes,stdout)!=bytes) std::abort();
            };
            write(header,sizeof header);
            write(b.prims.data(),b.prims.size()*4);
            write(b.setups.data(),b.setups.size()*4);
            if(mip) write(b.mips.data(),count*kMipWords*4);
            for(const auto& r:g_batch_reads){
                const std::uint64_t range[]={r.lo,r.hi};
                write(range,sizeof range);
            }
        }
    }
"""
    code=code.replace("@PREDICATE@",predicate).replace("@MAGIC@",hex(magic))
    path.write_text(once(path.read_text(),anchor,code.replace("@MARKER@",marker)+anchor))


def rows(path,*,tag=0x31574152,maximum=64,want_mobile=0):
    with gzip.open(path,"rb") as stream:
        while raw:=stream.read(HEADER.size):
            magic,f,s,i,n,c,t,e,mobile,key,mip,snap,nr,bw,fb,z=HEADER.unpack(raw)
            if (magic!=tag or not 1<=c<=n<=maximum or not 0<t<=e<=n*t or mobile!=want_mobile or
                    key!=mip or mip>1 or nr>65536 or bw!=8 or z not in (8192,7168) or fb not in (0,z//2)):
                raise ValueError(f"unexpected RAW1 header at {f}/{s}/{i}")
            sig=2166136261
            def read(fmt,count,*,mix=True):
                nonlocal sig
                data=stream.read(fmt.size*count)
                if len(data)!=fmt.size*count: raise ValueError("truncated RAW1 payload")
                if mix:
                    for v, in struct.iter_unpack("<I",data):
                        sig=((sig^v)*16777619)&0xffffffff
                return list(fmt.iter_unpack(data))
            prims=read(PRIM,n)
            setups=read(SETUP,c)
            mips=read(MIP,c*mip)
            reads=read(READ,nr,mix=False)
            if any(p[0]>=c for p in prims) or any(lo>=hi for lo,hi in reads):
                raise ValueError("invalid setup or read range")
            yield (f,s,i,sig,n,c,t,e,fb,z),prims,setups,mips,reads,snap


def source(game,first,*,tag="raw"):
    if tag not in ("raw","dual"): raise ValueError("unknown material probe")
    dual=tag=="dual"
    mode,_,_,_,reference=CASES[game]
    if first:
        ref=STREAMS[first]
        work=dtm.BUILD/f"toca-{tag}-pgs-v1-{first}"
        path=dtm.BUILD/"feedback"/f"{ref.name}-{mode}-map.json"
        meta=json.loads((ref/"run.json").read_text())
        text=(work/"host.log").read_text()
        def oracle(s):
            return [r for r in s.splitlines() if r.startswith("[host-control] ")]
        prior=dtm.BUILD/"sweep" if game=="dtm" else osc.COLUMNS
        if (any(file_hash(ref/k)!=v for k,v in meta["stream"].items()) or
                receipt(text,"verify")!=receipt((ref/"runtime-waits.txt").read_text(),"record") or
                len(oracle(text))!=105 or oracle(text)!=oracle((prior/f"{first}-0.txt").read_text())):
            raise ValueError("different raw prefix stream or readback")
        draws=[tuple(r[k] for k in ("field","serial","index","signature","prims","tiles","entries","fbp","zbp"))
               for r in json.loads(path.read_text())["batches"]
                if any((m.startswith("4b2b/") if dual else m.startswith("3a3a/89200/0/0/") and not dec)
                       for m,dec,_,_ in r["materials"])]
    else:
        work=dtm.BUILD/f"{game}-{tag}-v1-{mode}"
        (dtm if game=="dtm" else osc).producer(work,mode)
        path=reference/"raster.log"
        draws=[]
        for line in path.read_text().splitlines():
            if not line.startswith("[batch-map] "): continue
            f,s,i,n,t,e,_,mobile,_,fmt,depth,fb,z,sig,_,*words=map(int,line.split()[1:])
            if any((a==0x4b2b if dual else a==0x3a3a and not b and not d)
                   for a,b,d in zip(words[::11],words[3::11],words[8::11],strict=True)):
                if (mobile,fmt,depth)!=(int(dual),0,49): raise ValueError("different material source")
                draws.append((f,s,i,sig,n,t,e,fb,z))
    return work,path,draws


def audit(game,first=None):
    work,path,draws=source(game,first)
    stats=Counter()
    groups=Counter()
    selected={}
    journal=file_hash(work/"raster.log.gz")
    if journal!=JOURNALS[first or game]: raise ValueError("changed RAW1 journal")
    worst=0.
    for draw,(h,prims,states,mips,reads,snap) in zip(draws,rows(work/"raster.log.gz"),strict=True):
        if draw!=(*h[:5],*h[6:]): raise ValueError(f"wrong physical descriptor at {h[:3]}")
        sprites,area,error=prove(h,prims,states,mips,reads,snap)
        if h[-1]!=CASES[game][3]*16: raise ValueError("different route height")
        worst=max(worst,error)
        if first and first<=h[0]<first+8:
            if h[:3] in selected: raise ValueError("duplicate physical dispatch")
            selected[h[:3]]=(*h[3:6],int(bool(mips)))
        stats.update(batches=1,prims=len(prims),sprites=sprites,pixels=area,setups=len(states),
                     ranges=len(reads),triangles=len(prims)-sprites,decoded=sum(s[24]!=U32 for s in states),
                     snapshot=bool(snap),tables=bool(mips),tiles=h[6],entries=h[7])
        a=states[prims[0][0]]
        groups[(a[12],sprites)]+=1
    cost=phone_cost(first,path,selected) if first else None
    result=dict(game=game,first=first,journal=journal,physical=file_hash(path),stats=stats,
                groups=sorted(groups.items()),max_texel_error=worst,adreno=cost)
    proof=work/"raw-identity-v1.json"
    save_audit(proof,result)
    print(game,first,stats,worst,cost and cost["ms_per_field"],file_hash(proof),flush=True)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=(*CASES,"pgs"))
    parser.add_argument("--capture",action="store_true")
    args=parser.parse_args()
    os.umask(0o077)
    if args.capture: capture(args.game,tag="raw",probe=instrument)
    if args.game=="pgs":
        for first in STREAMS: audit("dtm" if first==8700 else "osc",first)
    else: audit(args.game)
