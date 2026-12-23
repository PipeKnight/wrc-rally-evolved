"""Stage an instrumented WRC replay, with an independent 1 MiB GPU target."""
import subprocess

from profile_frontend import once


def shader(code):
    # Each 8-bit plane is a union of classes. RGB masks are evaluated after
    # alpha testing. Z writes do not imply that the color also survived.
    anchor="var<private> pix_zl: Loc;"
    code=once(code,anchor,anchor+"""
@group(0) @binding(8) var<storage, read_write> markers: array<atomic<u32>>;
var<private> marker_bits: u32;
var<private> marker_pixel: u32;
""")
    anchor="        if (NATIVE32 == 2u) {"
    code=once(code,anchor,"""        let marker = data[p+1u];
        marker_bits = (marker >> 16u) & 255u;
        marker_pixel = u32(y)*512u + u32(x);
        if ((marker & 0x80000000u) != 0u) { continue; }
"""+anchor)
    start=code.index("fn early(")
    anchor="    if (has(s, F_ZTE)) {"
    i=code.index(anchor,start)
    code=code[:i]+"""    if (marker_bits != 0u) { atomicOr(&markers[marker_pixel],marker_bits); }
"""+code[i:]
    anchor="        write_frame(s, fl, k, u32(r)"
    code=once(code,anchor,"""        if (marker_bits != 0u && mask != 0xffffffffu) {
            let rgb = select(0u,marker_bits,(mask & 0xffffffu) != 0xffffffu);
            atomicOr(&markers[marker_pixel],(marker_bits << 8u) | (rgb << 24u));
        }
"""+anchor)
    anchor="        store(zl, k, z);"
    return once(code,anchor,"""        if (marker_bits != 0u) { atomicOr(&markers[marker_pixel],marker_bits << 16u); }
"""+anchor)


def marker_binding(code,byte_size):
    # Existing group: seven storage buffers, one uniform. The phone enables
    # eight storage buffers per compute stage. Preserve every original size.
    start=code.index("WGPUBindGroup make_group(")
    end=code.index("void rebuild_group()",start)
    block=code[start:end]
    for a,b in (("e[8]","e[9]"),("buffers[8]","buffers[9]"),("g_cache, g_decoded};","g_cache, g_decoded, mark_target};"),
                ("i < 8;","i < 9;"),("d.entryCount = 8;","d.entryCount = 9;")):
        block=once(block,a,b)
    code=code[:start]+"WGPUBuffer mark_target=nullptr;\n"+block+code[end:]
    start=code.index("    WGPUBindGroupLayoutEntry le[8]")
    end=code.index("    g_layout = wgpuDeviceCreateBindGroupLayout",start)
    block=code[start:end]
    for a,b in (("le[8]","le[9]"),("types[8]","types[9]"),("i < 8;","i < 9;"),
                ("ld.entryCount = 8;","ld.entryCount = 9;"),
                ("WGPUBufferBindingType_Storage};","WGPUBufferBindingType_Storage, WGPUBufferBindingType_Storage};")):
        block=once(block,a,b)
    return code[:start]+f"""    if(g_scale!=1 || hw::enabled()) return false;
    mark_target=make_buffer({byte_size},WGPUBufferUsage_Storage | WGPUBufferUsage_CopySrc | WGPUBufferUsage_CopyDst);
    if(!mark_target) return false;
"""+block+code[end:]


def gpu(code):
    code=marker_binding(code,"wrc_marks::pixels*4")
    anchor="    b.only_triangles &= (rec[1] & kKindMask) == 0;"
    code=once(code,anchor,anchor+"\n    wrc_marks::shape(rec,setup);")
    return '#include "wrc_marks.hpp"\n'+code+"""
namespace ps2::gs::gpu {
void read_marks(std::vector<std::uint32_t>& out){
    static const std::vector<std::uint32_t> zeros(wrc_marks::pixels);
    out.resize(zeros.size());
    read_back(mark_target,zeros.size()*4,out.data());
    wgpuQueueWriteBuffer(g_queue,mark_target,0,zeros.data(),zeros.size()*4);
}
}
void wrc_marks::target(std::vector<I>& out){ps2::gs::gpu::read_marks(out);}
"""


def stream(code):
    # The unmodified arm is an ordinary full verification. The other arms
    # restore both GPU arrays from the current oracle picture after each
    # marked field. A reset-only control checks this isolation independently.
    anchor="        auto initial=load(\"/gs-begin.bin\",16<<20);"
    code=once(code,anchor,"""        check(validate && !stop,"markers require isolated validation");
        wrc_marks::begin(path,range.from,range.end);
"""+anchor)
    code=once(code,"                marker=h.arg0;","""                marker=h.arg0;
                wrc_marks::field=marker;""")
    anchor="                gif::render(h.arg0,p,h.arg1);"
    code=once(code,anchor,"""                wrc_marks::message(h.arg0,h.arg1);
                wrc_marks::path_one=h.arg0==1;
"""+anchor+"""
                wrc_marks::path_one=false;
                wrc_marks::require(!wrc_marks::remaining);""")
    anchor='    check_block(vram.data(),vram.size()*4,"VRAM");'
    code=once(code,anchor,'''    if(replaying && wrc_marks::active()){
        wrc_marks::save(vram);
        if(wrc_marks::arm){
            std::vector<I> color(vram.size()),pal(palette.size());
            check(bool(expected.read(reinterpret_cast<char*>(color.data()),color.size()*4)) &&
                  bool(expected.read(reinterpret_cast<char*>(pal.data()),pal.size()*4)),"short marker oracle");
            if(wrc_marks::arm==1) check(color==vram && pal==palette,"reset control differs");
            gpu::write_state(color,1,pal);
            gpu::read_state(vram,scale,palette);
            check(scale==1 && vram==color && pal==palette,"marker restoration failed");
            ++pictures;
            return;
        }
    }
'''+anchor)
    anchor='            check_state("/gs-end.bin");'
    code=once(code,anchor,anchor+"\n            wrc_marks::finish();")
    return '#include "wrc_marks.hpp"\n'+once(code,'return report(validate?"verify":"time");',
        'return report(wrc_marks::arm==2?"omit":wrc_marks::arm==1?"restore":"verify");')


def instrument(base,out):
    p=out/"gpu.cpp"
    p.write_text(gpu(p.read_text()))
    p=out/"gs_stream.hpp"
    p.write_text(stream(p.read_text()))
    source=(base/"gs/gpu/gs.wgsl").read_text()
    obj=subprocess.check_output(["llvm-ar","p","gpu-engine-wrc/libps2runtime.a","gs_wgsl.cpp.o"])
    if obj.count(source.encode()+b"\0")!=1:
        raise ValueError("the WRC shader differs from the pinned runtime")
    (out/"gs_wgsl.cpp").write_text('extern const char kGsShader[]=R"GSW('+shader(source)+')GSW";\n')
