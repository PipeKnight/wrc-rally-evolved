// Only complete, adjacent VIF1 commands inside one serial decoder invocation.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>

namespace toca_bundle {
using U=std::uint32_t;
using Byte=std::uint8_t;
inline bool enabled=false;
inline unsigned long long padded=0,pairs=0,signed_rgb=0,unsigned_rgb=0,no_rgb=0,vertices=0;

inline void report(){
    std::fprintf(stderr,"[toca-bundle] %u %llu %llu %llu %llu %llu %llu\n",
                 unsigned(enabled),padded,pairs,signed_rgb,unsigned_rgb,no_rgb,vertices);
}

inline bool separate(const U* src,std::size_t count,const Byte* mem){
    auto a=reinterpret_cast<std::uintptr_t>(src),b=reinterpret_cast<std::uintptr_t>(mem);
    return a>=b ? a-b>=16384 : count<=(b-a)/4;
}

template<class T>
inline __attribute__((always_inline)) void write(Byte* out,const U* uv,const U* colors,
                                                 const U* xyz,const U* row,U n){
    for(U i=0;i<n;++i){
        std::memcpy(out,uv+2*i,8);
        std::memcpy(out+8,row+2,8);
        if constexpr(sizeof(T)==1){
            T bytes[4];
            std::memcpy(bytes,colors+i,4);
            U rgba[]={U(bytes[0]),U(bytes[1]),U(bytes[2]),U(bytes[3])};
            std::memcpy(out+16,rgba,16);
        }
        std::memcpy(out+32,xyz+3*i,12);
        std::memset(out+44,0,4);
        out+=48;
    }
}

// The serial loop owns the counters and history. No state changes until all
// headers and the last payload word are in bounds. No speculative next DMA.
template<class Unit,class History,class Before>
inline __attribute__((always_inline)) U take(const U* p,std::size_t left,std::uint64_t at,
        Unit& u,History& h,std::uint64_t* counts,Byte* mem,Before before){
    const U cmd=p[0],addr=cmd&1023u;
    if(u.mode || u.cycle!=0x103) return 0;
    auto remember=[&](U i,U length){ h.last[h.head++&7u]={p[i],length,at+i}; };
    if(cmd==0x6C018000){
        if(left<8 || (p[5]|p[6]|p[7]) || u.tops>=1024 || (u.vu_pending && !u.ofst)) return 0;
        before();
        std::memcpy(mem+16*u.tops,p+1,16);
        remember(0,4); remember(5,0); remember(6,0); remember(7,0);
        ++counts[0x6C]; counts[0]+=3;
        u.code=u.num=0;
        ++padded;
        return 8;
    }
    // An absolute UNPACK may require a deferred VU run. Let stock do that
    // first, even if the remaining commands happen to match a bundle.
    if(u.vu_pending) return 0;
    if((cmd&~1023u)==0x6C010000){
        if(left<10 || addr==1023 || p[5]!=cmd+1) return 0;
        before();
        std::memcpy(mem+16*addr,p+1,16);
        std::memcpy(mem+16*addr+16,p+6,16);
        remember(0,4); remember(5,4);
        counts[0x6C]+=2;
        u.code=p[5]; u.num=0;
        ++pairs;
        return 10;
    }
    if((cmd&0xFF00FC00u)!=0x74000000 || u.mask!=0xFFFFFF50) return 0;
    const U n=1u+(((cmd>>16)-1u)&255u);
    const U second=1+2*n;
    if(addr+3*n>1024 || left<=second) return 0;
    const U xyz=cmd-0x0C000000+2;
    const U color=cmd-0x06000000+1;
    const U b=p[second];
    const bool rgb=b!=xyz;
    const U last=rgb ? second+1+n : second;
    const U end=last+1+3*n;
    if(left<end || (rgb && (b&~0x4000u)!=color) || p[last]!=xyz) return 0;
    before();
    Byte* dst=mem+16*addr;
    if(!rgb){
        write<U>(dst,p+1,nullptr,p+last+1,u.row,n);
        ++no_rgb;
    }else if(b&0x4000){
        write<Byte>(dst,p+1,p+second+1,p+last+1,u.row,n);
        ++unsigned_rgb;
    }else{
        write<std::int8_t>(dst,p+1,p+second+1,p+last+1,u.row,n);
        ++signed_rgb;
    }
    remember(0,2*n);
    if(rgb){ remember(second,n); ++counts[0x6E]; }
    remember(last,3*n);
    ++counts[0x74]; ++counts[0x68];
    u.code=xyz; u.num=0;
    vertices+=n;
    return end;
}
}
