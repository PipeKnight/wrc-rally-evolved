// Only the two native, non-overlapping CT32 buffers on the measured TOCA
// routes are color. Never apply a byte tolerance to untyped GS memory.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>

namespace ordered_rgb {
using Byte=std::uint8_t;
constexpr unsigned limit=20;
constexpr std::size_t vram=4u<<20;

inline unsigned pages(unsigned first){
    if(first==5480 || first==6100) return 112;
    if(first==8700 || first==9350) return 128;
    return 0;
}

inline bool layout(unsigned first,const void* regs,const void* state){
    const unsigned span=pages(first);
    if(!span) return false;
    std::uint64_t d[6],s[45];
    std::memcpy(d,regs,sizeof d);
    std::memcpy(s,state,sizeof s);
    const auto disp=span==112 ? 0x1be9fb0203227cull : 0x1fe9fb0204829eull;
    if(d[0]!=0x8023 || d[1]!=1 || d[2]!=d[3] || (d[2]!=0x1000 && d[2]!=0x1000+span)
            || d[4]!=disp+0x1002 || d[5]!=disp) return false;
    const unsigned draw=0x80000+((unsigned(d[2])&511)^span);
    for(unsigned i:{30u,43u})
        if(unsigned(s[i])!=draw || unsigned(s[i+1])!=0x1000000+2*span) return false;
    return true;
}

struct Delta {
    unsigned pixels=0,outside=0,maximum=0;
    // One complete plane per invocation. Return the first forbidden byte or
    // n. Do not repair the image: later draws consume the candidate data.
    std::size_t plane(const Byte* a,const Byte* b,std::size_t n){
        *this={};
        if(!n || n%4) return 0;
        if(!std::memcmp(a,b,n)) return n;
        for(std::size_t i=0;i<n;i+=4){
            if(a[i+3]!=b[i+3]) return i+3;
            unsigned peak=0;
            for(unsigned k=0;k<3;++k){
                const unsigned x=a[i+k],y=b[i+k];
                peak=std::max(peak,x>y ? x-y : y-x);
            }
            pixels+=peak!=0;
            maximum=std::max(maximum,peak);
            if(peak>=limit && ++outside>n/4/100) return i;
        }
        return n;
    }
};

inline std::size_t compare(const Byte* a,const Byte* b,unsigned first,Delta (&planes)[2]){
    const std::size_t span=8192*pages(first);
    if(!span) return 0;
    for(unsigned page=0;page<2;++page){
        const auto start=page*span;
        const auto bad=planes[page].plane(a+start,b+start,span);
        if(bad!=span) return start+bad;
    }
    if(std::memcmp(a+2*span,b+2*span,vram-2*span))
        for(auto i=2*span;i<vram;++i) if(a[i]!=b[i]) return i;
    return vram;
}

// The closing v11 snapshot carries CPU and GPU copies of the final VRAM.
// Check each against its own last readback, then compare all non-VRAM bytes
// exactly, including size words, palette, GIF state and the transfer cursor.
inline bool closing(const Byte* a,const Byte* b,std::size_t size,const Byte* last_a,const Byte* last_b){
    constexpr std::size_t cpu=2741,gpu=cpu+vram+8,tail=gpu+vram;
    if(size<tail || std::memcmp(a,b,cpu) || std::memcmp(a+cpu+vram,b+cpu+vram,8)
            || std::memcmp(a+tail,b+tail,size-tail)) return false;
    for(auto offset:{cpu,gpu})
        if(std::memcmp(a+offset,last_a,vram) || std::memcmp(b+offset,last_b,vram)) return false;
    return true;
}
}
