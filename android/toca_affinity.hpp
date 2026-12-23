// SM8550 producer-only placement, v2. Keep the first failure even when a
// later affinity read or restore also fails. Report after the render join.
#pragma once
#include <array>
#include <cerrno>
#include <cstdio>
#include <sched.h>
#include <unistd.h>

namespace toca_place {
inline bool prime=false;

struct System {
    static int read(cpu_set_t& set){return sched_getaffinity(0,sizeof set,&set);}
    static int write(const cpu_set_t& set){return sched_setaffinity(0,sizeof set,&set);}
    static int core(){return sched_getcpu();}
};

struct Mask {
    unsigned bits=0,count=0;
    int error=0;
    bool matches(unsigned value) const {
        return !error && bits==value && count==unsigned(__builtin_popcount(value));
    }
};

template<unsigned Checkpoint,unsigned Last,class Api=System>
struct Producer {
    const bool active,pin;
    const int tid=gettid();
    cpu_set_t saved{};
    Mask initial,armed,fault,final_set,restored;
    bool changed=false,finished=false;
    unsigned next=Checkpoint+1,field=0;
    const char* cause=nullptr;
    int core=-1,error=0,restore_error=0;
    std::array<char,Last-Checkpoint+1> cores{};

    static Mask read(cpu_set_t* save=nullptr){
        cpu_set_t set{};
        if(Api::read(set)) return {0,0,errno};
        if(save) *save=set;
        Mask m{};
        m.count=CPU_COUNT(&set);
        for(unsigned i=0;i<8;++i) if(CPU_ISSET(i,&set)) m.bits|=1u<<i;
        return m;
    }
    void fail(const char* why,unsigned at,int observed,int err,Mask current){
        if(cause) return;
        cause=why;
        field=at;
        core=observed;
        error=err;
        fault=current;
    }
    Producer(bool active,bool pin):active(active),pin(pin){
        if(!active) return;
        initial=read(&saved);
        if(initial.error || !initial.matches(initial.bits) || !(initial.bits&128) || !(initial.bits&127)){
            fail(initial.error?"get":"allowed",Checkpoint,Api::core(),initial.error,initial);
            return;
        }
        armed=read();
        if(!armed.matches(initial.bits)){
            fail("initial",Checkpoint,Api::core(),armed.error,armed);
            return;
        }
        if(pin){
            cpu_set_t only{};
            CPU_SET(7,&only);
            if(Api::write(only)){
                const int err=errno;
                armed=read();
                fail("set",Checkpoint,Api::core(),err,armed);
                return;
            }
            changed=true;
            armed=read();
            if(!armed.matches(128)) fail("armed",Checkpoint,Api::core(),armed.error,armed);
        }
    }
    Producer(const Producer&)=delete;
    Producer& operator=(const Producer&)=delete;
    ~Producer(){if(changed) Api::write(saved);}

    void observe(unsigned f){
        if(!active || cause) return;
        const int c=Api::core();
        const int err=c<0?errno:0;
        if(f!=next || f>Last) fail("field",f,c,err,read());
        else if(c<0 || c>7) fail("cpu",f,c,err,read());
        else if(!(initial.bits&(1u<<c))) fail("outside",f,c,0,read());
        else if(pin && c!=7) fail("migration",f,c,0,read());
        else cores[next++-Checkpoint-1]=char('0'+c);
    }
    bool finish(bool stopped,FILE* out,void (*log)(const char*)){
        if(finished) return false;
        finished=true;
        if(!active) return true;
        final_set=read();
        if(!final_set.matches(pin?128:initial.bits))
            fail("final",next-1,Api::core(),final_set.error,final_set);
        if(!stopped && next!=Last+1) fail("count",next,Api::core(),0,final_set);
        if(changed){
            if(Api::write(saved)) restore_error=errno;
            else changed=false;
        }
        restored=read();
        if(restore_error || !restored.matches(initial.bits))
            fail(restore_error?"restore":"restored",next-1,Api::core(),
                 restore_error?restore_error:restored.error,restored);
        if(!cause && !stopped && std::fprintf(out,"[toca-place] %u %u %u %u %s\n",
                Checkpoint+1,next-1,unsigned(pin),initial.bits,cores.data())<=0)
            fail("journal",next-1,Api::core(),errno,restored);
        char line[512];
        const int n=std::snprintf(line,sizeof line,
            "affinity-v2 tid=%d request=%d stop=%d next=%u cause=%s field=%u cpu=%d errno=%d "
            "initial=%u:%u:%d armed=%u:%u:%d fault=%u:%u:%d final=%u:%u:%d restore_errno=%d restored=%u:%u:%d",
            tid,pin?7:-1,int(stopped),next,cause?cause:"ok",field,core,error,
            initial.bits,initial.count,initial.error,armed.bits,armed.count,armed.error,
            fault.bits,fault.count,fault.error,final_set.bits,final_set.count,final_set.error,
            restore_error,restored.bits,restored.count,restored.error);
        if(n<=0 || size_t(n)>=sizeof line) return false;
        log(line);
        return !cause && !stopped;
    }
};
}
