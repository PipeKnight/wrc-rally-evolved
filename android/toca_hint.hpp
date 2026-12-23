// Private serial producer probe. The system chooses placement and frequencies.
// Resolve API 33 dynamically to preserve the pilot's API 28 loading contract.
#pragma once
#include <array>
#include <cstdint>
#include <cstdio>
#include <dlfcn.h>
#include <sched.h>
#include <unistd.h>

struct APerformanceHintManager;
struct APerformanceHintSession;

namespace toca_hint {
using Manager=APerformanceHintManager;
using Session=APerformanceHintSession;
using Time=std::int64_t;
inline bool enabled=false;

struct Api {
    Manager* (*manager)()=nullptr;
    Session* (*create)(Manager*,const std::int32_t*,std::size_t,Time)=nullptr;
    Time (*rate)(Manager*)=nullptr;
    int (*report)(Session*,Time)=nullptr;
    void (*close)(Session*)=nullptr;

    static Api resolve(){
        // libandroid is already a required dependency for ANativeWindow.
        return {reinterpret_cast<decltype(manager)>(dlsym(RTLD_DEFAULT,"APerformanceHint_getManager")),
                reinterpret_cast<decltype(create)>(dlsym(RTLD_DEFAULT,"APerformanceHint_createSession")),
                reinterpret_cast<decltype(rate)>(dlsym(RTLD_DEFAULT,"APerformanceHint_getPreferredUpdateRateNanos")),
                reinterpret_cast<decltype(report)>(dlsym(RTLD_DEFAULT,"APerformanceHint_reportActualWorkDuration")),
                reinterpret_cast<decltype(close)>(dlsym(RTLD_DEFAULT,"APerformanceHint_closeSession"))};
    }
};

struct Work {
    Time start,duration,before,after;
    int core;
};

template<unsigned Checkpoint,unsigned Last,unsigned Hz>
struct Producer {
    static_assert(Last>Checkpoint && (Hz==50 || Hz==60));
    // Leave one millisecond for the callback tail and scheduling before the next field.
    static constexpr Time target=1000000000/Hz-1000000;
    static inline std::array<Work,Last-Checkpoint> work{};
    const std::int32_t tid=gettid();
    const bool active,on;
    Api api{};
    Session* session=nullptr;
    Time preferred=0,start=0;
    unsigned used=0,sent=0;
    bool bad=false,finished=false;

    Producer(bool active,bool on,Api (*resolve)()=Api::resolve):active(active),on(on){
        if(!active || !on) return;
        bad=true;
        api=resolve();
        if(!api.manager || !api.create || !api.rate || !api.report || !api.close) return;
        Manager* manager=api.manager();
        if(!manager || (preferred=api.rate(manager))<=0) return;
        session=api.create(manager,&tid,1,target);
        bad=!session;
    }
    Producer(const Producer&)=delete;
    Producer& operator=(const Producer&)=delete;
    ~Producer(){ if(session) api.close(session); }

    // The first field starts at ps2::run. Subsequent fields start AFTER sleep_until.
    void begin(Time now){
        if(!active || bad) return;
        if(finished || start || now<=0 || used>=work.size() || (used && now<work[used-1].after)) bad=true;
        else start=now;
    }
    void complete(unsigned field,Time end,Time (*now)()){
        if(!active || bad) return;
        if(finished || !start || used>=work.size() || field!=Checkpoint+used+1 || tid!=gettid() || end<=start){
            bad=true;
            return;
        }
        Work& r=work[used];
        r={start,end-start,now(),0,sched_getcpu()};
        if(end>r.before || r.core<0 || (on && api.report(session,r.duration)!=0)){
            bad=true;
            return;
        }
        r.after=now();
        if(r.after<r.before) bad=true;
        sent+=on;
        start=0;
        ++used;
    }
    bool finish(std::FILE* out){
        if(!active) return true;
        if(finished) return false;
        finished=true;
        if(session){
            api.close(session);
            session=nullptr;
        }
        if(bad || tid!=gettid() || start || used!=work.size() || sent!=(on?used:0)) return false;
        if(std::fprintf(out,"[toca-hint] %u %d %lld %lld %u %u\n",unsigned(on),tid,
                        (long long)target,(long long)preferred,used,sent)<0) return false;
        for(unsigned i=0;i<used;++i){
            const auto& r=work[i];
            if(std::fprintf(out,"[hint-work] %u %lld %lld %lld %lld %d\n",Checkpoint+i+1,
                            (long long)r.start,(long long)r.duration,(long long)r.before,(long long)r.after,r.core)<0)
                return false;
        }
        return true;
    }
};
}
