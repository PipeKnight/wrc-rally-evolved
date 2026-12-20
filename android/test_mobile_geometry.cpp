#include "mobile_geometry.hpp"
#include <cassert>
#include <thread>
using namespace mobile_geometry;
int main(){
    std::array<u32,256> data{};
    std::array<std::uint8_t,48*64> out{};
    for(int i=0;i<64;i++){data[4*i]=i|0xffff0000u;data[4*i+1]=0x1234ffff;}
    Mesh a,b;
    assert(!decode(data.data(),256,out.data(),65,a));
    assert(!decode(data.data(),255,out.data(),64,a));
    assert(decode(data.data(),256,out.data(),64,a));
    assert(a.count==186 && a.pos[63].x==63 && a.pos[3].z==-1 && a.pos[3].w==1);
    Store<2> cache;
    assert(cache.intern(a,1)==0);
    data[2]=0xffffffffu;
    data[1]^=0xffff0000u;
    assert(decode(data.data(),256,out.data(),64,b));
    assert(cache.intern(b,1)==0);
    out[48*2+45]=128;
    assert(decode(data.data(),256,out.data(),64,b));
    assert(b.count==183 && b.indices[0]==1 && b.indices[1]==2 && b.indices[2]==3);
    assert(cache.intern(b,1)==1); // Same hash, different connectivity
    b.pos[63].x=0;
    assert(cache.intern(b,1)==-1 && cache.misses==1);
    cache.resident.store(2);
    assert(cache.intern(a,1)==0 && cache.residentHits==1);
    cache.finish();
    assert(cache.intern(a,1)==-1);
    static Store<512> s;
    std::thread consumer([&]{
        unsigned cursor=0;
        while(cursor<512){
            auto end=s.ready.load(std::memory_order_acquire);
            while(cursor<end) {
                assert(s.slots[cursor].pos[0].x==int(cursor));
                ++cursor;
            }
        }
    });
    for(int i=0;i<512;++i){a.pos[0].x=i;assert(s.intern(a,signature(a))==i);}
    consumer.join();
}
