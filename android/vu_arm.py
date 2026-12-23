"""Specialize the private ARM64 VU helper header. No FPCR or rounding changes."""
from pathlib import Path
import sys

from profile_frontend import once


def specialize(src):
    src=once(src,'#include "vu.hpp"','#include "vu.hpp"\n#include <arm_neon.h>')
    src=once(src,"PS2_VU_INLINE v4u vfix(v4u x) { return vfix_generic(x); }","""PS2_VU_INLINE v4u vfix(v4u x) {
    // Drop the sign by shifting. The top byte now holds the exponent.
    // Clamp exponent 255, flush exponent 0, insert the original sign.
    const uint32x4_t a = vshlq_n_u32(x,1);
    const auto normal = vcgtq_u32(a,vdupq_n_u32(0xffffffu));
    const auto limited = vminq_u32(a,vdupq_n_u32(0xfefffffeu));
    return vsriq_n_u32(x,vandq_u32(limited,normal),1);
}""")
    src=once(src,"PS2_VU_INLINE v4u vftoi(v4u x, int fraction) { return vftoi_generic(x, fraction); }",
             """PS2_VU_INLINE v4u vftoi(v4u x, int fraction) {
    // FCVTZS saturates at either signed endpoint. Normalize first so VU
    // exponent-255 inputs (including host NaNs) have their VU meaning.
    return (v4u)vcvtq_s32_f32((v4f)vfix(x)*static_cast<float>(1u<<fraction));
}""")
    src=once(src,"    return clip_value(r, s, w);","""    const v4u v=vload(s);
    const v4u mag=v & 0x7fffffffu;
    const auto limit=std::max(0x7fffffu,w & 0x7fffffffu);
    const v4u above=(v4u)(mag>vsplat(limit));
    const v4u side=vshlq_u32(v4u{1,4,16,0},(v4i)(v>>31));
    return ((r.clip<<6)|vaddvq_u32(side & above)) & 0xffffffu;""")
    return once(src,"""        Vu0Regs t{};
        Reg128 u;
        std::memcpy(&u, &v, 16);
        flags(t, u, 15u);
        return t.mac;""","""        const v4u mag=v & 0x7fffffffu;
        const v4u lane={8,4,2,1};
        const v4u zero=(v4u)(mag<0x800000u) & lane;
        const v4u sign=(v4u)((v4i)v<0) & (lane<<4);
        const v4u over=(v4u)(mag==0x7fffffffu) & (lane<<12);
        return vaddvq_u32(zero | sign | over);""")


if __name__=="__main__":
    src=Path(sys.argv[1])/"ps2/vu_ops.hpp"
    out=Path(sys.argv[2])/"ps2/vu_ops.hpp"
    out.parent.mkdir(exist_ok=True,parents=True)
    out.write_text(specialize(src.read_text()))
