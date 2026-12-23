"""Reconstruct the physical producers of the 16 downloaded words in native GS order."""
import subprocess
from profile_frontend import once
from wrc_marks import marker_binding


HEADER='#include "sega_writes.hpp"\n'


def shader(code):
    # Record even an unchanged masked write. Each event names the command,
    # raster primitive, exact physical address, bit mask, old and new word.
    a="fn store_diff(l: Loc, k: u32, old: u32, value: u32) {"
    code=once(code,a,"""@group(0) @binding(8) var<storage,read_write> witness: array<atomic<u32>>;
var<private> fifo_shape: u32;
var<private> fifo_z: u32;
var<private> fifo_xy: u32;
fn witness_store(l: Loc, value: u32) {
    let delta = l.word - 0x60600u;
    if (delta >= 24u || (delta & 8u) != 0u || prm(63u) == 0u) { return; }
    let i = atomicAdd(&witness[0], 1u);
    if (i >= 65536u) { return; }
    let w = 1u + 8u * i;
    let old = atomicLoad(&vram[l.word]);
    let mask = l.mask << l.shift;
    atomicStore(&witness[w], prm(63u));
    atomicStore(&witness[w+1u], fifo_shape);
    atomicStore(&witness[w+2u], l.word);
    atomicStore(&witness[w+3u], mask);
    atomicStore(&witness[w+4u], old);
    atomicStore(&witness[w+5u], (old & ~mask) | ((value << l.shift) & mask));
    atomicStore(&witness[w+6u], fifo_z);
    atomicStore(&witness[w+7u], fifo_xy);
}
"""+a+"\n    witness_store(l,value);")
    for a,l in (("        atomicStore(&vram[w], value);","l"),
                ("        atomicStore(&vram[l.word], value);","Loc(l.word,0u,0xffffffffu)")):
        code=once(code,a,f"        witness_store({l},value);\n"+a)
    if code.count("&vram[")!=sum(code.count(f"atomic{op}(&vram[") for op in ("Store","Load","Xor")):
        raise ValueError("review VRAM writer set")
    if code.count("atomicXor(&vram[")!=1 or code.count("atomicStore(&vram[")!=2:
        raise ValueError("unexpected physical writer")
    a="        shade_at(p, setups, mips, x, y, k, px, py);"
    code=once(code,a,"""        fifo_shape = 1u + prm(62u) + (p-prims)/PRIM_WORDS;
        fifo_xy = xy;
"""+a)
    a="        store(zl, k, z);"
    return once(code,a,"        fifo_z = 1u;\n"+a+"\n        fifo_z = 0u;")


def provenance(code):
    a="    const bool fresh_batch = b.prims.empty();\n    b.prims.append(rec, kPrimWords);"
    code=once(code,a,a+"\n    sega_writes::shape(rec,setup);")
    a="    g_shape_params.push_back(param);"
    return once(code,a,a+"\n    sega_writes::batch(g_param_records[param],prims);")


def gpu(code):
    code=provenance(marker_binding(code,"sega_writes::words*4"))
    a="    const bool post_writes = async && post::mode() == 1;"
    code=once(code,a,a+"\n    sega_writes::stamp(g_commands,g_param_records);")
    return HEADER+code+"""
namespace ps2::gs::gpu {
void read_witness(std::uint32_t* dst){
    read_back(mark_target,sega_writes::words*4,dst);
}
}
void sega_writes::collect(I* dst){ ps2::gs::gpu::read_witness(dst); }
"""


def instrument(base,out,*,profile=False):
    p=out/"gpu.cpp"
    if profile:
        import sega_cost
        p.write_text(sega_cost.gpu(provenance(p.read_text())))
    else:
        p.write_text(gpu(p.read_text()))
    p=out/"gs_stream.hpp"
    code=once(p.read_text(),'        auto initial=load("/gs-begin.bin",16<<20);',"""
        check(validate && !stop && (range.first==10800 || range.first==11020),"Z24 validation only");
        sega_writes::first=range.first==10800?10820:11020;
        auto initial=load("/gs-begin.bin",16<<20);""")
    a="            ++commands;"
    code=once(code,a,a+"\n            sega_writes::packet=commands;")
    a="                marker=h.arg0;"
    code=once(code,a,a+"\n                sega_writes::field=marker;")
    a='            check_state("/gs-end.bin");'
    if profile:
        p.write_text('#include "sega_cost.hpp"\n'+once(code,a,a+'\n            check(sega_cost::finish(path),"missing GPU intervals");'))
        return
    p.write_text(HEADER+once(code,a,a+'\n            check(sega_writes::finish(path),"missing writer attribution");'))
    source=(base/"gs/gpu/gs.wgsl").read_text()
    obj=subprocess.check_output(["llvm-ar","p","gpu-engine/libps2runtime.a","gs_wgsl.cpp.o"])
    if obj.count(source.encode()+b"\0")!=1: raise ValueError("different pinned shader")
    (out/"gs_wgsl.cpp").write_text('extern const char kGsShader[]=R"GSW('+shader(source)+')GSW";\n')
