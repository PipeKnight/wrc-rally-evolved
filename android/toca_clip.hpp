// Only the two pinned multi-kick VU1 schedules. Keep the 24-bit CLIP
// history, including VU exponent 255, without converting to host floats.
#pragma once
#include "toca_leaf.hpp"

namespace toca_clip {
using namespace ps2;
using namespace ps2::vuops;
using U=std::uint32_t;

inline U planes(const Vu0Regs& r,const Reg128& s,U w){
    // Exponent-zero magnitudes on either side compare as zero. A strict
    // comparison against at least the largest denormal handles both.
    const U limit=(w&fp::kAbs)<0x800000u ? 0x7fffffu : w&fp::kAbs;
    const v4u v=vload(s);
    const v4u above=(v4u)((v&fp::kAbs)>vsplat(limit));
    const v4u bits=v4u{1u,4u,16u,0u}<<(v>>31);
    return ((r.clip<<6)|__builtin_reduce_add(above&bits))&0xffffffu;
}

// MTIR's inverse writes a sign-extended VI to W. All int16 values
// convert exactly at fraction zero; the other lanes are masked off.
inline v4u weight(std::uint16_t vi){
    return (v4u)v4f{0,0,0,static_cast<float>(static_cast<std::int16_t>(vi))};
}
}
