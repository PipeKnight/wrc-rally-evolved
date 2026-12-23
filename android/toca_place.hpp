// Private comparison on SM8550. Restrict only the EE producer, after the
// renderer and AAudio have started. Leave system clocks and policy alone.
#pragma once
#include "toca_cpu.hpp"
#include <cstdio>

namespace toca_place {
inline bool prime=false;

struct Producer {
    cpu_set_t saved{};
    unsigned allowed=0;
    bool changed=false,bad=false;
    unsigned next=toca_cpu::checkpoint+1;
    std::array<char,toca_sound::last-toca_cpu::checkpoint+1> cores{};

    static unsigned mask(const cpu_set_t& set){
        unsigned value=0;
        for(unsigned i=0;i<8;++i) if(CPU_ISSET(i,&set)) value|=1u<<i;
        return value;
    }
    static bool current(unsigned expected){
        cpu_set_t set{};
        return !sched_getaffinity(0,sizeof set,&set) && mask(set)==expected &&
               CPU_COUNT(&set)==__builtin_popcount(expected);
    }
    Producer(){
        if(!toca_sound::mode) return;
        bad=true;
        if(sched_getaffinity(0,sizeof saved,&saved)) return;
        allowed=mask(saved);
        if(!(allowed&128) || !(allowed&127) || !current(allowed)) return;
        if(prime){
            cpu_set_t only{};
            CPU_SET(7,&only);
            if(sched_setaffinity(0,sizeof only,&only)) return;
            changed=true;
            if(!current(128)) return;
        }
        bad=false;
    }
    void observe(unsigned field){
        if(!toca_sound::mode || bad) return;
        int core=sched_getcpu();
        if(field!=next || field>toca_sound::last || core<0 || core>7 ||
           !(allowed&(1u<<core)) || (prime && core!=7)){
            bad=true;
            return;
        }
        cores[field-toca_cpu::checkpoint-1]=char('0'+core);
        ++next;
    }
    bool restore(){
        if(changed && sched_setaffinity(0,sizeof saved,&saved)) return false;
        changed=false;
        return current(allowed);
    }
    bool finish(){
        if(!toca_sound::mode) return true;
        bool ok=!bad && current(prime?128:allowed) && next==toca_sound::last+1;
        if(!restore() || !ok) return false;
        return std::fprintf(stderr,"[toca-place] %u %u %u %u %s\n",toca_cpu::checkpoint+1,
                            next-1,unsigned(prime),allowed,cores.data())>0;
    }
    ~Producer(){ if(changed) restore(); }
};
}
