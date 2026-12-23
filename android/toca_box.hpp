// Integer VU0 arithmetic. Keep the product until normalization, one guard
// bit in aligned sums, and exponent 255 as an ordinary exponent.
#pragma once
#include "ps2/vu_ops.hpp"
#if defined(__aarch64__)
#include <arm_neon.h>
#endif

namespace toca_box {
using namespace ps2;
using namespace ps2::vuops;
using U=std::uint32_t;

inline v4u pack(v4u sign,v4i e,v4u m){
    auto value=((v4u)e<<23)|(m&0x7fffffu);
    return sign|((v4u)(e>0)&vsel(value,vsplat(fp::kAbs),(v4u)(e>255)));
}

inline v4u mul(v4u a,v4u b){
    auto ea=(a>>23)&255u,eb=(b>>23)&255u;
    auto ma=(a&0x7fffffu)|0x800000u,mb=(b&0x7fffffu)|0x800000u;
    using Wide=std::uint64_t __attribute__((vector_size(16)));
    using Pair=std::uint32_t __attribute__((vector_size(8)));
    auto half=[](Pair x,Pair y){
        Wide product=__builtin_convertvector(x,Wide)*__builtin_convertvector(y,Wide);
        return __builtin_convertvector(product>>23,Pair);
    };
    auto lo=half(__builtin_shufflevector(ma,ma,0,1),__builtin_shufflevector(mb,mb,0,1));
    auto hi=half(__builtin_shufflevector(ma,ma,2,3),__builtin_shufflevector(mb,mb,2,3));
    auto mant=__builtin_shufflevector(lo,hi,0,1,2,3);
    auto carry=mant>>24;
    auto e=((v4i)(ea+eb+carry)-127)&(ea!=0)&(eb!=0);
    return pack((a^b)&fp::kSign,e,mant>>carry);
}

inline v4u add(v4u a,v4u b){
    auto swap=(v4u)((a&fp::kAbs)<(b&fp::kAbs));
    auto x=vsel(a,b,swap),y=vsel(b,a,swap);
    auto ex=(x>>23)&255u,ey=(y>>23)&255u;
    // Drop subnormal mantissas but keep both signs for the zero tie.
    auto mx=(((x&0x7fffffu)|0x800000u)<<1)&(v4u)(ex!=0);
    auto my=(((y&0x7fffffu)|0x800000u)<<1)&(v4u)(ey!=0);
    auto diff=ex-ey;
    my>>=vsel(diff,vsplat(25),(v4u)(diff>25));
    auto opposite=(v4u)((v4i)(x^y)>>31);
    auto sum=mx+((my^opposite)-opposite);
    // Align the leading one with bit 25. This gives a nonnegative
    // shift even on carry. Drop the spare bit and guard bit together.
    auto nonzero=sum|1u;
#if defined(__aarch64__)
    v4u zeros=vclzq_u32(nonzero);
#else
    v4u zeros{U(__builtin_clz(nonzero[0])),U(__builtin_clz(nonzero[1])),
              U(__builtin_clz(nonzero[2])),U(__builtin_clz(nonzero[3]))};
#endif
    auto mant=(sum<<(zeros-6u))>>2;
    auto e=((v4i)ex+7-(v4i)zeros)&(sum!=0);
    auto sign=x&fp::kSign&((v4u)(sum!=0)|~opposite);
    return pack(sign,e,mant);
}

inline v4u sub(v4u a,v4u b){ return add(a,b^fp::kSign); }

// Each lane holds the low status bits. OR them across all writers for
// sticky status, but only form MAC nibbles for the four delayed reads.
inline v4u bits(v4u v){
    return ((v4u)((v&0x7f800000u)==0)&1u)|((v>>30)&2u)|((v4u)((v&fp::kAbs)==fp::kAbs)&8u);
}
inline U mac(v4u flags){
    auto n=(flags&1u)|((flags&2u)<<3)|((flags&8u)<<9);
    return __builtin_reduce_or(n*v4u{8,4,2,1});
}
}
