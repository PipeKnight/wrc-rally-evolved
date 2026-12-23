"""Stage WRC command attribution without changing shaders, shape data or GIF traffic."""
from profile_frontend import once
from pilot_gs import alternate_wrc


HEADER='#include "wrc_cost.hpp"\n'


def gpu(code):
    code=once(code,"frame_count() >= g_profile_from && frame_count() < g_profile_to",
              "wrc_cost::active()")
    anchor="            while (info < g_command_info.size() && g_command_info[info].index < i) ++info;"
    code=once(code,anchor,anchor+r"""
            std::fprintf(g_profile_out,"%u %llu %zu %llu %llu %u %u %u ",
                wrc_cost::field,(unsigned long long)g_serial,g_commands.size(),
                (unsigned long long)t[i*2],(unsigned long long)t[i*2+1],
                unsigned(g_commands[i].native32),unsigned(g_commands[i].native_tri),unsigned(g_commands[i].mip));""")
    anchor="\n    b.prims.append(rec, kPrimWords);"
    code=once(code,anchor,anchor+"\n    if(wrc_cost::mode==1 && wrc_cost::active()) ++wrc_cost::shapes;")
    anchor="    finish_tiles(true);  // the helper's lists go into the arena before it is measured, copied or uploaded"
    code=once(code,anchor,anchor+"\n    if(wrc_cost::mode==1 && wrc_cost::active()) ++wrc_cost::submits;")
    return HEADER+code+r"""
namespace ps2::gs::gpu {
bool close_cost(){
    if(!g_profile_out || !g_profile_queries || !g_timestamps || !(pilot_tick_ns>0)) return false;
    std::fprintf(stderr,"[wrc-gpu] first=%u tick=%.12g\n",wrc_cost::first,pilot_tick_ns);
    return !std::fclose(g_profile_out);
}
}
bool wrc_cost::close_gpu(){return ps2::gs::gpu::close_cost();}
"""


def instrument(out):
    p=out/"gpu.cpp"
    p.write_text(gpu(p.read_text()))
    p=out/"gs_stream.hpp"
    code=once(p.read_text(),'        auto initial=load("/gs-begin.bin",16<<20);',"""
        wrc_cost::first=range.first==14300 ? 14320 : 14460;
        check(range.from+4<=wrc_cost::first && wrc_cost::first+8<=range.end,"uncovered profile window");
        auto initial=load("/gs-begin.bin",16<<20);""")
    code=once(code,"                marker=h.arg0;","                marker=h.arg0;\n                wrc_cost::field=marker;")
    anchor="                gif::render(h.arg0,p,h.arg1);"
    code=once(code,anchor,"""                if(wrc_cost::mode==1 && wrc_cost::active()){
                    wrc_cost::Timer timer(h.arg0,h.arg1);
                    gif::render(h.arg0,p,h.arg1);
                    timer.finish();
                }else gif::render(h.arg0,p,h.arg1);""")
    p.write_text(HEADER+code)
    p=out/"game.cpp"
    anchor="    bool ok=gs_probe::replay(path,validate,stop) && wrc_matrix::report(false);"
    code=once(p.read_text(),anchor,"""    if(!validate || stop || wrc_matrix::mode!=3 || !wrc_cost::begin(path)) return false;
"""+anchor+"""
    ok=ok && wrc_cost::finish(path);""")
    p.write_text(HEADER+code+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_wrcCost(JNIEnv*,jobject,jint mode){
    wrc_cost::mode=mode;
}
""")
    p=out/"Probe.java"
    anchor="    private native void placement(int core);"
    code=once(alternate_wrc(p.read_text()),anchor,anchor+"\n    private native void wrcCost(int mode);")
    anchor="            wrcMatrix(matrix,verify);"
    p.write_text(once(code,anchor,anchor+"""
            if(!"verify".equals(args.getString("gsReplay"))) throw new IllegalArgumentException("require oracle replay");
            wrcCost(Integer.parseInt(args.getString("wrcCost")));"""))
