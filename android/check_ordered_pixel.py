"""Diagnose the first Hockenheim mode-0 VRAM delta on Mesa. No phone verdicts."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile

from check_ordered_host import build
from gs_audit import PICTURE,GS_BYTES,VRAM
from pilot_manifest import file_hash
from profile_frontend import once


APK="3251458ad627bd1852c5392e197ac21c01f7b630e5acc069db0c437e089ac9d4"
OFFSET=1172468


def first_picture(work):
    """Reserve a separate tail beyond the addressable GS words in this diagnostic only."""
    p=work/"gpu.cpp"
    text=p.read_text()
    before="    g_vram = make_buffer(static_cast<std::uint64_t>(kMemorySize) * g_scale * g_scale"
    suffix=", WGPUBufferUsage_Storage | WGPUBufferUsage_CopySrc | WGPUBufferUsage_CopyDst);\n    std::vector<std::uint32_t> tables;"
    text=once(text,before+suffix,before+" + 16384"+suffix)
    p.write_text(text+r"""
namespace ps2::gs::gpu {
void host_tail(){
    std::uint32_t words[4096]{};
    read_back(g_vram,sizeof words,words,kMemorySize);
    if(std::fwrite(words,1,sizeof words,stdout)!=sizeof words) std::abort();
}
}
""")
    p=work/"gs_stream.hpp"
    text=once(p.read_text(),"void probe_submit();","void probe_submit();\nvoid host_tail();")
    text=once(text,'    check_block(palette.data(),palette.size()*4,"palette");',r'''
    check_block(palette.data(),palette.size()*4,"palette");
    if(std::fwrite(vram.data(),4,vram.size(),stdout)!=vram.size()) std::abort();
    gpu::host_tail();''')
    p.write_text(once(text,"                if(validate) picture(h.arg0);",
                      "                if(validate){picture(h.arg0);return !invalid && pictures==1;}"))


def watch(source,offset=OFFSET):
    if "arrayLength(&vram)" in source: raise ValueError("VRAM size affects rendering")
    source=once(source,"var<private> pix_fl: Loc;",r"""var<private> pix_fl: Loc;
