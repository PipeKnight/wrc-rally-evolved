"""Join Motegi GS kicks to post-setup GPU records using an untimed PGS1 replay."""
import argparse
from collections import Counter
from contextlib import ExitStack
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from check_ordered_host import link,local_oracle
import gs_audit as gs
from gs_series import receipt
import pilot_gs
from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
import timeline_report as timeline


SRC=Path(__file__).resolve().parent
ROOT=SRC.parents[1]/"r-racing-evolution/local/android"
PACKET=struct.Struct("<7I")
DRAW=struct.Struct("<8I")
MAIN="""
#include "gs_events.hpp"
long long rig_surface_ns=0;
bool rig_sampling=false;
unsigned rig_mobile_batches=0,rig_render_field=0;
void rig_vblank(unsigned f){ rig_render_field=f; }
void rig_packet(unsigned,unsigned,unsigned,unsigned,const void*){ std::abort(); }
int main(int argc,char** argv){
    return argc==2 && gs_probe::replay(argv[1],true,0) ? 0 : 1;
}
"""
PROBE="""
#pragma once
#include <cstdio>
namespace motegi {
struct Packet { unsigned kicks,flat,clipped,accepted,textured,images,bytes; };
inline Packet data{};
inline unsigned number=0;
inline std::FILE* draws=nullptr;
}
"""


def build(binary):
    build=Path("ordered-host").resolve()
    engine=Path("engine").resolve()
    wgpu,=[Path(s.split("=",1)[1]) for s in (build/"CMakeCache.txt").read_text().splitlines()
           if s.startswith("PS2_WGPU_DIR:PATH=")]
    with tempfile.TemporaryDirectory(dir=build) as temp:
        work=Path(temp)
        pilot_gs.generate(engine/"runtime/src",work,"rre")
        (work/"main.cpp").write_text(MAIN)
        (work/"motegi_probe.hpp").write_text(PROBE)
        stream=local_oracle((SRC/"gs_stream.hpp").read_text())
        anchor="        while(at<data.size()){"
        stream=once(stream,anchor,"""        std::ofstream counts("geometry.bin",std::ios::binary);
        motegi::draws=std::fopen("draws.bin","wb");
        check(motegi::draws && counts,"geometry logs");
"""+anchor)
        anchor='            if(!fifo.empty()) check(h.type==FifoResponse,"missing FIFO response");'
        stream=once(stream,anchor,"""            motegi::data={};
            const auto prior=gs::primitives_drawn();
            if(h.type<Read) ++motegi::number;
"""+anchor)
        anchor="            if(commands==last || (stop<0 && (h.type==queue::kGif || h.type==queue::kPresent))){"
        stream=once(stream,anchor,"""            auto& d=motegi::data;
            check(gs::primitives_drawn()-prior==d.kicks &&
                  d.kicks==d.flat+d.clipped+d.accepted,"unclassified kick");
            if(h.type<Read) write(counts,&d,sizeof d);
            else check(!d.kicks && !d.images,"unexpected privileged geometry");
"""+anchor)
        stream=once(stream,"        placement.finish();","""        counts.close();
        check(counts && !std::fclose(motegi::draws),"incomplete geometry logs");
        placement.finish();""")
        (work/"gs_stream.hpp").write_text('#include "motegi_probe.hpp"\n'+stream)
        gpu=work/"gpu.cpp"
        text=gpu.read_text()
        for anchor,body in (
                ("void draw(const State &st, const Vertex *v, int count) {","++motegi::data.kicks;"),
                ("    const bool fresh_batch = b.prims.empty();\n    b.prims.append(rec, kPrimWords);",
                 "++motegi::data.accepted; motegi::data.textured+=(flags&2u)!=0;"),
                ("    if (!source) offset = arena_append(bytes, n);","++motegi::data.images; motegi::data.bytes+=n;")):
            text=once(text,anchor,anchor+"\n    "+body)
        for pred,key in (
                ("!prim_setup::triangle(rec, box, v, ofx, ofy, samples, setup[10], setup[11], fst, iip)","flat"),
                ("x < scax0 || x > scax1 || y < scay0 || y > scay1","clipped"),
                ("minx > maxx || miny > maxy","clipped")):
            text=once(text,f"if ({pred}) return;",f"if ({pred}) {{ ++motegi::data.{key}; return; }}")
        anchor="    g_shape_params.push_back(param);"
        text=once(text,anchor,anchor+"""
    if(job || !motegi::draws) std::abort();
    const auto& cmd=g_commands.back();
    const unsigned row[]={motegi::number,kRaster,cmd.x,cmd.y,prims,lists.tiles,0u,
                          unsigned(cmd.mip)+2u*unsigned(cmd.strips)};
    if(std::fwrite(row,sizeof row,1,motegi::draws)!=1) std::abort();""")
        gpu.write_text('#include "motegi_probe.hpp"\n'+text)
        link(engine,wgpu,build,work,str(binary))


def capture(ref):
    dest=ref/"geometry-v1"
    dest.mkdir(exist_ok=True)
    if any(dest.iterdir()): raise ValueError("use the archived geometry replay")
    with tempfile.TemporaryDirectory(dir=Path("ordered-host").resolve()) as tmp:
        work=Path(tmp)
        binary=work/"motegi"
        build(binary)
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=tmp,MESA_SHADER_CACHE_DIR=tmp,LP_NUM_THREADS="6",
                 ORDERED_LOCAL_CONTROL="1",PS2_TILE_THREAD="0")
        with (dest/"host.log").open("xb") as out:
            p=subprocess.run([binary,ref],cwd=work,env=env,stderr=out)
        p.check_returncode()
        files={"binary":file_hash(binary)}
        for name in ("geometry.bin","draws.bin"):
            raw=(work/name).read_bytes()
            path=dest/(name+".gz")
            with path.open("xb") as f: f.write(gzip.compress(raw,mtime=0))
            if gzip.decompress(path.read_bytes())!=raw: raise ValueError("invalid geometry archive")
            files[path.name]=file_hash(path)
        save_audit(dest/"capture.json",dict(files=files,log=file_hash(dest/"host.log"),
                   stream=json.loads((ref/"run.json").read_text())["stream"]))


