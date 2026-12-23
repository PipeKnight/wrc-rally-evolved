// Offline only. Find possible race clocks from two manually read HUD anchors.
// Retain only values tracking the whole drive, never a copy of guest RAM.
#pragma once
#include <bit>
#include <iomanip>

namespace toca_timer {
constexpr unsigned first=rig::hz==50 ? 8700 : 5400;
constexpr double hud=rig::hz==50 ? 11.76 : 196.59;
struct Candidate {
    unsigned address,scale;
    bool floating;
    std::vector<std::uint32_t> samples;
};
inline std::uint32_t word(unsigned address){
    std::uint32_t v;
    std::memcpy(&v,ps2::g_ram+address,sizeof v);
    return v;
}
inline double number(std::uint32_t v,bool floating){
    return floating ? double(std::bit_cast<float>(v)) : double(v);
}
inline void observe(unsigned f,unsigned last){
    if(f<first) return;
    static std::vector<Candidate> clocks;
    if(f==first){
        for(unsigned addr=0;addr<ps2::kRamSize;addr+=4){
            const auto v=word(addr);
            for(bool floating:{false,true}){
                const double val=number(v,floating);
                if(!(val>hud-.25 && val<(hud+.25)*1000000)) continue;
                for(unsigned scale:{1u,rig::hz,100u,120u,1000u,10000u,65536u,1000000u}){
                    if(std::abs(val/scale-hud)<.25) clocks.push_back({addr,scale,floating,{}});
                }
            }
        }
    }
    std::erase_if(clocks,[f](Candidate& c){
        const auto v=word(c.address);
        const double current=number(v,c.floating)/c.scale;
        if(!c.samples.empty()){
            const auto start=number(c.samples.front(),c.floating)/c.scale;
            const auto previous=number(c.samples.back(),c.floating)/c.scale;
            if(!(current>=previous && std::abs(current-start-double(f-first)/rig::hz)<.095)) return true;
        }
        c.samples.push_back(v);
        return false;
    });
    if(f!=last) return;
    std::ofstream out("clock-candidates.txt");
    out<<first<<' '<<last<<' '<<rig::hz<<' '<<clocks.size()<<'\n';
    for(const auto& c:clocks){
        out<<c.address<<' '<<c.scale<<' '<<c.floating;
        for(auto v:c.samples) out<<' '<<v;
        out<<'\n';
    }
    out.close();
    if(!out) std::abort();
}
}
