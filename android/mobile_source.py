"""Correlate raw VIF1 source and decoded strips. Never replace a live output."""
from pathlib import Path
import sys
import mobile_batch
import mobile_checkpoint
from profile_frontend import once

def generate(base,out,game):
    mobile_batch.generate(base,out,game)
    gpu=out/"gpu.cpp"
    code=gpu.read_text()
    scope="namespace ps2::gs::gpu {"
    code=once(code,scope,'#include "mobile_geometry_gpu.hpp"\n'+scope)
    submit="void submit(WGPUTextureView present_view = nullptr) {"
    code=once(code,submit,submit+"\n    mobile_geometry::arena.sync(g_device,g_queue);")
    gpu.write_text(code)
    mobile_checkpoint.patch(game,Path(__file__).parent,out)
    start={"wrc":14320,"sega":10820,"toca2":6500,"toca3":6100,"rre":6310}[game]
    header=f'#define SOURCE_FIRST {start}\n#include "mobile_source.hpp"\n'
    if game=="wrc":
        header="#define SOURCE_MATRIX_OFFSET 149u\n"+header
    vu=(base/"vu_micro.cpp").read_text()
    a="    g_chaining = true;"
    vu=once(vu,a,a+"""
    const auto& original=g_entries[(pc&16383u)>>3];
    mobile_source::cache.begin(frame_count(),pc,g_top,g_itop,
                               original.generation==g_generation[1]?original.key:0,
                               &g_vu1.vf[0],g_vu1_mem);""")
    b="        q += body;\n        count += body;\n        done = eop;"
    vu=once(vu,b,"""        if (mobile_source::cache.active && q+body<=qwords)
            mobile_source::cache.packet(tag,u.data+(q-1)*16+8,u.data+q*16,nloop);
"""+b)
    step="                e.function(g_vu1, g_vu1_mem);"
    vu=once(vu,step,"""                if (mobile_source::cache.active) {
                    ++mobile_source::cache.entries[e.key];
                }
"""+step)
    vif=(base/"vif.cpp").read_text()
    anchor="    const std::uint32_t components = vn + 1;\n    const std::uint32_t bits = element_bits(vl);"
    vif=once(vif,anchor,anchor+"""
    if (unit==1 && !dry) mobile_source::cache.input(ps2::frame_count(),cmd,data,unpack_words(cmd,u,num),u.mode,wl,cl);""")
    for name,file in (("vu_micro",vu),("vif",vif)):
        (out/(name+".cpp")).write_text(header+file)

if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