def check_packet(n,header,post,take,packet):
    if not packet or not post or not take:
        raise ValueError(f"{n}: missing geometry or timeline packet")
    kicks,flat,clipped,prims,textured,images,size=packet
    if (post[6:10]!=header or post[0]!=take[0] or take[4:]!=packet[3:] or
            kicks!=flat+clipped+prims or prims<textured):
        raise ValueError(f"{n}: changed packet, setup outcome or transfer: {post[6:10]} {take[4:]} {packet}")


def check_totals(totals,graphics,report):
    # One GS kick is counted before culling; a timeline primitive is an
    # appended raster record. Transfers and GIF paths must agree independently.
    if ((report["first"],report["last"])!=(6500,6600) or report["total"]["passes"]!=100 or
            totals["kicks"]!=graphics["measured_primitives"] or
            totals["kicks"]!=totals["flat"]+totals["clipped"]+totals["prims"] or
            any(totals[k]!=report["total"][k] for k in ("packets","prims","textured","images","image_bytes")) or
            any(report["total"][f"path{i}"]!=graphics["measured_bytes"].get(i,0) for i in (1,2,3))):
        raise ValueError("different Motegi geometry or transfer population")


def audit(ref,trace,report,graphics):
    dest=ref/"geometry-v1"
    index=json.loads((dest/"capture.json").read_text())
    meta=json.loads((trace/"run.json").read_text())
    stream=json.loads((ref/"run.json").read_text())["stream"]
    text=(dest/"host.log").read_text(errors="replace")
    expected=receipt((ref/"runtime-waits.txt").read_text(errors="replace"),"record")
    controls=[s.split() for s in text.splitlines() if s.startswith("[host-control] ")]
    if (index["stream"]!=stream or file_hash(dest/"host.log")!=index["log"] or
            "llvmpipe" not in text or receipt(text,"verify")!=expected or len(controls)!=105 or
            any(len(row)!=8 or not re.fullmatch("[0-9a-f]{64}",row[-1]) for row in controls) or
            controls[-1][1:5]!=["/gs-end.bin","6599",str(expected["commands"]),str((ref/"gs-end.bin").stat().st_size)]):
        raise ValueError("unmatched Motegi host replay")
    def rows(name,layout):
        path=dest/(name+".bin.gz")
        if file_hash(path)!=index["files"][path.name]: raise ValueError("changed geometry evidence")
        return layout.iter_unpack(gzip.decompress(path.read_bytes()))
    posts=timeline.load(trace,meta,"post",timeline.POST)
    takes=timeline.load(trace,meta,"take",timeline.TAKE)
    batches=timeline.load(trace,meta,"batch",timeline.BATCH)
    packets=rows("geometry",PACKET)
    draws=rows("draws",DRAW)
    raw=graphics["begin"]["primitives"]
    totals=Counter()
    shape=hashlib.sha256()
    count=0
    with ExitStack() as stack:
        commands=gs.maps(stack,ref/"gs-packets.bin")
        pictures=gs.maps(stack,ref/"gs-pictures.bin")
        for n,(f,k,x,y,data) in enumerate(gs.messages(commands),1):
            if k not in (1,5,6): continue
            count+=1
            packet=next(packets,None)
            check_packet(n,(f,k,len(data),x),next(posts,None),next(takes,None),packet)
            kicks,flat,clipped,prims,textured,images,size=packet
            raw+=kicks
            if f>=6500:
                shape.update(PACKET.pack(k,len(data),x,*packet[3:]))
                totals.update(packets=1,kicks=kicks,flat=flat,clipped=clipped,prims=prims,
                              textured=textured,images=images,image_bytes=size)
            if k==6 and (gs.PICTURE.unpack_from(pictures,(f-6496)*gs.ROW)!=(x,n,raw) or
                         controls[f-6496][1:5]!=["VRAM",str(f),str(n),"4194304"]):
                raise ValueError(f"{f}: GS kicks disagree with picture")
    if next(packets,None) or next(posts,())[6:10]!=(6600,5,0,6600) or next(takes,())[4:]!=(0,0,0,0):
        raise ValueError("incomplete or extended timeline overlap")
    rasters=0
    for batch in batches:
        if batch[0]>count: break
        if batch[1]==5:
            if next(draws,None)!=batch: raise ValueError(f"unmatched raster {rasters}: {batch}")
            rasters+=1
    check_totals(totals,graphics,report)
    if not rasters or next(draws,None) or shape.hexdigest()!=report["packet_shape_sha256"]:
        raise ValueError("different Motegi packet or dispatch sequence")
    return dict(capture=file_hash(dest/"capture.json"),trace=meta["timeline"],packets=count,
                rasters=rasters,measured=dict(totals),shape=shape.hexdigest())


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder",type=Path)
    cli.add_argument("--capture",action="store_true")
    args=cli.parse_args()
    os.umask(0o077)
    state=json.loads((args.folder/"series.json").read_text())
    plan,ref,trace=(ROOT/state["runs"][i] for i in (0,1,9))
    result=gs.verify(ref,plan)
    report=timeline.analyze(trace)
    if args.capture: capture(ref)
    data=audit(ref,trace,report,result)
    save_audit(args.folder/"geometry-v1.json",data)
    print(data)
