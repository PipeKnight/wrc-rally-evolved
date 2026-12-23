// Specialize only the quotient. The original upper/lower schedule still
// brackets every call with begin_q/end_q and owns all subsequent Q reads.
#pragma once
#include "toca_leaf.hpp"
#include <cstdlib>

namespace toca_recip {
using namespace ps2;
using namespace ps2::vuops;
using U=std::uint32_t;
using Count=unsigned long long;
inline Count fallback=0;

// Test the actual operand at each site, including after a kick. Do not
// assume that a nonstandard VF00 image stayed constant across a callback.
inline __attribute__((cold,noinline)) void original(Vu0Regs& r,U s,U t){
    ++fallback;
    vu::div(r,s,t);
}

#ifdef TOCA_RECIP_SHADOW
inline Count divisions=0;
#endif
inline __attribute__((always_inline)) void quotient(Vu0Regs& r,U s,U t){
    if(s!=fp::kOne) [[unlikely]] return original(r,s,t);
#ifdef TOCA_RECIP_SHADOW
    Vu0Regs check{};
    check.status=r.status;
    vu::div(check,s,t);
#endif
    toca_leaf::divide(r,t);
#ifdef TOCA_RECIP_SHADOW
    if(r.q!=check.q || r.status!=check.status) std::abort();
    ++divisions;
#endif
}
}
