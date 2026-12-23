"""Census the exact rectangles and cache sources behind each TOCA upload dispatch."""
import argparse
from collections import Counter
import contextlib
import json
import os
from pathlib import Path
import struct

from check_ordered_host import build,test
from ordered_clock_audit import HEADER,ROW
from profile_frontend import once


HOOK=r"""
    if(ordered_clock::active()){
        static auto* out=std::fopen("upload-map.bin","wb");
        if(!out) std::abort();
        using U=std::uint32_t;
        U i=0;
        for(const auto& c:g_commands){
            if(c.pipeline==kUpload){
                const auto& p=g_param_records.at(c.param);
                const U head[]={ordered_strip::marker(),U(g_serial),i,c.x,c.y,p[1],p[2],p[3]};
                const U words=p[1]*(p[3]?16:12);
                if(p[3]>1 || !words || p[0]+words>g_arena.size() ||
                   std::fwrite(head,4,8,out)!=8 || std::fwrite(g_arena.data()+p[0],4,words,out)!=words)
                    std::abort();
            }
            ++i;
        }
        if(std::fflush(out)) std::abort();
    }
"""


def instrument(work):
    p=work/"gpu.cpp"
    anchor="    if (g_bench.capturing) bench_capture();"
    p.write_text(once(p.read_text(),anchor,HOOK+anchor))


def parse(data,journal):
    n=HEADER.unpack_from(journal)[6]
    offset=0
    counts=Counter()
    shapes=Counter()
    groups=[]
    for row in ROW.iter_unpack(journal[HEADER.size:HEADER.size+n*ROW.size]):
        if row[4]!=0: continue
        f,s,i,x,y,count,total,blocks=struct.unpack_from("<8I",data,offset)
        if (f,s,i,x,y)!=(*row[:3],*row[5:7]) or not count or blocks>1:
            raise ValueError("unmatched upload journal")
        offset+=32
        size=16 if blocks else 12
        records=[]
        cursor=0
        for _ in range(count):
            r=struct.unpack_from(f"<{size}I",data,offset)
            offset+=size*4
            bp,bw,psm,u,v,w,done,pixels,source,lead,fmt,base=r[:12]
            if not pixels or not w or base!=cursor: raise ValueError("different upload prefix")
            if blocks:
                hi=(u+w-1)//8
                first=(v+done//w)//8
                last=(v+(done+pixels-1)//w)//8
                if r[12:15]!=(u//8,first,hi-u//8+1): raise ValueError("wrong rectangle")
                cursor+=(last-first+1)*r[14]
            else: cursor+=pixels
            shapes[psm,bw,u,v,w,done,pixels,lead,fmt&255]+=1
            counts.update(records=1,pixels=pixels,cached=fmt>>31,linear=1-blocks)
            records.append(list(r))
        groups_count=total if blocks else (total+63)//64
        if total!=cursor or (x,y)!=(min(1024,groups_count),(groups_count+1023)//1024):
            raise ValueError("wrong upload dimensions")
        groups.append([f,s,i,records])
    if offset!=len(data) or not groups: raise ValueError("incomplete upload journal")
    print(len(groups),dict(counts),shapes.most_common(12),flush=True)
    return groups


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wgpu",type=Path)
    parser.add_argument("streams",type=Path,nargs="+")
    args=parser.parse_args()
    os.environ["PS2_TILE_THREAD"]="0"
    work=Path("ordered-host").resolve()
    binary=build(Path("engine").resolve(),args.wgpu.resolve(),work,diagnostic=instrument,name="upload-map")
    work=work/"upload-census"
    work.mkdir(exist_ok=True)
    binary=binary.replace(work/binary.name)
    for ref in args.streams:
        arm={"toca2":26,"toca3":15}[json.loads((ref/"run.json").read_text())["game"]]
        print(ref.name,arm,flush=True)
        with (work/(ref.name+"-upload.log")).open("w") as log,contextlib.redirect_stdout(log):
            test(binary,[0,arm],ref,True,clock=True)
        groups=parse((work/"upload-map.bin").read_bytes(),(work/f"{ref.name}-{arm}-clock.bin").read_bytes())
        (work/(ref.name+"-uploads.json")).write_text(json.dumps(groups,separators=(",",":"))+"\n")