var<private> watch_at: u32;
var<private> watch_tex: u32;
var<private> watch_taps: vec4<u32>;
var<private> watch_frac: vec2<f32>;
var<private> watch_pick: Pick;
fn log_word(i: u32, v: u32) {
    atomicStore(&vram[watch_at+i],v);
}""")
    source=once(source,"    let top = lerp4(a, b, fx);","""    watch_taps=vec4<u32>(c00,c10,c01,c11);
    watch_frac=vec2<f32>(fx,fy);
    let top = lerp4(a, b, fx);""")
    source=once(source,"    plot(s, x, y, k, at);",r"""    watch_at=0u;
    if (pix_fl.word==WATCH_WORD) {
        let n=atomicAdd(&vram[1048576u],1u);
        if (n<63u) {
            watch_at=1048577u+n*64u;
            log_word(0u,u32(x)); log_word(1u,u32(y));
            log_word(2u,s.flags); log_word(3u,s.modes); log_word(4u,s.mip);
            log_word(5u,s.tpsm); log_word(6u,s.tbp); log_word(7u,s.dec);
            log_word(8u,s.tw); log_word(9u,s.th); log_word(10u,at.z);
            log_word(11u,bitcast<u32>(at.r)); log_word(12u,bitcast<u32>(at.g));
            log_word(13u,bitcast<u32>(at.b)); log_word(14u,bitcast<u32>(at.a));
            log_word(15u,bitcast<u32>(at.s)); log_word(16u,bitcast<u32>(at.t));
            log_word(17u,bitcast<u32>(at.q));
            for(var i=0u;i<28u;i++) { log_word(32u+i,data[p+i]); }
            watch_tex=0u; watch_frac=vec2<f32>(0.0); watch_taps=vec4<u32>(0u);
            watch_pick=Pick(0u,0.0,0u);
        }
    }
    plot(s, x, y, k, at);""".replace("WATCH_WORD",str(offset//4)+"u"))
    source=once(source,"        let tr = i32(t & 0xFFu);","""        watch_tex=t;
        watch_pick=p;
        let tr = i32(t & 0xFFu);""")
    return once(source,"        write_frame(s, fl, k, u32(r)",r"""        if(watch_at!=0u) {
            log_word(18u,watch_tex);
            log_word(19u,watch_pick.level); log_word(20u,bitcast<u32>(watch_pick.frac));
            log_word(21u,watch_pick.linear);
            log_word(22u,bitcast<u32>(watch_frac.x)); log_word(23u,bitcast<u32>(watch_frac.y));
            for(var j=0u;j<4u;j++) { log_word(24u+j,watch_taps[j]); }
            log_word(28u,u32(r)|(u32(g)<<8u)|(u32(b)<<16u)|(out_a<<24u));
            log_word(29u,mask); log_word(30u,1u);
        }
        write_frame(s, fl, k, u32(r)""")


def unpack(tail):
    n,=struct.unpack_from("<I",tail)
    if n>63: raise ValueError("pixel trace overflow")
    rows=[]
    for i in range(n):
        a=struct.unpack_from("<64I",tail,4+i*256)
        f=struct.unpack_from("<64f",tail,4+i*256)
        rows.append(dict(xy=a[:2],flags=hex(a[2]),modes=hex(a[3]),mip=hex(a[4]),psm=a[5],tbp=a[6],
                         decode=a[7],size=a[8:10],z=a[10],rgba=f[11:15],stq=f[15:18],tex=hex(a[18]),
                         level=[a[19],f[20],a[21]],frac=f[22:24],taps=[hex(v) for v in a[24:28]],
                         output=hex(a[28]),mask=hex(a[29]),written=a[30],primitive=a[32:60]))
    return rows


def experiments(src,offset):
    yield "builtin",None,{}
    yield "original",src,{}
    yield "serial",src,{"PS2_TILE_THREAD":"0"}
    yield "no-decode",src,{"PS2_DECODE":"0","PS2_DECODE_CACHE":"0"}
    def stq(shader):
        return once(shader,"            nu = at.s / q;\n            nv = at.t / q;",
                           "            nu = at.s * (1.0 / q);\n            nv = at.t * (1.0 / q);")
    for name,shader in (("original",src),("reciprocal",stq(src))):
        if name!="original": yield name,shader,{}
        yield name+"-watch",watch(shader,offset),{}
        fused=shader.replace("if (EXPLICIT_FMA)","if (true)")
        yield name+"-fma",fused,{}
        yield name+"-fma-watch",watch(fused,offset),{}
    sprite=once(src,"ty = (uy - y0) / dy;","ty = (uy - y0) * (1.0 / dy);")
    yield "sprite-y",sprite,{}
    yield "sprite-y-watch",watch(sprite,offset),{}
    sprite=once(sprite,"tx = (ux - x0) / dx;","tx = (ux - x0) * (1.0 / dx);")
    yield "sprite-xy",sprite,{}
    yield "sprite-xy-watch",watch(sprite,offset),{}
    yield "combined",stq(sprite),{}
    yield "combined-watch",watch(stq(sprite),offset),{}
    # Keep the product rounding observable on both sides of zero.
    rounded=once(sprite,"    return a + (b - a) * t;\n}\n\nfn lerp4", """    let delta = (b-a)*t;
    return a + select(abs(delta),-abs(delta),delta<0.0);
}

