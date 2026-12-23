// Optional follow-up in the private rig. Limit only the guest producer thread,
// after its workers have started. Never write clock or system policy controls.
#pragma once
#include "floor_probe.hpp"
#include <cerrno>
#include <fcntl.h>
#include <unistd.h>

namespace floor_probe {
inline int requested=-2;
inline cpu_set_t saved_mask{};
inline bool pinned=false;
struct Frequency {
    I field=0;
    int core=-1,mid=-1,prime=-1;
    U wait_cpu=0;
};
inline Frequency frequencies[max_fields-100+1];
inline U main_wait_cpu=0;
inline int current_khz(const char* path){
    const int fd=open(path,O_RDONLY|O_CLOEXEC);
    if(fd<0) return -1;
    char text[32]{};
    const auto n=::read(fd,text,sizeof text-1);
    close(fd);
    return n>0?std::atoi(text):-1;
}
inline void placement(I f){
    if(requested==-2) return;
    if(f==first-40 && requested>=0){
        cpu_set_t mask;
        CPU_ZERO(&mask);
        CPU_SET(requested,&mask);
        int rc=sched_getaffinity(0,sizeof saved_mask,&saved_mask);
        if(rc<0){fail("get-affinity-errno",f,errno);return;}
        unsigned allowed=0;
        for(int i=0;i<8;++i) if(CPU_ISSET(i,&saved_mask)) allowed|=1u<<i;
        std::fprintf(stderr,"[floor-mask] get=%d allowed=%02x core=%d requested=%d\n",
                     rc,allowed,sched_getcpu(),requested);
        if(!CPU_ISSET(requested,&saved_mask)){fail("core-unavailable",f,allowed);return;}
        if(sched_setaffinity(0,sizeof mask,&mask)<0){fail("set-affinity-errno",f,errno);return;}
        pinned=true;
    }
    if(f>=first && f<=last-100){
        auto& row=frequencies[f-first];
        row.field=f;
        row.core=sched_getcpu();
        row.wait_cpu=main_wait_cpu;
        if(requested>=0 && (!pinned || row.core!=requested)) fail("placement",f,row.core);
        if((f-first)%4==0){
            row.mid=current_khz("/sys/devices/system/cpu/cpufreq/policy3/scaling_cur_freq");
            row.prime=current_khz("/sys/devices/system/cpu/cpufreq/policy7/scaling_cur_freq");
        }
    }
    if(pinned && (f==last-1 || bad)){
        if(sched_setaffinity(0,sizeof saved_mask,&saved_mask)<0) fail("restore-affinity-errno",f,errno);
        pinned=false;
    }
}
inline bool save_placement(const std::string& dir){
    if(requested==-2) return true;
    if(pinned || bad) return false;
    std::ofstream out(dir+"/floor-placement.txt");
    for(auto& row:frequencies) if(row.field)
        out<<row.field<<' '<<requested<<' '<<row.core<<' '<<row.mid<<' '<<row.prime<<' '<<row.wait_cpu<<'\n';
    out.close();
    return bool(out);
}
}
