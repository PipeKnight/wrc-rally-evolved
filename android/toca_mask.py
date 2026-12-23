"""Use unsigned maximum to express the sign-preserving lane mask to NDK Clang."""
import hashlib

from pilot_manifest import file_hash
from profile_frontend import once
import toca_normal as base


def specialize(code):
    # Clang 18 turns the equivalent OR into AND/CMEQ/AND/ORN. An unsigned
    # maximum of a boolean mask (0 or ~0) and the sign bit selects exactly
    # the same two masks, with CMTST/UMAX on ARM64.
    h=(base.SRC/"toca_normal.hpp").read_text()
    h=once(h,"#pragma once\n","")
    h=once(h,"(normal|0x80000000u)","__builtin_elementwise_max(normal,vsplat(0x80000000u))")
    return once(code,'#include "toca_normal.hpp"',h)


def generate(stage,key):
    code,table=base.generate(stage,key)
    return specialize(code),table


def inputs(stage,key):
    data=base.inputs(stage,key)
    code,table=generate(stage,key)
    return dict(data,original=data["candidate"],mask=file_hash(base.SRC/"toca_mask.py"),
                candidate=hashlib.sha256((code+table).encode()).hexdigest())


def shadow(work,key):
    paths=base.shadow(work,key)
    vu=paths[1]
    vu.write_text(specialize(vu.read_text()))
    return paths


coverage=base.coverage
