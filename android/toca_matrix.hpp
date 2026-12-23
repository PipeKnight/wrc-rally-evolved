// Only the position transforms of the two pinned VU1 leaves. The caller
// consumes each intermediate at its original ACC / flag / register site.
#pragma once
#include "ps2/vu_ops.hpp"

namespace toca_matrix {
using namespace ps2::vuops;

struct Steps { v4u x,xy,xyz,position; };

// Signed zero or 2^-51 <= |v| < 2^51. Shifting removes the sign and
// places the biased exponent in the high byte. Keep all rejected bits,
// including subnormal mantissas, until the final horizontal reduction.
inline v4u outside(v4u v){
    const auto m=v<<1;
    return m & (v4u)((m-0x4c000000u)>=0x66000000u);
}

#ifdef TOCA_MATRIX_COUNT
inline std::uint64_t fast=0,slow=0;
#endif

struct Matrix {
    v4u a,b,c,d,bad;
    Matrix(v4u x,v4u y,v4u z,v4u w):
        a(x),b(y),c(z),d(w),bad(outside(x)|outside(y)|outside(z)|outside(w)){}

    // Keep the original shadow conversions and all intermediate clamps
    // for arbitrary bit patterns. W of the input vertex is never read.
    static __attribute__((noinline,cold)) Steps original(v4u a,v4u b,v4u c,v4u d,v4u v){
        v=vclamp(v);
        const auto x=vmuld(vclamp(a),vsplat(v[0]));
        const auto xy=vmaddd(x,vclamp(b),vsplat(v[1]));
        const auto xyz=vmaddd(xy,vclamp(c),vsplat(v[2]));
        return {x,xy,xyz,vaddd(xyz,(v4u)((v4f)vclamp(d)*(v4f)vsplat(0x3f800000u)))};
    }

    __attribute__((always_inline)) Steps apply(v4u v) const {
#pragma clang fp contract(off)
        auto invalid=outside(v);
        invalid[3]=0;
        if(__builtin_reduce_or(bad|invalid)) [[unlikely]] {
#ifdef TOCA_MATRIX_COUNT
            ++slow;
#endif
            return original(a,b,c,d,v);
        }
#ifdef TOCA_MATRIX_COUNT
        ++fast;
#endif
        // A nonzero rounded product is >= 2^-102, hence a multiple of
        // 2^-125. So are the translation and each rounded sum, even
        // after cancellation. No intermediate can be subnormal or reach
        // 2^105. Keep separate binary32 operations and signed zeros.
        const auto x=(v4f)a*(v4f)vsplat(v[0]);
        const auto xy=x+(v4f)b*(v4f)vsplat(v[1]);
        const auto xyz=xy+(v4f)c*(v4f)vsplat(v[2]);
        return {(v4u)x,(v4u)xy,(v4u)xyz,(v4u)(xyz+(v4f)d)};
    }
};
}
