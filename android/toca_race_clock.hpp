// Sample the guest race clock on the producer thread, before pacing. Keep the
// binary32 words so the auditor can compare the entire tape with the host.
#pragma once
#include "ps2/memory.hpp"
#include "toca_sound.hpp"
#include <cstring>

namespace toca_race_clock {
#ifdef TOCA3
constexpr unsigned addresses[]={0x0055ae04,0x0055d3a8,0x0055d3f4};
#elif defined(TOCA_ENDURANCE)
constexpr unsigned addresses[]={0x00510480,0x005104b8,0x0152be5c};
#else
constexpr unsigned addresses[]={0x00510480,0x00510484,0x005104b8};
#endif
inline std::uint32_t samples[toca_sound::capacity_field-toca_sound::first+1][3]{};
inline unsigned next=toca_sound::first;
inline bool invalid=false;

inline void observe(unsigned f){
    if(!toca_sound::mode || f<toca_sound::first) return;
    if(f!=next || f>toca_sound::end_field){invalid=true;return;}
    auto& row=samples[f-toca_sound::first];
    for(unsigned i=0;i<3;++i)
        std::memcpy(&row[i],ps2::g_ram+addresses[i],sizeof row[i]);
    ++next;
}

inline bool finish(const std::string& path){
    if(invalid || next!=toca_sound::end_field+1) return false;
    std::ofstream out(path+"/toca-race-clock.txt");
    out<<"T 1";
    for(auto address:addresses) out<<' '<<address;
    out<<'\n';
    for(unsigned field=toca_sound::first;field<next;++field){
        const auto& row=samples[field-toca_sound::first];
        out<<field<<' '<<row[0]<<' '<<row[1]<<' '<<row[2]<<'\n';
    }
    out.close();
    return bool(out);
}
}
