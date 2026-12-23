"""Classify complete native raster batches in a verified local TOCA replay. No timing."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
import os

from check_ordered_host import build,test
from profile_frontend import once


MAP=r"""
    if(ordered_strip::indexed_mip() || ordered_strip::feedback() || ordered_strip::prefix_modulate() || ordered_strip::tour() ||
       ordered_strip::mode==ordered_strip::Taps || ordered_strip::mode==ordered_strip::TapsModulateReuse){
        if(job || g_split || lists.strips || g_tile!=8 || !prims) std::abort();
        using U=std::uint32_t;
        using Key=std::array<U,9>;
        std::map<Key,std::array<U,2>> materials;
        for(U j=0;j<prims;++j){
            auto* p=b.prims.data()+j*kPrimWords;
            const auto idx=p[0];
            const auto* s=b.setups.data()+idx*kSetupWords;
            const U mip=mip_offset==~0u?0:b.mips[idx*kMipWords];
            const U cls=ordered_strip::accepts_level_zero(s,mip,true)?0:ordered_strip::accepts_indexed(s)?2:1;
            auto& m=materials[{s[0],s[7],s[4],s[14],s[16],mip,p[1]&255,cls,s[24]!=~0u}];
            ++m[0];
            m[1]+=(1+(p[3]&65535)-(p[2]&65535))*(1+(p[3]>>16)-(p[2]>>16));
        }
        const auto* tiles=g_arena.data()+tile_offset;
        U longest=0;
        for(U j=0;j<lists.tiles;++j) longest=std::max(longest,tiles[j*2+3]-tiles[j*2+1]);
        const auto& c=g_commands.back();
        // Include the complete original geometry, setup and physical LOD
        // tables, so the join rejects a different decode plan at the same index.
        U signature=2166136261u;
        auto mix=[&](const auto& words){
            for(size_t j=0;j<words.size();++j) signature=(signature^words.data()[j])*16777619u;
        };
        mix(b.prims);
        mix(b.setups);
        if(mip_offset!=~0u) mix(b.mips);
        std::fprintf(stderr,"[batch-map] %u %llu %zu %u %u %u %u %u %u %u %u %u %u %u %u",
            ordered_strip::marker(),(unsigned long long)g_serial,g_commands.size()-1,
            prims,lists.tiles,lists.total,longest,U(c.strips),U(c.mip),b.fpsm,b.zpsm,b.fbp,b.zbp,
            signature,U(ordered_strip::promoted.batches!=feedback_before));
        for(const auto& [key,counts]:materials){
            for(U k:key) std::fprintf(stderr," %u",k);
            std::fprintf(stderr," %u %u",counts[0],counts[1]);
        }
        std::fputc('\n',stderr);
    }
"""


def instrument(work):
    p=work/"gpu.cpp"
    anchor="    g_shape_params.push_back(param);"
    p.write_text("#include <map>\n"+once(p.read_text(),anchor,MAP+anchor))


def tour_instrument(work,*,live=False):
    """Keep the original setup order, shape words and decoded source bounds observable."""
    code=MAP
    if live:
        code=once(code,"ordered_strip::marker()","rig_render_field")
    # Check every shape, including the high bits omitted by the material histogram.
    # Use a separate diagnostic from the shader's own eligibility helpers.
    extra=r"""
        const auto count=b.setups.size()/kSetupWords;
        const bool table=mip_offset!=~0u;
        if(!count || (table && b.mips.size()!=count*kMipWords)) std::abort();
        U sprites=0,triangles=0,invalid=0;
        for(U j=0;j<prims;++j){
            const auto* p=b.prims.data()+j*kPrimWords;
            if(p[0]>=count) std::abort();
            const auto* s=b.setups.data()+p[0]*kSetupWords;
            if(p[1]==0 && s[14]!=0) ++triangles;
            if(p[1]==1 && s[14]==0 && j==sprites) ++sprites;
        }
        for(size_t j=0;j<count;++j){
            const auto* s=b.setups.data()+j*kSetupWords;
            const U mip=table ? b.mips[j*kMipWords] : 0;
            const U x=s[15]&255,y=s[15]>>8;
            if(s[3] || s[4] || s[6]!=49) ++invalid;
            if(!s[14]){
                if(s[0]!=0x3a3a || s[7]!=0x89200 || mip || x>10 || y>10 ||
                   s[24]+(1ull<<(x+y))>kCachedWords+kDecodedWords) ++invalid;
            }else{
                const bool indexed=s[14]==19 || s[14]==20;
                const bool standard=(s[0]==0x6b0b || s[0]==0x6b4b) &&
                    (s[7]==0x5044216 || (s[7]==0x5009206 && s[0]==0x6b0b)) &&
                    (indexed || s[14]==1) && (mip==0 || mip==0x80000010);
                const bool keep=(s[0]==0x6b43 || s[0]==0x6b4b) && s[7]==0x5044206 && indexed && !mip;
                if(s[16] || !(standard || keep)) ++invalid;
            }
        }
        std::fprintf(stderr,"[tour-shapes] %llu %zu %u %zu %u %u %u %u %u\n",
            (unsigned long long)g_serial,g_commands.size()-1,signature,count,U(table),
            sprites,triangles,invalid,U(snapshot));
