// Private CPU exclusion experiment. The only supported windows are those
// without GS-to-host image transfers. Privileged reads always run normally.
#pragma once
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
#include <zlib.h>
#include <time.h>
#include <sched.h>

namespace floor_probe {
using U=std::uint64_t;
using I=std::uint32_t;
using Byte=std::uint8_t;
enum Mode { Off, Record, Normal, Sink, Parsed };
inline Mode mode=Off;
inline I first=0,last=0,marker=0;
inline bool collecting=false;
inline bool profiling=false;
inline std::atomic<unsigned> interp_pc{0};
// Only the main thread marks a scope. The signal handler only reads it.
inline std::atomic<unsigned> region{0};
inline unsigned long long copy_bytes=0,shadow_words=0;
struct Scope {
    bool on;
    unsigned prev;
    Scope(bool enabled,unsigned tag):on(enabled),prev(0){
        if(on){
            prev=region.load(std::memory_order_relaxed);
            region.store(tag,std::memory_order_relaxed);
        }
    }
    ~Scope(){if(on) region.store(prev,std::memory_order_relaxed);}
};
inline unsigned long long entries=0,fetched=0,guarded=0;
inline std::atomic<bool> bad{false};
inline bool sink(){return collecting && mode>=Sink;}
inline bool in_range(I f){return mode && f>=first-30 && f<last;}
inline I crc(const void* ptr,std::size_t n){
    return crc32(0,static_cast<const Byte*>(ptr),n);
}
inline void fail(const char* item,I field,U index){
    if(!bad.exchange(true)) std::fprintf(stderr,"[floor-error] %s field=%u index=%llu\n",item,field,
                                        static_cast<unsigned long long>(index));
    std::fflush(stderr);
}
inline U time_ns(clockid_t clock){
    timespec t{};
    if(clock_gettime(clock,&t)) return 0;
    return U(t.tv_sec)*1000000000+t.tv_nsec;
}

// Each stream has a single owner. Replays compare in order as they run.
struct Stream {
    std::vector<U> v;
    std::size_t pos=0;
    void put(U value,I f,const char* label){
        if(mode==Record) v.push_back(value);
        else if(pos>=v.size() || v[pos]!=value) fail(label,f,pos);
        ++pos;
    }
    void block(const void* ptr,std::size_t n,I f,const char* label){
        if(!n || bad) return;
        const auto count=(n+7)/8;
        if(mode==Record){
            v.resize(pos+count);
            std::memcpy(v.data()+pos,ptr,n);
        }else if(pos+count>v.size() || std::memcmp(v.data()+pos,ptr,n)){
            std::size_t i=0;
            if(pos+count<=v.size()){
                auto expected=reinterpret_cast<const Byte*>(v.data()+pos);
                while(i<n && expected[i]==static_cast<const Byte*>(ptr)[i]) ++i;
            }
            fail(label,f,i);
        }
        pos+=count;
    }
    bool load(std::ifstream& s){
        U n=0;
        if(!s.read(reinterpret_cast<char*>(&n),8) || n>64u*1024*1024) return false;
        v.resize(n);
        return bool(s.read(reinterpret_cast<char*>(v.data()),8*n));
    }
    void save(std::ofstream& s){
        U n=v.size();
        s.write(reinterpret_cast<const char*>(&n),8);
        s.write(reinterpret_cast<const char*>(v.data()),8*n);
    }
};
inline Stream packets,ops,guest,reads,wire,draws,snapshots;
// Preserve the raw object representation for bytewise host diagnosis. Vertex
// has three unnamed bytes after fog; strip assembly can copy stack padding.
inline std::vector<Byte> raw_gs;
template<class S,class V>
inline void registers(const S& s,I f){
    static_assert(sizeof(S)==2536 && offsetof(S,queue)==364 && offsetof(S,count)==484);
    static_assert(sizeof(V)==40 && offsetof(V,f)==36 && sizeof(s.queue)==3*sizeof(V));
    Byte row[sizeof s];
    std::memcpy(row,&s,sizeof row);
    raw_gs.insert(raw_gs.end(),row,row+sizeof row);
    for(unsigned i=0;i<3;++i)
        std::memset(row+offsetof(S,queue)+i*sizeof(V)+offsetof(V,f)+1,0,3);
    draws.put(crc(row,sizeof row),f,"GS-registers");
}
inline Stream* streams[]={&packets,&ops,&guest,&reads,&wire,&draws,&snapshots};
inline std::string file;
inline I fifo=0,rendered=0;
inline U bytes=0;
constexpr I max_fields=500;
inline void configure(I m,I begin,I limit,const std::string& dir){
    if(begin<30 || limit<=begin+100 || limit-begin>max_fields){
        fail("bad-range",begin,limit);
        return;
    }
    mode=Mode(m);
    first=begin;
    last=limit;
    raw_gs.reserve(2536*(last-first+30));
    file=dir+"/floor-plan.bin";
    if(mode==Record){
        packets.v.reserve(4000000);
        ops.v.reserve(16000000);
        snapshots.v.reserve(10000000);
        return;
    }
    std::ifstream s(file,std::ios::binary);
    for(auto* stream:streams) if(!stream->load(s)){fail("load",0,0);return;}
    if(s.peek()!=EOF) fail("trailing-data",0,0);
}
inline void message(I type,I arg,I words,const Byte* data,I n){
    if(type==5){
        marker=arg;
        collecting=in_range(marker);
    }
    if(!collecting || bad.load(std::memory_order_relaxed)) return;
    if(!((type==5 && !n) || (type==6 && n==48 && arg==marker+1) ||
         (type==1 && arg>=1 && arg<=3 && n==words*16u && n))){
        fail("unsupported-message",marker,type);
        return;
    }
    packets.put((U(type)<<56)|(U(arg)<<32)|n,marker,"message");
    packets.put((U(marker)<<32)|(n?crc(data,n):0),marker,"payload");
    if(type==1) bytes+=n;
    if(type==6) ++rendered;
}
inline void read(I field,U cycles,I addr,U value){
    if(!in_range(field)) return;
    reads.put((U(field)<<32)|addr,field,"read-address");
    reads.put(cycles,field,"read-clock");
    reads.put(value,field,"read-response");
}
inline void poll(I f,const Byte* data,I n){
    if(!in_range(f)) return;
    wire.put((U(f)<<32)|n,f,"SIO2");
    for(I i=0;i<n;i+=8){
        U chunk=0;
        std::memcpy(&chunk,data+i,n-i<8?n-i:8);
        wire.put(chunk,f,"SIO2-data");
    }
}
inline void state(I f,U cycle,U iop,const void* ee,I size,const void* io,I io_size,
                  const Byte* ram,I ram_size,const Byte* iram,I iram_size){
    if(!in_range(f)) return;
    guest.put(f,f,"boundary");
    guest.put(cycle,f,"EE-time");
    guest.put(iop,f,"IOP-time");
    guest.put(size,f,"EE-size");
    guest.put(io_size,f,"IOP-size");
    snapshots.block(ee,size,f,"EE-registers");
    snapshots.block(io,io_size,f,"IOP-registers");
    // Keep full memory scans outside the timing interval.
    if(f==first-20 || f==last-10){
        snapshots.block(ram,ram_size,f,"EE-RAM");
        snapshots.block(iram,iram_size,f,"IOP-RAM");
    }
}
struct Times {
    U cpu=0,wall=0;
    U wait[6]{};
    I core=0;
};
inline Times thread[3][max_fields+1];
inline thread_local Times total;
inline void sample(I role,I f){
    if(!mode || f<first || f>last) return;
    total.cpu=time_ns(CLOCK_THREAD_CPUTIME_ID);
    total.wall=time_ns(CLOCK_MONOTONIC);
    total.core=sched_getcpu();
    thread[role][f-first]=total;
}
inline bool finish(const std::string& dir){
    if(!mode) return true;
    if(rendered!=last-first+30 || fifo || !bytes || !wire.pos) fail("coverage",last,rendered);
    for(auto* stream:streams){
        if(stream==&ops && mode!=Parsed && mode!=Record) continue;
        if(stream->pos!=stream->v.size()) fail("incomplete",last,stream->pos);
    }
    if(!raw_gs.empty()){
        if(raw_gs.size()!=2536*rendered) fail("GS-coverage",last,raw_gs.size());
        std::ofstream s(dir+"/floor-gs.bin",std::ios::binary);
        s.write(reinterpret_cast<const char*>(raw_gs.data()),raw_gs.size());
        s.close();
        if(!s) fail("GS-file",last,raw_gs.size());
    }
    std::fprintf(stderr,"[floor] mode=%u first=%u last=%u fields=%u messages=%zu bytes=%llu ops=%zu guest=%zu reads=%zu wire=%zu draws=%zu snapshots=%zu gs_bytes=%zu fifo=%u invalid=%d\n",
        I(mode),first,last,rendered,packets.pos/2,static_cast<unsigned long long>(bytes),
        ops.pos,guest.pos,reads.pos/3,wire.pos,draws.pos,snapshots.pos*8,raw_gs.size(),fifo,int(bad.load()));
    std::fflush(stderr);
    if(bad) return false;
    if(mode==Record){
        std::ofstream s(file,std::ios::binary);
        for(auto* stream:streams) stream->save(s);
        s.close();
        if(!s) return false;
    }
    std::ofstream out(dir+"/floor-threads.txt");
    for(I role=0;role<3;++role) for(I f=first;f<=last;++f){
        const auto& t=thread[role][f-first];
        if(!t.cpu) continue;
        out<<role<<' '<<f<<' '<<t.wall<<' '<<t.cpu<<' '<<t.core;
        for(auto wait:t.wait) out<<' '<<wait;
        out<<'\n';
    }
    out.close();
    return bool(out);
}
}
