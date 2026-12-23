"""Time intact SS1 compute submissions; defer reading diagnostic queries until the replay finishes."""
from profile_frontend import once


DESCRIPTOR=r"""        const I flags=I(c.native32) | (I(c.native_tri!=0)<<1) | (I(c.mip)<<2) | (I(c.strips)<<3);
        rows.push_back({wrc_pass::field,I(g_serial),index++,I(g_commands.size()),I(c.pipeline),
                        c.x,c.y,flags,c.prims,c.setups,c.scene,cursor});"""


PROBE=r"""
namespace ss1_clock {
using I=std::uint32_t;
using U=std::uint64_t;
constexpr I capacity=131072,limit=2048;
WGPUBuffer times=nullptr;
WGPUQuerySet stamps=nullptr;
bool inside=false;
struct Row { I field,serial,index,count,kind,x,y,flags,prims,setups,scene,offset; };
static_assert(sizeof(Row)==48);
std::vector<Row> rows;
I cursor=0,count=0;
void prepare(WGPUPassTimestampWrites& writes){
    count=inside?I(g_commands.size()+1):2;
    if(!g_timestamps || !g_serial || g_serial>0xffffffffu || g_commands.empty() ||
       count>limit || cursor+count>capacity || post::enabled() || g_profile_out)
        throw std::runtime_error("invalid SS1 clock context");
    if(!stamps){
        WGPUQuerySetDescriptor qd=WGPU_QUERY_SET_DESCRIPTOR_INIT;
        qd.type=WGPUQueryType_Timestamp;
        qd.count=limit;
        stamps=wgpuDeviceCreateQuerySet(g_device,&qd);
        times=make_buffer(capacity*8,WGPUBufferUsage_QueryResolve|WGPUBufferUsage_CopySrc);
        if(!stamps || !times) throw std::runtime_error("missing SS1 clock buffer");
        rows.reserve(16384);
    }
    if(!inside){
        writes.querySet=stamps;
        writes.beginningOfPassWriteIndex=0;
        writes.endOfPassWriteIndex=1;
    }
    I index=0;
    for(const auto& c:g_commands){
@descriptor@
    }
}
void resolve(WGPUCommandEncoder enc){
    wgpuCommandEncoderResolveQuerySet(enc,stamps,0,count,times,cursor*8);
    cursor=(cursor+count+31u)&~31u;
}
}
"""

def journal(tag,magic,first,mode,*,version=2):
    source=r"""
namespace ps2::gs::gpu {
bool finish_@tag@_clock(const std::string& path){
    using namespace ss1_clock;
    if(!stamps || !times || !cursor || rows.empty() || !(pilot_tick_ns>0)) return false;
    std::vector<U> t(cursor);
    read_back(times,t.size()*8,t.data());
    wgpuQuerySetRelease(stamps);
    wgpuBufferRelease(times);
    std::ofstream out(path+"/@tag@-clock.bin",std::ios::binary);
    const I head[]={@magic@,@version@,@first@,8,I(@mode@),I(inside),I(rows.size()),cursor};
    const double tick=pilot_tick_ns;
    out.write(reinterpret_cast<const char*>(head),sizeof head);
    out.write(reinterpret_cast<const char*>(&tick),sizeof tick);
    out.write(reinterpret_cast<const char*>(rows.data()),rows.size()*sizeof(Row));
    out.write(reinterpret_cast<const char*>(t.data()),t.size()*8);
    out.close();
    std::fprintf(stderr,"[@tag@-clock] first=%u inside=%u commands=%zu words=%u tick=%.12g invalid=%d\n",
                 @first@,I(inside),rows.size(),cursor,tick,int(!out));
    return bool(out);
}
}
"""
    return (source.replace("@tag@",tag).replace("@magic@",hex(magic)).replace("@first@",first)
            .replace("@mode@",mode).replace("@version@",str(version)))


FINISH=journal("wrc",0x31435357,"wrc_pass::first","wrc_pass::mode")+"""
bool wrc_pass::finish(const std::string& path){return ps2::gs::gpu::finish_wrc_clock(path);}
"""


def gpu(code,*,descriptor=DESCRIPTOR,finish=FINISH,enabled="wrc_pass::clocked",active="wrc_pass::active()"):
    """Keep the original dispatch boundaries; only the journal descriptor is game-specific."""
    a="void submit(WGPUTextureView present_view = nullptr) {"
    code=once(code,a,once(PROBE,"@descriptor@",descriptor)+a)
    code=once(code,"    WGPUFeatureName features[2];","    WGPUFeatureName features[4];")
    a="    dd.requiredFeatures = features;"
    code=once(code,a,"    if("+enabled+"""){
        const auto pass=static_cast<WGPUFeatureName>(WGPUNativeFeature_TimestampQueryInsidePasses);
        const auto enc=static_cast<WGPUFeatureName>(WGPUNativeFeature_TimestampQueryInsideEncoders);
        ss1_clock::inside=wgpuAdapterHasFeature(adapter,pass) && wgpuAdapterHasFeature(adapter,enc);
        if(ss1_clock::inside){
            features[dd.requiredFeatureCount++]=enc;
            features[dd.requiredFeatureCount++]=pass;
        }
    }
"""+a)
    a="    const bool measure = g_timestamps && !g_query_pending"
    code=once(code,a,"    const bool ss1="+active+";\n"+a+" && !ss1")
    a="    if (measure) cd.timestampWrites = &writes;"
    code=once(code,a,a+"""
    if(ss1){
        ss1_clock::prepare(writes);
        if(!ss1_clock::inside) cd.timestampWrites=&writes;
    }""")
    a="    std::uint32_t command_index = 0;\n    for (const Command &c : g_commands) {"
    code=once(code,a,"""    if(ss1 && ss1_clock::inside) wgpuComputePassEncoderWriteTimestamp(pass,ss1_clock::stamps,0);
"""+a)
    a="        wt::Scope s(wt::kDispatch);\n        wgpuComputePassEncoderDispatchWorkgroups(pass, c.x, c.y, 1);"
    code=once(code,a,a+"""
        if(ss1 && ss1_clock::inside) wgpuComputePassEncoderWriteTimestamp(pass,ss1_clock::stamps,command_index);""")
    a="    if (measure) {\n        wgpuCommandEncoderResolveQuerySet(enc, g_queries"
    code=once(code,a,"    if(ss1) ss1_clock::resolve(enc);\n"+a)
    return "#include <stdexcept>\n#include <fstream>\n"+code+finish
