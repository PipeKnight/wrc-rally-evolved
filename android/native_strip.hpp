#pragma once
#include "ps2/vu_ops.hpp"
#include <cstdint>
#include <cstdio>
#include <new>
#include <initializer_list>
#include <memory>
#include <cstring>

namespace native_strip {
using namespace ps2;
using namespace ps2::vuops;
using u32=std::uint32_t;
using u16=std::uint16_t;
using u8=std::uint8_t;
struct Stats {
    unsigned calls=0,eligible=0,hits=0,vertices=0,checked=0,failed=0;
    void print() const {
        std::fprintf(stderr,"[native-strip] calls=%u eligible=%u hits=%u vertices=%u checked=%u failed=%u\n",
            calls,eligible,hits,vertices,checked,failed);
    }
};
inline thread_local Stats stats;
// Cache only the object-space input, including attributes and the ADC
// source bit. Animated transforms, lights and Q are recomputed on each use.
struct Pair {v4u a,b; u32 adc;};
struct Slot {
    u32 count;
    u8 raw[64*32];
    Pair decoded[64];
};
struct MeshCache {
    Slot slots[256];
    const Pair* get(const u8* p,unsigned n) {
        u32 hash=n;
        for(unsigned j:{0u,n/2,n-1}) {
            u32 w;std::memcpy(&w,p+32*j,4);
            hash=(hash^w)*0x9e3779b1u;
        }
        Slot& slot=slots[hash>>24];
        if(slot.count==n && std::memcmp(slot.raw,p,n*32)==0){++stats.hits;return slot.decoded;}
        std::memcpy(slot.raw,p,n*32);
        for(unsigned j=0;j<n;++j){
            v4u a,b;
            std::memcpy(&a,p+j*32,16);
            std::memcpy(&b,p+j*32+16,16);
            slot.decoded[j]={vitof(a,12),vitof(b,12),0u-(a[3]&1u)};
        }
        slot.count=n;
        return slot.decoded;
    }
};
inline thread_local std::unique_ptr<MeshCache> local;
}
