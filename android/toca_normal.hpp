// Eager VU1 operand/result cleanup. Keep the two rounding points of MADD
// and MSUB, and never change the FP environment around a program or kick.
#pragma once
#include "ps2/vu_ops.hpp"
#include <cstdlib>

namespace toca_normal {
using namespace ps2;
using namespace ps2::vuops;
using Count=unsigned long long;
#ifdef TOCA_NORMAL_SHADOW
inline Count vectors=0;
#endif

inline v4u clean(v4u x){
    // The unsigned minimum caps negative exponent-255 encodings only.
    // Signed, every negative bit pattern is already below the positive
    // cap. Independently test the original exponent; keep just the sign
    // in zero-exponent lanes. This also handles either sign of sNaN.
    const v4u neg=__builtin_elementwise_min(x,vsplat(0xff7fffffu));
    const v4u both=(v4u)__builtin_elementwise_min((v4i)neg,(v4i)vsplat(0x7f7fffffu));
    const v4u normal=(v4u)((x&0x7f800000u)!=0u);
    const v4u result=both & (normal|0x80000000u);
#ifdef TOCA_NORMAL_SHADOW
    const auto expected=vfix_generic(x);
    if(std::memcmp(&result,&expected,sizeof result)) std::abort();
    ++vectors;
#endif
    return result;
}
inline v4u shadow(const Reg128& r){ return clean(vload(r)); }
inline v4u broadcast(std::uint32_t q){ return clean(vsplat(q)); }
inline v4u plus(v4u a,v4u b){ return clean((v4u)((v4f)a+(v4f)b)); }
inline v4u minus(v4u a,v4u b){ return clean((v4u)((v4f)a-(v4f)b)); }
inline v4u product(v4u a,v4u b){ return clean((v4u)((v4f)a*(v4f)b)); }
inline v4u madd(v4u acc,v4u a,v4u b){ return plus(acc,product(a,b)); }
inline v4u msub(v4u acc,v4u a,v4u b){ return minus(acc,product(a,b)); }
}
