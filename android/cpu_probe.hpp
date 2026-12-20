#pragma once
// Local diagnostic APK. Sample *own* two native CPU clocks, not Java, AAudio or the GPU.
#include <atomic>
#include <cstdio>
#include <ctime>
#include <dlfcn.h>
#include <signal.h>
#include <sys/ucontext.h>
#include <unistd.h>
namespace mobile_clock {
struct Samples {
    std::atomic<unsigned> n{0};
    std::atomic<uintptr_t> pcs[16000]{};
    timer_t timer{};
    bool on=false;
};
inline Samples data[2];
static_assert(std::atomic<uintptr_t>::is_always_lock_free && std::atomic<unsigned>::is_always_lock_free);
inline void sample(int,siginfo_t* s,void* raw) {
    if(s->si_code!=SI_TIMER || unsigned(s->si_value.sival_int)>1) return;
    auto& d=data[s->si_value.sival_int];
    auto pos=d.n.fetch_add(1,std::memory_order_relaxed);
    if(pos<16000) d.pcs[pos].store(static_cast<ucontext_t*>(raw)->uc_mcontext.pc,std::memory_order_relaxed);
}
inline bool install() {
    struct sigaction old{}, act{};
    if(sigaction(SIGPROF,nullptr,&old) || old.sa_handler!=SIG_DFL) return false;
    act.sa_flags=SA_SIGINFO|SA_RESTART;
    act.sa_sigaction=sample;
    sigemptyset(&act.sa_mask);
    return sigaction(SIGPROF,&act,nullptr)==0;
}
inline void start(int index) {
    static const bool ready=install();
    if(!ready){std::fprintf(stderr,"[sample] signal unavailable\n");return;}
    auto& d=data[index];
    sigevent ev{};
    ev.sigev_notify=SIGEV_THREAD_ID;
    ev.sigev_notify_thread_id=gettid();
    ev.sigev_signo=SIGPROF;
    ev.sigev_value.sival_int=index;
    if(timer_create(CLOCK_THREAD_CPUTIME_ID,&ev,&d.timer)) {perror("cpu clock");return;}
    itimerspec delta{{0,1123000},{0,1123000}};
    if(timer_settime(d.timer,0,&delta,nullptr)) {perror("cpu timer");timer_delete(d.timer);return;}
    d.on=true;
}
inline void finish(int index) {
    auto& d=data[index];
    if(!d.on) return;
    timer_delete(d.timer);
    d.on=false;
    Dl_info info{};
    if(!dladdr((void*)&sample,&info))return;
    uintptr_t base=(uintptr_t)info.dli_fbase;
    unsigned n=d.n.load();
    if(n>16000)n=16000;
    for(unsigned i=0;i<n;i+=32) {
        char line[400]; int p=0;
        for(unsigned j=i;j<i+32 && j<n;++j) {
            uintptr_t pc=d.pcs[j].load()-base;
            p+=snprintf(line+p,sizeof(line)-p," %lx",(unsigned long)(pc<0x8000000?pc:0));
        }
        std::fprintf(stderr,"[sample-%d]%s\n",index,line);
    }
    std::fprintf(stderr,"[sample] thread=%d count=%u\n",index,n);
}
}
