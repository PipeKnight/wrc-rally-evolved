// Private diagnostic only. Both clocks are per-thread, and each boundary
// belongs to that thread's own completed field. Emit offsets after join.
#pragma once
#include "toca_cpu.hpp"
#include <atomic>
#include <cstdio>
#include <dlfcn.h>
#include <elf.h>
#include <signal.h>
#include <sys/ucontext.h>

namespace toca_samples {
using namespace toca_sound;
using Atomic=std::atomic<unsigned>;
static_assert(Atomic::is_always_lock_free);
constexpr unsigned period=2317000,capacity=65536,blocks=(last-first)/100;
struct Boundary { unsigned n,overruns; };
struct Stream {
    Atomic n{0},overruns{0},enabled{0};
    Atomic pc[capacity]{};
    Boundary end[blocks]{};
    timer_t timer{};
    int tid=0;
    unsigned next=first;
    bool armed=false,bad=false;
};
inline Stream streams[2];
inline uintptr_t base=0,lo=0,hi=0;

inline void sample(int,siginfo_t* s,void* raw){
    if(s->si_code!=SI_TIMER || unsigned(s->si_value.sival_int)>1) return;
    auto& d=streams[s->si_value.sival_int];
    if(!d.enabled.load(std::memory_order_relaxed)) return;
    const unsigned i=d.n.fetch_add(1,std::memory_order_relaxed);
    if(i>=capacity) return;
    const auto offset=static_cast<ucontext_t*>(raw)->uc_mcontext.pc-base;
    d.pc[i].store(offset>=lo && offset<hi ? unsigned(offset) : 0u,std::memory_order_relaxed);
    d.overruns.fetch_add(s->si_overrun,std::memory_order_relaxed);
}

inline bool install(){
    Dl_info info{};
    if(!dladdr((void*)&sample,&info)) return false;
    base=reinterpret_cast<uintptr_t>(info.dli_fbase);
    const auto& elf=*reinterpret_cast<const Elf64_Ehdr*>(base);
    const auto headers=reinterpret_cast<const Elf64_Phdr*>(base+elf.e_phoff);
    for(unsigned i=0;i<elf.e_phnum;++i){
        const auto& h=headers[i];
        if(h.p_type==PT_LOAD && (h.p_flags&PF_X)){
            if(hi) return false;
            lo=h.p_vaddr;
            hi=lo+h.p_filesz;
        }
    }
    if(!lo || lo>=hi || hi>0xffffffffu) return false;
    struct sigaction old{},act{};
    if(sigaction(SIGPROF,nullptr,&old) || old.sa_handler!=SIG_DFL) return false;
    act.sa_flags=SA_SIGINFO|SA_RESTART;
    act.sa_sigaction=sample;
    sigemptyset(&act.sa_mask);
    return sigaction(SIGPROF,&act,nullptr)==0;
}

inline void stop(Stream& d){
    d.enabled.store(0);
    if(d.armed && timer_delete(d.timer)) d.bad=true;
    d.armed=false;
}

inline void boundary(unsigned index,unsigned f){
    if(!detail || f<first || f%100) return;
    auto& d=streams[index];
    if(f!=d.next || f>last){ d.bad=true; return; }
    d.next+=100;
    if(f==first){
        static const bool ready=install();
        if(!ready){ d.bad=true; return; }
        d.tid=gettid();
        sigevent ev{};
        ev.sigev_notify=SIGEV_THREAD_ID;
        ev.sigev_notify_thread_id=d.tid;
        ev.sigev_signo=SIGPROF;
        ev.sigev_value.sival_int=index;
        if(timer_create(CLOCK_THREAD_CPUTIME_ID,&ev,&d.timer)){ d.bad=true; return; }
        d.armed=true;
        d.enabled.store(1);
        const itimerspec delta{{0,period},{0,period}};
        if(timer_settime(d.timer,0,&delta,nullptr)){ d.bad=true; stop(d); }
        return;
    }
    if(!d.armed || d.tid!=gettid()){ d.bad=true; return; }
    d.enabled.store(0);
    d.end[(f-first)/100-1]={d.n.load(),d.overruns.load()};
    if(f==last) stop(d);
    else d.enabled.store(1);
}

inline bool finish(){
    for(auto& d:streams){
        if(d.armed){ d.bad=true; stop(d); }
        if(d.bad || d.next!=last+100 || d.n.load()>capacity || d.end[blocks-1].n!=d.n.load()) return false;
    }
    std::fprintf(stderr,"[pc-module] %u %u %u %u %u\n",first,last,period,unsigned(lo),unsigned(hi));
    for(unsigned i=0;i<2;++i){
        const auto& d=streams[i];
        unsigned pos=0,missed=0;
        for(unsigned j=0;j<blocks;++j){
            const auto b=d.end[j];
            std::fprintf(stderr,"[pc-block] %u %d %u %u %u\n",i,d.tid,first+100*j,b.n-pos,b.overruns-missed);
            missed=b.overruns;
            while(pos<b.n){
                char line[320];
                int n=0;
                for(unsigned k=0;k<32 && pos<b.n;++k)
                    n+=std::snprintf(line+n,sizeof(line)-n," %x",d.pc[pos++].load());
                std::fprintf(stderr,"[pc-data]%s\n",line);
            }
        }
    }
    return true;
}
}
