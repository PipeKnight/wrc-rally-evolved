// Profile only. Read CPU placement at both vblank and present; do not change affinity.
#pragma once
#include "toca_sound.hpp"
#include <cstdlib>
#include <fcntl.h>
#include <sched.h>
#include <unistd.h>

namespace toca_cpu {
#ifdef TOCA_CLIO
constexpr unsigned checkpoint=7100;
#else
constexpr unsigned checkpoint=toca_sound::rate_hz==50 ? 8000 : 5100;
#endif
struct Record {
    long long wall=0,cpu=0;
    int core=-1,mid=-1,prime=-1;
};
using Journal=std::array<Record,toca_sound::last-checkpoint>;
inline Journal producer,renderer;

inline int khz(const char* path){
    const int fd=open(path,O_RDONLY|O_CLOEXEC);
    if(fd<0) return -1;
    char text[32]{};
    const auto n=read(fd,text,sizeof text-1);
    close(fd);
    return n>0 ? std::atoi(text) : -1;
}

inline void sample(Journal& rows,unsigned f){
    if(!toca_sound::detail || f<=checkpoint || f>toca_sound::last) return;
    auto& r=rows[f-checkpoint-1];
    r.wall=toca_sound::now();
    timespec t{};
    if(!clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t)) r.cpu=t.tv_sec*1000000000LL+t.tv_nsec;
    r.core=sched_getcpu();
    if(f%8==0){
        r.mid=khz("/sys/devices/system/cpu/cpufreq/policy3/scaling_cur_freq");
        r.prime=khz("/sys/devices/system/cpu/cpufreq/policy7/scaling_cur_freq");
    }
}

inline bool finish(const std::string& path){
    std::ofstream out(path+"/toca-cpu.txt");
    for(unsigned i=0;i<producer.size();++i){
        out<<i+checkpoint+1;
        for(const auto* r:{&producer[i],&renderer[i]}){
            if(!r->wall || !r->cpu || r->core<0) return false;
            out<<' '<<r->wall<<' '<<r->cpu<<' '<<r->core<<' '<<r->mid<<' '<<r->prime;
        }
        out<<'\n';
    }
    out.close();
    return bool(out);
}
}
