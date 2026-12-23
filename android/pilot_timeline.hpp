// One EE producer and one render consumer. Neither reads the other's trace
// until both have stopped. Ring offsets are absolute, not modulo capacity.
#pragma once
#include <chrono>
#include <cstdint>
#include <fstream>
#include <sched.h>
#include <string>
#include <vector>

namespace timeline {
using U=std::uint64_t;
using I=std::uint32_t;
inline U now(){
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
inline I first=0,flight=2,kib=16,publications=0,held=0;
inline bool group=false;
constexpr I count=106; // four preceding pictures for causal attribution and two following
// World Tour can exhaust the palette slots before the field's final blit.
// Callback addresses must stay valid through the final device poll.
constexpr I capacity=3*count;
inline bool active(I f){return first && f-(first-4)<count;}

struct Post {
    U at,tail,attempt,blocked,resumed,ready;
    I field,type,bytes,arg,pad,capacity;
};
struct Take {
    U at,begin,end,wrap;
    I prims,textured,images,imageBytes;
};
struct Limit {
    U begin,end;
    I picture,pending,core;
};
struct Batch {
    I packet,kind,x,y,prims,tiles,loads,program;
};
struct Pass {
    U acquire,acquired,prepare,written,submit,submitted,complete,ticks[4];
    I field,packet,offset,commands,arena,params,cache,core;
};
inline std::vector<Post> posts;
inline std::vector<Take> takes;
inline std::vector<Limit> limits;
inline std::vector<Batch> batches;
inline Pass passes[capacity]{};
inline I submitted=0,clut_breaks=0;
inline I producer=0,consumer=0;
inline U wrapping=0;
inline double period=0;
inline bool bad=false;
inline Pass *pass=nullptr;
inline Take *current=nullptr;
inline void configure(I f,I depth,I batch,bool groupGif){
    first=f;
    flight=depth;
    kib=batch;
    group=groupGif;
    if(!first) return;
    // Touch pages outside the capture window.
    posts.resize(700000); posts.clear();
    takes.resize(700000); takes.clear();
    batches.resize(100000); batches.clear();
    limits.reserve(count);
}
inline Post* post(U head,U pad,U capacity,U tail,I kind,I arg,I bytes){
    if(kind==5) producer=arg;
    if(!active(producer)) return nullptr;
    posts.push_back({head+pad,tail,now(),0,0,0,producer,kind,bytes,arg,I(pad),I(capacity)});
    return &posts.back();
}
inline void take(I kind,I arg){
    if(kind==5) consumer=arg;
    pass=active(consumer) && submitted<capacity?&passes[submitted]:nullptr;
    if(active(consumer) && !pass) bad=true;
    current=nullptr;
    if(!pass) return;
    takes.push_back({0,now(),0,wrapping});
    current=&takes.back();
    wrapping=0;
}
inline void advance(){
    ++submitted;
    pass=submitted<capacity?&passes[submitted]:nullptr;
}
inline void pop(U at){
    if(!current) return;
    current->at=at;
    current->end=now();
    current=nullptr;
}
template<class T>
bool write(const std::string& path,const T* data,std::size_t n){
    std::ofstream s(path,std::ios::binary);
    s.write(reinterpret_cast<const char*>(data),sizeof(T)*n);
    s.close();
    return s && n;
}
inline bool finish(const std::string& dir){
    if(!first) return true;
    std::fprintf(stderr,"[timeline] first=%u flight=%u batchKiB=%u tick=%.9f posts=%zu takes=%zu commands=%zu group=%d held=%u publications=%u passes=%u palette=%u invalid=%d\n",
        first,flight,kib,period,posts.size(),takes.size(),batches.size(),int(group),held,publications,submitted,clut_breaks,int(bad));
    return write(dir+"/timeline-post.bin",posts.data(),posts.size()) &&
        write(dir+"/timeline-take.bin",takes.data(),takes.size()) &&
        write(dir+"/timeline-limit.bin",limits.data(),limits.size()) &&
        write(dir+"/timeline-batch.bin",batches.data(),batches.size()) &&
        write(dir+"/timeline-pass.bin",passes,submitted);
}
}
