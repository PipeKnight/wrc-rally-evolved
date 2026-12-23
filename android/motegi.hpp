// Private SLUS_207.21 presentation experiment. EE and GPU records are
// disjoint and are read together only after the render worker exits.
#pragma once
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <string>

namespace motegi {
using U=std::uint64_t;
constexpr unsigned first=6300,last=7000,slots=last-first+1;
inline unsigned mode=99,depth=2,current=0;
inline bool detail=false,bad=false;
inline double period=0;
inline U now(){
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
inline bool measured(unsigned f){return first<=f && f<=last;}
inline bool boundary(unsigned f){return f==first || f==last;}
inline unsigned stick(unsigned f){
    if(f>=6551 && f<6563) return 168;
    if(f>=6601 && f<6613) return 88;
    return 128;
}
struct Producer {
    U before,queued,back;
    unsigned pending,done,cap;
};
struct Picture {
    U drain,drained,acquire,acquired,prepare,submit,submitted,present,returned,complete;
    U fence,finished,ticks[4];
    U signature=1469598103934665603ull;
    unsigned width,height,format,scale,status,handoff,commands,draws;
    void add(unsigned v){signature=(signature^v)*1099511628211ull;}
};
struct Sound {
    U calls=0,frames=0,accepted=0,shorts=0,errors=0,ns=0;
    std::int64_t written=0,played=0,xruns=0,state=0;
    std::int64_t status=0,position=0,timestamp=0;
    U before=0,after=0;
};
struct Calibration { U before,after,start,end; };
inline Producer ee[slots]{};
inline Picture pictures[slots]{};
inline Sound sound[2]{},audio{};
inline Calibration anchor[2][5]{};
inline Picture* picture(){
    return measured(current)?&pictures[current-first]:nullptr;
}
inline bool finish(const std::string& folder){
    std::ofstream out(folder+"/motegi.txt");
    for(unsigned f=first;f<=last;++f){
        const auto& p=ee[f-first];
        const auto& r=pictures[f-first];
        out<<"F "<<f<<' '<<p.before<<' '<<p.queued<<' '<<p.back<<' '<<p.pending<<' '<<p.done<<' '<<p.cap
           <<' '<<r.drain<<' '<<r.drained<<' '<<r.acquire<<' '<<r.acquired<<' '<<r.prepare
           <<' '<<r.submit<<' '<<r.submitted<<' '<<r.present<<' '<<r.returned<<' '<<r.complete
           <<' '<<r.fence<<' '<<r.finished<<' '<<r.signature<<' '<<r.width<<' '<<r.height<<' '<<r.format
           <<' '<<r.scale<<' '<<r.status<<' '<<r.handoff<<' '<<r.commands<<' '<<r.draws;
        for(auto t:r.ticks) out<<' '<<t;
        out<<'\n';
    }
    for(unsigned i=0;i<2;++i){
        const auto& a=sound[i];
        out<<"A "<<i<<' '<<a.calls<<' '<<a.frames<<' '<<a.accepted<<' '<<a.shorts<<' '<<a.errors
            <<' '<<a.ns<<' '<<a.written<<' '<<a.played<<' '<<a.xruns<<' '<<a.state
            <<' '<<a.status<<' '<<a.position<<' '<<a.timestamp<<' '<<a.before<<' '<<a.after<<'\n';
        if(detail) for(auto& c:anchor[i])
            out<<"C "<<i<<' '<<c.before<<' '<<c.after<<' '<<c.start<<' '<<c.end<<'\n';
    }
    out.close();
    std::fprintf(stderr,"[motegi] mode=%u depth=%u detail=%d first=%u last=%u tick=%.9f invalid=%d\n",
        mode,depth,int(detail),first,last,period,int(bad || !out));
    return !bad && out && mode<4 && (depth==1 || depth==2);
}
}