fn lerp4""")
    yield "sprite-rounded",rounded,{}
    yield "sprite-rounded-watch",watch(rounded,offset),{}


def probe(binary,ref,src,offset=OFFSET):
    if offset%4 or not 0<=offset<VRAM: raise ValueError("use an aligned GS word")
    meta=json.loads((ref/"run.json").read_text())
    apk=ref.parent/"private-controls"/APK[:12]/"toca2-gs-stream.apk"
    if meta["apk"]!=APK or file_hash(apk)!=APK or any(file_hash(ref/k)!=v for k,v in meta["stream"].items()):
        raise ValueError("wrong Hockenheim reference")
    with zipfile.ZipFile(apk) as z:
        if src.encode() not in z.read("lib/arm64-v8a/libpilot.so"): raise ValueError("different shader")
    with (ref/"gs-pictures.bin").open("rb") as stream:
        if PICTURE.unpack(stream.read(PICTURE.size))[:2]!=(8697,6836): raise ValueError("wrong command boundary")
        stream.seek(GS_BYTES,1)
        expected=stream.read(VRAM)
    env={k:v for k,v in os.environ.items() if not k.startswith("PS2_")}
    env.update(VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",XDG_RUNTIME_DIR=str(binary.parent),
               MESA_SHADER_CACHE_DIR=str(binary.parent),LP_NUM_THREADS="6",ORDERED_LOCAL_CONTROL="1")
    result={}
    with tempfile.TemporaryDirectory(dir=binary.parent) as tmp:
        path=Path(tmp)/"pixel.wgsl"
        for key,text,extra in experiments(src,offset):
            settings=dict(env,**extra)
            if text:
                path.write_text(text)
                settings["PS2_GS_SHADER"]=str(path)
            p=subprocess.run([binary,"0",ref],env=settings,capture_output=True)
            log=p.stderr.decode(errors="replace")
            if (p.returncode or len(p.stdout)!=VRAM+16384 or "llvmpipe" not in log or
                bool(text)!=("[gpu] shader from " in log) or "[gs-error]" in log):
                raise ValueError(log[-2400:])
            data=p.stdout[:VRAM]
            changes=[i for i,(a,b) in enumerate(zip(expected,data,strict=True)) if a!=b]
            digest=hashlib.sha256(data).hexdigest()
            receipt,=re.findall(r"\[host-control\] VRAM 8696 6836 4194304 (\d+) (\d+) ([a-f0-9]+)",log)
            if receipt!=(str(len(changes)),str(next(iter(changes),VRAM)),digest): raise ValueError("VRAM audit")
            trace=unpack(p.stdout[VRAM:])
            if bool(trace)!=key.endswith("-watch"): raise ValueError("missing or unexpected shading history")
            if trace and result[key[:-6]]["sha256"]!=digest: raise ValueError(f"{key}: probe changed rendering")
            if key in ("original","serial") and digest!=result["builtin"]["sha256"]:
                raise ValueError(f"{key}: control changed")
            word=lambda buf:buf[offset:offset+4].hex()
            info=dict(sha256=digest,bytes=len(changes),words=len({i//4 for i in changes}),
                      first=changes[:1],channels=dict(Counter(i%4 for i in changes)),expected=word(expected),actual=word(data))
            print(key,info,flush=True)
            if trace:
                row=next(r for r in reversed(trace) if r["written"])
                print("last write",{k:row[k] for k in ("xy","flags","stq","frac","tex","output")},flush=True)
            result[key]=dict(**info,trace=trace,changed_words=sorted({4*(i//4) for i in changes}))
    return dict(apk=APK,offset=offset,shader=hashlib.sha256(src.encode()).hexdigest(),stream=meta["stream"],arms=result)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wgpu",type=Path)
    parser.add_argument("ref",type=Path)
    parser.add_argument("--offset",type=lambda s:int(s,0),default=OFFSET)
    args=parser.parse_args()
    engine=Path("engine").resolve()
    binary=build(engine,args.wgpu.resolve(),Path("ordered-host").resolve(),diagnostic=first_picture,name="first-picture")
    result=probe(binary,args.ref,(engine/"runtime/src/gs/gpu/gs.wgsl").read_text(),args.offset)
    suffix="" if args.offset==OFFSET else f"-{args.offset}"
    (binary.parent/f"first-picture{suffix}.json").write_text(json.dumps(result,indent=2)+"\n")
