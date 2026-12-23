// Private TOCA probe. The game writes only the original stereo SPU2 batches.
// The optional endpoint challenge begins after the game detaches its sink.
#pragma once
#include <aaudio/AAudio.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <string>
#include <thread>

namespace toca_sound {
using I=std::int64_t;
inline int mode=0;
inline bool detail=false;
#ifdef TOCA_CLIO
constexpr unsigned first=7700,rate_hz=60;
#elif defined(TOCA3)
constexpr unsigned first=5400,rate_hz=60;
#else
constexpr unsigned first=8700,rate_hz=50;
#endif
#ifdef TOCA_MINUTE
constexpr unsigned last=first+rate_hz*60;
#else
constexpr unsigned last=first+1000;
#endif
#ifdef TOCA_ENDURANCE
// The same binary first qualifies a minute on the longer grid. Only
// the clean, audible run may request the full 20-minute interval.
constexpr unsigned capacity_field=first+rate_hz*1200;
inline unsigned end_field=last;
#else
constexpr unsigned capacity_field=last,end_field=last;
#endif
inline I now(){
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
struct Counts {
    I calls=0,frames=0,accepted=0,shorts=0,errors=0,ns=0,active=0;
    I first_write=0,last_write=0,longest_gap=0;
};
struct Sample {
    int phase,index;
    Counts counts;
    I written,read,xruns,state,before,status,position,timestamp,after;
};
inline Counts game;
inline std::array<Sample,last-first+256> samples{};
inline size_t used=0;
inline bool invalid=false;
inline int rate,channels,format,burst,capacity,buffer,performance,sharing,device;
inline void mark(AAudioStream* stream,int phase,int index,const Counts& counts){
    if(used==samples.size()){invalid=true;return;}
    auto& r=samples[used++];
    r.phase=phase;
    r.index=index;
    r.counts=counts;
    r.written=AAudioStream_getFramesWritten(stream);
    r.read=AAudioStream_getFramesRead(stream);
    r.xruns=AAudioStream_getXRunCount(stream);
    r.state=AAudioStream_getState(stream);
    r.before=now();
    r.status=AAudioStream_getTimestamp(stream,CLOCK_MONOTONIC,&r.position,&r.timestamp);
    r.after=now();
}
inline void start(AAudioStream* stream){
    rate=AAudioStream_getSampleRate(stream);
    channels=AAudioStream_getChannelCount(stream);
    format=AAudioStream_getFormat(stream);
    burst=AAudioStream_getFramesPerBurst(stream);
    capacity=AAudioStream_getBufferCapacityInFrames(stream);
    buffer=AAudioStream_getBufferSizeInFrames(stream);
    performance=AAudioStream_getPerformanceMode(stream);
    sharing=AAudioStream_getSharingMode(stream);
    device=AAudioStream_getDeviceId(stream);
    mark(stream,0,0,game);
}
inline void push(AAudioStream* stream,const int16_t* pcm,size_t frames){
    auto& a=game;
    const I t=now();
    const auto n=AAudioStream_write(stream,pcm,frames,5000000);
    const I done=now();
    if(frames!=32) invalid=true;
    if(!a.first_write) a.first_write=t;
    if(a.last_write) a.longest_gap=std::max(a.longest_gap,t-a.last_write);
    a.last_write=done;
    a.ns+=done-t;
    ++a.calls;
    a.frames+=frames;
    if(n<0) ++a.errors;
    else { a.accepted+=n; a.shorts+=size_t(n)!=frames; }
    // Record only whether the batch contains signal, never the PCM.
    for(size_t i=0;i<frames*2;++i) if(pcm[i]){++a.active;break;}
}
inline void field(AAudioStream* stream,unsigned f){
    if(f==first || f==end_field || (f>first && f<end_field && (detail || (f-first)%(60*rate_hz)==0))){
        mark(stream,1,f,game);
        game.first_write=game.longest_gap=0;
    }
}
inline void challenge(AAudioStream* stream){
    // Standalone silence at the endpoint's blocking rate, then no writes,
    // then recovery. Never include these samples in the steering window.
    Counts test;
    const int16_t silence[64]{};
    for(int phase:{2,3,4}){
        mark(stream,phase,0,test);
        for(int i=1;i<=(phase==3?12:75);++i){
            if(phase==3) std::this_thread::sleep_for(std::chrono::milliseconds(20));
            else for(int j=0;j<30;++j){
                const auto t=now();
                const auto n=AAudioStream_write(stream,silence,32,50000000);
                test.ns+=now()-t;
                ++test.calls;
                test.frames+=32;
                if(n<0) ++test.errors;
                else {test.accepted+=n;test.shorts+=n!=32;}
            }
            mark(stream,phase,i,test);
        }
    }
}
inline bool finish(AAudioStream* stream,const std::string& folder){
    if(!stream || !used || samples[used-1].phase!=1 || samples[used-1].index!=end_field) return false;
    if(detail) challenge(stream);
    std::ofstream out(folder+"/toca-sound.txt");
    out<<"S 1 "<<first<<' '<<end_field<<' '<<detail<<' '<<rate<<' '<<channels<<' '<<format<<' '
       <<burst<<' '<<capacity<<' '<<buffer<<' '<<performance<<' '<<sharing<<' '<<device<<'\n';
    for(size_t i=0;i<used;++i){
        const auto& r=samples[i];
        const auto& a=r.counts;
        out<<"A "<<r.phase<<' '<<r.index<<' '<<a.calls<<' '<<a.frames<<' '<<a.accepted
           <<' '<<a.shorts<<' '<<a.errors<<' '<<a.ns<<' '<<a.active<<' '<<a.first_write<<' '
           <<a.last_write<<' '<<a.longest_gap<<' '<<r.written<<' '<<r.read<<' '<<r.xruns
           <<' '<<r.state<<' '<<r.before<<' '<<r.status<<' '<<r.position<<' '<<r.timestamp<<' '<<r.after<<'\n';
    }
    out.close();
    return !invalid && bool(out);
}
}
