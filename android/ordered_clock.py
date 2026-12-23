"""Time intact TOCA submissions. Record the physical table separately from the selected shader."""
from profile_frontend import once
import wrc_pass_clock


STATE=r"""
namespace ordered_clock {
using I=std::uint32_t;
struct Batch { I marker,serial,index,prims,setups,signature,flags; };
std::vector<Batch> batches;
std::vector<I> uploads;
struct Source { I serial,epoch,offset,pixels; };
std::vector<Source> sources;
I epoch=0;
size_t next_source=0;
size_t consumed=0;
bool active(){
    return ordered_strip::clock_first && ordered_strip::marker()-ordered_strip::clock_first<8;
}
}
"""

CAPTURE=r"""
    if(ordered_clock::active()){
        if(job || g_strips || g_split || lists.strips || g_tile!=8) std::abort();
        using I=std::uint32_t;
        const auto& c=g_commands.back();
        const I flags=I(c.strips) | (I(mip_offset!=~0u)<<1) | (I(c.mip)<<2) |
                      (I(ordered_strip::promoted.batches!=feedback_before)<<4);
        // A cheap join key for repeated diagnostics, not a graphics oracle.
        I hash=2166136261u;
        auto mix=[&](const I* data,size_t n){
            for(size_t i=0;i<n;++i) hash=(hash^data[i])*16777619u;
        };
        mix(b.prims.data(),b.prims.size());
        mix(b.setups.data(),b.setups.size());
        if(mip_offset!=~0u) mix(b.mips.data(),b.mips.size());
        ordered_clock::batches.push_back({ordered_strip::marker(),I(g_serial),I(g_commands.size()-1),
                                        prims,I(b.setups.size()/kSetupWords),hash,flags});
    }
"""

DESCRIPTOR=r"""        I flags=0,prims=0,setups=0,signature=0;
        if(c.pipeline==kRaster){
            const auto& b=ordered_clock::batches.at(ordered_clock::consumed++);
            const auto& param=g_param_records.at(c.param);
            flags=I(c.strips) | (I(param[9]!=~0u)<<1) | (I(c.mip)<<2) | (b.flags&16u);
            if(b.marker!=ordered_strip::marker() || b.serial!=g_serial || b.index!=index || b.flags!=flags)
                throw std::runtime_error("different TOCA command at submit");
            prims=b.prims;
            setups=b.setups;
            signature=b.signature;
        }else if(c.pipeline==kUpload){
            const auto& p=g_param_records.at(c.param);
            auto& dst=ordered_clock::uploads;
            const auto n=size_t(p[1])*(p[3]?16:12);
            if(p[3]>1 || !n || p[0]+n>g_arena.size() || dst.size()+n+3*p[3]*p[1]>(1u<<22))
                throw std::runtime_error("invalid TOCA upload");
            flags=p[3];
            prims=p[1];
            setups=p[2];
            signature=I(dst.size());
            const auto* begin=g_arena.data()+p[0];
            if(!p[3]) dst.insert(dst.end(),begin,begin+n);
            else for(I j=0;j<p[1];++j){
                const auto& q=ordered_clock::sources.at(ordered_clock::next_source++);
                if(q.serial!=g_serial || q.offset!=p[0]+16*j)
                    throw std::runtime_error("unmatched upload source");
                dst.insert(dst.end(),begin+16*j,begin+16*(j+1));
                dst.insert(dst.end(),{q.epoch,q.offset,q.pixels});
            }
        }else if(c.pipeline==kLoadClut || c.pipeline==kDecode){
            const auto& param=g_param_records.at(c.param);
            signature=2166136261u;
            auto mix=[&](const I* p,I n){
                for(I j=0;j<n;++j) signature=(signature^p[j])*16777619u;
            };
            if(c.pipeline==kLoadClut){
                // Word 11 is scratch for the prefix shader. Retain every
                // source word, including repeated loads and both ring slots.
                prims=param[1];
                flags=param[2];
                if(!prims || prims>=kClutSlots || size_t(param[0])+12*prims>g_arena.size())
                    throw std::runtime_error("invalid CLUT command");
                auto* records=g_arena.data()+param[0];
                setups=ordered_strip::plan_prefix(records,prims,kClutSlots,false);
                for(I j=0;j<prims;++j) mix(records+j*12,11);
            }else{
                prims=param[2];
                setups=param[1];
                if(size_t(param[0])+kSetupWords>g_arena.size()) throw std::runtime_error("invalid decode");
                mix(param.data(),3);
                mix(g_arena.data()+param[0],kSetupWords);
            }
        }
        rows.push_back({ordered_strip::marker(),I(g_serial),index++,I(g_commands.size()),I(c.pipeline),
                        c.x,c.y,flags,prims,setups,signature,cursor});"""


def gpu(code):
    a="void flush_batch() {"
    code=once(code,a,STATE+a)
    a="void emit_pre() {"
    code=once(code,a,a+"""
    if(ordered_clock::active() && !g_pre.empty()) ++ordered_clock::epoch;""")
    a="                if(ordered_strip::upload_trial()){"
    code=once(code,a,"""                if(ordered_clock::active()){
                    using I=std::uint32_t;
                    for(I k=0;k<count;++k)
                        ordered_clock::sources.push_back({I(g_serial),ordered_clock::epoch,
                                                          offset+16*k,g_pre[i+k].image_pixels});
                }
"""+a)
    a="    g_shape_params.push_back(param);"
    if code.index(a)<code.index("g_commands.back().mip=3;"):
        raise ValueError("the clock must see the final shader")
    code=once(code,a,CAPTURE+a)
    finish=wrc_pass_clock.journal("ordered",0x31434f54,"ordered_strip::clock_first","ordered_strip::mode",version=22)
    finish=once(finish,"[ordered-clock] first=","[ordered-clock] version=22 first=")
    finish=once(finish,"    out.close();","""    const auto& uploads=ordered_clock::uploads;
    if(!uploads.empty()) out.write(reinterpret_cast<const char*>(uploads.data()),uploads.size()*sizeof(I));
    out.close();""")
    a="    using namespace ss1_clock;"
    finish=once(finish,a,a+"""
    if(ordered_clock::consumed!=ordered_clock::batches.size() || !ordered_clock::consumed) return false;""")
    finish=once(finish,"    using namespace ss1_clock;","""    using namespace ss1_clock;
    if(ordered_clock::next_source!=ordered_clock::sources.size()) return false;""")
    return wrc_pass_clock.gpu(code,descriptor=DESCRIPTOR,finish=finish,enabled="ordered_strip::clock_first",
                              active="ordered_clock::active()")