"""
    anchor='        std::fprintf(stderr,"[batch-map]'
    code=once(code,anchor,extra+anchor)
    if live: code=code.replace("stderr","stdout")
    anchor="    g_shape_params.push_back(param);"
    p=work/"gpu.cpp"
    p.write_text("#include <map>\n"+once(p.read_text(),anchor,code+anchor))


def parse(log,coverage):
    groups=defaultdict(Counter)
    misses=defaultdict(Counter)
    batches=[]
    prev=(0,0,-1)
    mode=coverage["counters"]["mode"]
    for line in log.splitlines():
        if not line.startswith("[batch-map] "): continue
        f,serial,index,prims,tiles,entries,longest,mobile,key,fb,z,fp,zp,signature,promoted,*data=map(int,line.split()[1:])
        if ((f,serial,index)<=prev or len(data)%11 or not data or not 0<=longest<=prims or
                not tiles<=entries or not 0<=key<=2 or not 0<=promoted<=mobile<=1 or
                key==2 and mode in (15,45,47,48) and (mode!=47 or not mobile or prims<=64)):
            raise ValueError("Invalid raster record")
        prev=f,serial,index
        label=("base","other","indexed")[key] if mobile else "fallback"
        if mobile and mode in (15,45,47,48): label="tour" if key==2 else "mobile"
        if promoted:
            if mode in (46,47):
                if key!=2 or prims<=64: raise ValueError("unexpected mixed shader")
                label="prefix"
            else: label="feedback"
        count=Counter()
        materials=[]
        for i in range(0,len(data),11):
            flags,modes,mask,fmt,clut,mip,shape,cls,dec,n,area=data[i:i+11]
            if label in ("base","indexed") and key!=cls: raise ValueError("unsupported specialized material")
            count.update(prims=n,boxes=area,decoded=dec*n)
            material=f"{flags:x}/{modes:x}/{mask:x}/{fmt:x}/{clut:x}/{mip:x}/{shape}/{cls}"
            if label in ("other","fallback"):
                misses[label,material].update(prims=n,boxes=area,decoded=dec*n)
            materials.append([material,dec,n,area])
        if count["prims"]!=prims: raise ValueError("incomplete material partition")
        count.update(tiles=tiles,entries=entries,batches=1)
        groups[label].update(count)
        batches.append(dict(field=f,serial=serial,index=index,path=label,fb=fb,z=z,fbp=fp,zbp=zp,
                            longest=longest,materials=materials,signature=signature,**count))
    for label,metric in (("base","specialized"),("indexed","indexed"),("feedback","feedback"),
                         ("prefix","prefix"),("tour","tour")):
        if metric not in coverage:
            if label in groups: raise ValueError("unexpected material path")
            continue
        if any(groups[label][k]!=coverage[metric][k] for k in ("batches","prims")):
            raise ValueError("missing selected dispatches")
    if sum(v["prims"] for k,v in groups.items() if k!="fallback")!=coverage["batches"]["selected"]:
        raise ValueError("missing private pixels")
    print(dict(groups))
    for key in ("other","fallback"):
        matching=[(m,r) for (k,m),r in misses.items() if k==key]
        print(key,"by primitive count",sorted(matching,key=lambda a:-a[1]["prims"])[:5])
        print(key,"by unclipped box demand",sorted(matching,key=lambda a:-a[1]["boxes"])[:5])
    return dict(groups=groups,batches=batches)


def tour_map(log,coverage):
    data=parse(log,coverage)
    lines=(s for s in log.splitlines() if s.startswith("[tour-shapes] "))
    for r,line in zip(data["batches"],lines,strict=True):
        serial,index,signature,n,table,head,tri,bad,snapshot=map(int,line.split()[1:])
        if ((serial,index,signature)!=(r["serial"],r["index"],r["signature"]) or
                not 0<n<=r["prims"] or table not in (0,1) or min(head,tri,bad,snapshot)<0 or
                head+tri>r["prims"]):
            raise ValueError("inconsistent World Tour shape record")
        r.update(setups=n,table=table,head=head,triangles=tri,invalid=bad,snapshot=snapshot)
    return data


def tour_join(base,trial,coverage):
    """Infer both substitutions from control records, before inspecting trial selectors."""
    counts={"prefix":Counter(),"tour":Counter()}
    changes=[]
    for a,b in zip(base["batches"],trial["batches"],strict=True):
        path=a["path"]
        if path not in ("fallback","mobile"): raise ValueError("not a Taps control")
        n=a["prims"]
        sprites=a["head"]
        if ((a["fb"],a["z"])==(0,49) and n>64 and not a["invalid"] and
                sprites+a["triangles"]==n and a["triangles"]):
            if path=="fallback" and sprites: path="prefix"
            if path=="mobile" and not sprites: path="tour"
        if b!=dict(a,path=path):
            raise ValueError(f"{a['field']}/{a['index']}: wrong selection, shape or physical material")
        if path not in counts: continue
        decoded=0
        for material,dec,num,_ in a["materials"]:
            flags,modes,mask,fmt,clut,mip,shape,cls=material.split("/")
            if material=="3a3a/89200/0/0/0/0/1/1" and dec==1:
                decoded+=num
                continue
            standard=(cls=="0" and flags in ("6b0b","6b4b") and fmt in ("1","13","14")
                      and (modes=="5044216" or modes=="5009206" and flags=="6b0b")
                      and mip in ("0","80000010"))
            keep=(cls=="1" and flags in ("6b43","6b4b") and modes=="5044206" and
                  fmt in ("13","14") and mip=="0")
            if ((mask,clut,shape)!=("0","0","0") or not (standard or keep) or
                    mip!="0" and not a["table"]):
                raise ValueError("unsupported World Tour material")
        if decoded!=sprites: raise ValueError("raw or misplaced CT32 sprite")
        counts[path].update(batches=1,prims=n)
        if path=="prefix": counts[path].update(sprites=sprites)
        changes.append([a["field"],a["serial"],a["index"],path,n,sprites,a["signature"]])
    if any(v!=coverage[k] for k,v in counts.items()):
        raise ValueError("missing World Tour substitutions")
    return dict(rasters=len(base["batches"]),**counts,changes=changes)


def feedback_join(base,candidate,coverage):
    """Audit the physical inputs and raw T8H veto on every picture, not only clock fields."""
    counts=Counter()
    raw=[]
    for a,b in zip(base["batches"],candidate["batches"],strict=True):
        if b["path"]=="feedback":
            if a["path"]!="fallback" or (a["fb"],a["z"])!=(0,49):
                raise ValueError("unexpected promotion")
            expected=dict(a,path="feedback")
        else:
            expected=a
        if b!=expected: raise ValueError("changed physical raster or material")
        found=set()
        for material,decoded,n,_ in b["materials"]:
            flags,modes,mask,fmt,clut,mip,shape,cls=material.split("/")
            if fmt=="1b" and not decoded:
                if b["path"]!="fallback": raise ValueError("raw T8H was promoted")
                raw.append([b["field"],b["serial"],b["index"],n])
            if b["path"]!="feedback": continue
            if fmt=="1b":
                if (flags,modes,clut,mip,decoded)!=("2a3a","101300","0","0",1) or mask not in ("0","ff000000"):
                    raise ValueError("ineligible high-byte texture")
                found.add("t8h")
            if (flags,modes,mask,fmt,mip,decoded)==("3a3a","89200","0","0","0",1):
                found.add("ct32")
        if b["path"]=="feedback":
            if not found: raise ValueError("no native decoded source")
            counts.update(found)
            counts.update(batches=1,prims=b["prims"])
    if counts!=Counter(coverage["feedback"]): raise ValueError("different full capture coverage")
    return dict(promotions=counts,raw_t8h=raw)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wgpu",type=Path)
    parser.add_argument("streams",type=Path,nargs="+")
    parser.add_argument("--feedback",action="store_true",help="Compare the exact production control with its feedback trial")
    args=parser.parse_args()
    os.environ["PS2_TILE_THREAD"]="0"
    name="feedback/batch-map" if args.feedback else "batch-map"
    (Path("ordered-host")/name).parent.mkdir(exist_ok=True,parents=True)
    binary=build(Path("engine").resolve(),args.wgpu.resolve(),Path("ordered-host").resolve(),
                 diagnostic=instrument,name=name)
    for ref in args.streams:
        print(ref.name,flush=True)
        game=json.loads((ref/"run.json").read_text())["game"]
        modes=([0,26,43] if game=="toca2" else [0,15,45]) if args.feedback else [0,29]
        tables={}
        def capture(mode,log,coverage):
            if not mode: return
            data=parse(log,coverage)
            tables[mode]=(data,coverage)
        test(binary,modes,ref,True,inspect=capture)
        if args.feedback:
            accepted=feedback_join(tables[modes[1]][0],*tables[modes[2]])
            print("Feedback",accepted,flush=True)
            (binary.parent/(ref.name+"-feedback.json")).write_text(json.dumps(accepted,indent=2)+"\n")
        for mode,(data,_) in tables.items():
            suffix=f"-{mode}" if args.feedback else ""
            (binary.parent/(ref.name+suffix+"-map.json")).write_text(json.dumps(data,separators=(",",":"))+"\n")
