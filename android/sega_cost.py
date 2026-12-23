"""Time unmodified Sega dispatches and the actual VRAM-to-staging copy on the same GPU clock."""
from profile_frontend import once


def gpu(code):
    code=once(code,"    WGPUFeatureName features[2];","    WGPUFeatureName features[3];")
    a="    dd.requiredFeatures = features;"
    code=once(code,a,"""    const auto encoder_clock=static_cast<WGPUFeatureName>(WGPUNativeFeature_TimestampQueryInsideEncoders);
    if(!g_timestamps || !wgpuAdapterHasFeature(adapter,encoder_clock)) {
        std::fprintf(stderr,"[sega-cost] encoder timestamps unavailable\\n");
        return false;
    }
    features[dd.requiredFeatureCount++]=encoder_clock;
"""+a)
    a="    if (g_profile_out && g_timestamps && frame_count() >= g_profile_from && frame_count() < g_profile_to) {"
    # Do not set PS2_GPU_PROFILE: it changes tile scheduling and disables
    # the FIFO heuristic. Only substitute the encoding and timestamp stage.
    code=once(code,a,"""    if (sega_writes::active() && g_timestamps) {
        sega_writes::stamp(g_commands,g_param_records);
        sega_cost::period=pilot_tick_ns;
        if(present_view || g_commands.size()>2048) sega_writes::invalid=true;""")
    start=code.index("        std::size_t info = 0;",code.index("void profile_submit("))
    end=code.index("        wgpuBufferUnmap(g_profile_read);",start)
    code=code[:start]+"""        if(!t) sega_writes::invalid=true;
        for(std::uint32_t i=0;t && i<n;++i)
            sega_cost::interval(g_commands[i].pipeline,t+2*i);
"""+code[end:]
    a="    wgpuCommandEncoderCopyBufferToBuffer(enc, source, offset, g_readback, 0, bytes);"
    code=once(code,a,"""    const bool tile=sega_writes::active() && source==g_vram && offset==0x180000 && bytes==8192;
    if(tile && !g_profile_queries) throw std::runtime_error("no preceding GS dispatch");
    if(tile) wgpuCommandEncoderWriteTimestamp(enc,g_profile_queries,0);
"""+a+"""
    if(tile){
        wgpuCommandEncoderWriteTimestamp(enc,g_profile_queries,1);
        wgpuCommandEncoderResolveQuerySet(enc,g_profile_queries,0,2,g_profile_resolve,0);
        wgpuCommandEncoderCopyBufferToBuffer(enc,g_profile_resolve,0,g_profile_read,0,16);
    }""")
    a="    wgpuBufferUnmap(g_readback);\n    if (diagnose && log_slow_readback("
    code=once(code,a,"""    wgpuBufferUnmap(g_readback);
    if(tile){
        done=false;
        wgpuBufferMapAsync(g_profile_read,WGPUMapMode_Read,0,16,cb);
        wait_until(done);
        auto* times=static_cast<const std::uint64_t*>(wgpuBufferGetConstMappedRange(g_profile_read,0,16));
        sega_cost::interval(9,times);
        wgpuBufferUnmap(g_profile_read);
    }
    if (diagnose && log_slow_readback(""")
    return '#include "sega_cost.hpp"\n#include <stdexcept>\n'+code
