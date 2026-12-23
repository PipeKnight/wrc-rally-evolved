// World Tour's ESUM uses the scalar VU adder, not a host float reduction.
#pragma once
#include "toca_clip.hpp"
#include <bit>

namespace toca_esum {
using namespace ps2;
using namespace ps2::vuops;
using U=std::uint32_t;

// Keep one guard bit before subtraction. Normalize both signs with the
// same shift: the leading bit is in [0,25] unless the result is zero.
inline __attribute__((always_inline)) U plus(U a,U b){
    const bool swap=(a&fp::kAbs)<(b&fp::kAbs);
    const U x=swap?b:a,y=swap?a:b;
    const U e=fp::exponent(x),f=fp::exponent(y);
    if(!f) return e ? x : (x&y&fp::kSign);
    const U small=(fp::mantissa(y)<<1)>>std::min(e-f,25u);
    const U signed_small=((x^y)&fp::kSign)?0u-small:small;
    const U sum=(fp::mantissa(x)<<1)+signed_small;
    const int zeros=std::countl_zero(sum|1u);
    const U mant=(sum<<(zeros-6))>>2;
    return sum ? fp::pack(x&fp::kSign,int(e)+7-zeros,mant) : 0u;
}

#ifdef TOCA_ESUM_COUNT
inline unsigned long long issued=0,other_z=0;
#endif

inline __attribute__((always_inline)) U sum(const Reg128& v){
    const auto* w=v.w;
    U xy=plus(w[0],w[1]);
#ifdef TOCA_ESUM_COUNT
    ++issued;
    other_z+=w[2]!=0;
#endif
    // The usual Z is +0 from VF00. Even then, -0 + +0 must become +0.
    if(w[2]) [[unlikely]] xy=fp::add(xy,w[2]);
    else if(xy==fp::kSign) xy=0;
    return plus(xy,w[3]);
}
}
