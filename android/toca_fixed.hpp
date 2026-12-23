// VU1 FTOI0 and FTOI4 only. Preserve the integer bits in every output lane,
// including lanes subsequently masked out by the generated instruction.
#pragma once
#include "ps2/vu_ops.hpp"
#include <cstdlib>
#if defined(__aarch64__)
#include <arm_neon.h>
#endif

namespace toca_fixed {
using namespace ps2;
using namespace ps2::vuops;
using Count=unsigned long long;

template<unsigned F>
inline v4u convert(v4u x){
    static_assert(F==0 || F==4);
    // FCVTZS saturates out of range, but returns zero for NaNs. Cap both
    // signs as integers first. No subnormal can reach one even at scale 16.
    const v4u neg=__builtin_elementwise_min(x,vsplat(0xff7fffffu));
    const v4i finite=__builtin_elementwise_min((v4i)neg,(v4i)vsplat(0x7f7fffffu));
#if defined(__aarch64__)
    if constexpr(F==0) return (v4u)vcvtq_s32_f32((float32x4_t)finite);
    else return (v4u)vcvtq_n_s32_f32((float32x4_t)finite,4);
#else
    // Model signed saturation without any out-of-range C++ cast.
    const v4f scaled=(v4f)finite*static_cast<float>(1u<<F);
    const v4f high=(v4f)vsplat(0x4effffffu); // 2^31 - 128
    const v4f low=(v4f)vsplat(0xcf000000u);  // -2^31
    const v4f safe=__builtin_elementwise_max(__builtin_elementwise_min(scaled,high),low);
    const v4u bits=(v4u)__builtin_convertvector(safe,v4i);
    return bits | ((v4u)(scaled>=2147483648.0f)&0x7fu);
#endif
}

#ifdef TOCA_FIXED_SHADOW
inline Count calls[2]{};
#endif
template<unsigned F>
inline v4u quantize(v4u x){
    const v4u out=convert<F>(x);
#ifdef TOCA_FIXED_SHADOW
    const v4u ref=vftoi(x,F);
    if(std::memcmp(&out,&ref,sizeof out)) std::abort();
    ++calls[F==4];
#endif
    return out;
}
}
