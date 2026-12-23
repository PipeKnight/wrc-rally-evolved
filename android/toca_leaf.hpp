// The two pinned leaves use VF00.w (one) as the numerator of every DIV.
// Keep the full VU exponent, truncation, signed zero and divide flags.
#pragma once
#include "ps2/vu_ops.hpp"

namespace toca_leaf {
using U=std::uint32_t;

inline U reciprocal(U t){
    const U sign=t&ps2::fp::kSign;
    const U e=ps2::fp::exponent(t);
    if(!e) return sign|ps2::fp::kAbs;
    // For 2^23 <= m < 2^24, the scaled binary64 quotient 2^47/m
    // is in (2^23,2^24]. Its distance to either adjacent integer, when
    // nonintegral, is >= 1/m > 2^-24, larger than one binary64 ulp.
    // Integer division thus gives exactly the same truncated significand.
    // The hidden bit adds one exponent step, two for an exact power of two.
    const U q=U((std::uint64_t{1}<<47)/ps2::fp::mantissa(t));
    const U magnitude=((252u-e)<<23)+q;
    return sign|(e>253 || magnitude<0x800000u ? 0u : magnitude);
}

inline void divide(ps2::Vu0Regs& r,U t){
    r.q=reciprocal(t);
    r.status=(r.status&~0x30u)|(ps2::fp::exponent(t) ? 0u : 0x20u);
}
}
