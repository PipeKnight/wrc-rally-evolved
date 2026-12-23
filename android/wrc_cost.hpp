// Separate headless diagnostics. Keep the CPU probe out of the per-dispatch
// GPU profile, which synchronizes at every submit. Neither is a speed trial.
#pragma once
#include <array>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <string>
#include <time.h>
#include <vector>

namespace wrc_cost {
using I=std::uint32_t;
using U=std::uint64_t;
inline I mode=0,field=0,first=0,shapes=0,submits=0;
inline std::vector<std::array<U,8>> packets;
inline std::vector<U> empty;
inline bool active(){return field-first<8;}
inline U stamp(clockid_t type){
    timespec t{};
    if(clock_gettime(type,&t)!=0) return 0;
    return U(t.tv_sec)*1000000000+t.tv_nsec;
}
struct Timer {
    I path,len,at,prior;
    U start,cpu;
    Timer(I p,I n):path(p),len(n),at(shapes),prior(submits),
        start(stamp(CLOCK_MONOTONIC)),cpu(stamp(CLOCK_THREAD_CPUTIME_ID)){}
    void finish(){
        const auto used=stamp(CLOCK_THREAD_CPUTIME_ID)-cpu;
        const auto elapsed=stamp(CLOCK_MONOTONIC)-start;
        packets.push_back({field,path,len,at,shapes-at,submits-prior,used,elapsed});
    }
};
inline bool begin(const std::string& path){
    if(mode==2){
        const auto spec="1,20000,"+path+"/wrc-gpu.txt";
        return !setenv("PS2_GPU_PROFILE",spec.c_str(),1);
    }
    if(mode!=1) return false;
    packets.reserve(150000);
    empty.reserve(4096);
    for(unsigned i=0;i<4096;++i){
        const auto start=stamp(CLOCK_THREAD_CPUTIME_ID);
        empty.push_back(stamp(CLOCK_THREAD_CPUTIME_ID)-start);
    }
    return true;
}
bool close_gpu();
inline bool finish(const std::string& path){
    if(mode==2) return close_gpu();
    if(!first || !shapes || !submits || packets.empty()) return false;
    std::ofstream out(path+"/wrc-cpu.bin",std::ios::binary);
    const I head[]={0x31435057,1,first,8,I(packets.size()),shapes,submits,I(empty.size())};
    out.write(reinterpret_cast<const char*>(head),sizeof head);
    out.write(reinterpret_cast<const char*>(empty.data()),empty.size()*sizeof(U));
    out.write(reinterpret_cast<const char*>(packets.data()),packets.size()*sizeof(packets[0]));
    out.close();
    std::fprintf(stderr,"[wrc-cpu] first=%u packets=%zu shapes=%u submits=%u samples=%zu\n",
                 first,packets.size(),shapes,submits,empty.size());
    return bool(out);
}
}
