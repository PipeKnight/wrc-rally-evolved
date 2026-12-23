// Exercise the real producer/consumer ring with deterministic headers and payloads.
#include "gs/queue.hpp"
#include <array>
#include <cstdlib>
#include <cstring>
#include <thread>

namespace ps2::gs::queue::group { void begin(bool); void flush(); void finish(); }
using namespace ps2::gs::queue;
static void check(bool ok){ if(!ok) std::abort(); }
static auto data(unsigned id){
    std::array<unsigned,256> buf{};
    for(unsigned i=0;i<buf.size();++i) buf[i]=id*2654435761u+i;
    return buf;
}

static void boundaries(){
    auto& q=render();
    auto buf=data(7);
    Header h{};
    const std::uint8_t* p;
    auto take=[&](unsigned type,unsigned a,unsigned b,unsigned n){
        check(q.peek(h,p) && h.type==type && h.arg0==a && h.arg1==b && h.bytes==n);
        check(!n || !std::memcmp(p,buf.data(),n));
        q.pop(h);
    };
    for(unsigned type=kGif;type<=kIdle;type++){
        post(kGif,1,1,buf.data(),16);
        check(!q.peek(h,p));
        post(Type(type),0x201,4,buf.data(),16);
        take(kGif,1,1,16);
        take(type,0x201,4,16);
    }
    post(kGif,2,2,buf.data(),32);
    post(kGif,0x101,0,nullptr,0);
    take(kGif,2,2,32);
    take(kGif,0x101,0,0);
    // A header plus 1008 bytes is exactly 1 KiB.
    for(unsigned i=0;i<16;++i){
        post(kGif,3,63,buf.data(),1008);
        if(i<15) check(!q.peek(h,p));
    }
    for(unsigned i=0;i<16;++i) take(kGif,3,63,1008);
    post(kGif,3,1,buf.data(),16);
    group::flush();
    take(kGif,3,1,16);
    check(q.empty());
}

static void stress(bool grouped){
    auto& q=render();
    constexpr unsigned count=40000;
    std::thread consumer([&]{
        role()=Role::Render;
        Header h{};
        const std::uint8_t* payload;
        for(unsigned id=0;id<count;++id){
            while(!q.peek(h,payload)) q.wait_for_work(-1);
            auto buf=data(id);
            auto n=id%64+1;
            check(h.type==kGif && h.arg0==id%3+1 && h.arg1==n && h.bytes==n*16);
            check(!std::memcmp(buf.data(),payload,n*16));
            q.pop(h);
        }
    });
    for(unsigned id=0;id<count;++id){
        auto buf=data(id);
        auto n=id%64+1;
        post(kGif,id%3+1,n,buf.data(),n*16);
        if(!grouped && id%257==0) std::this_thread::yield();
    }
    group::flush();
    consumer.join();
    check(q.empty());
}

int main(int argc,char** argv){
    check(argc==2);
    int mode=std::atoi(argv[1]);
    render().start(mode==1?2048:131072);
    group::begin(mode!=0);
    if(mode==2) boundaries();
    stress(mode!=0);
    group::finish();
}
