"""Prepare private instrumented copies of the TOCA lighting programs and interpreter."""
from pathlib import Path
import re
import shutil
import subprocess
import sys

from profile_frontend import once


def stage(out,source):
    runtime=Path("engine/runtime/src/vu_micro.cpp").read_text()
    runtime=once(runtime,"    if (g_reference_dry) return;",
                 "    observe_kick(address,u.data); return;")
    runtime=once(runtime,'    static const bool enabled = os::env("PS2_TOCA_EFU_TIMING") == "1";',
                 "    const bool enabled = enable_p;")
    runtime=once(runtime,'    static const bool record_jumps = !ps2::os::env("PS2_VU_RECORD").empty() || static_cast<bool>(g_options.on_vu_program);',
                 "    constexpr bool record_jumps=false;")
    runtime=once(runtime,"void interpret(int unit, std::uint32_t pc) {",
                 "void interpret(int unit, std::uint32_t pc) { std::abort();")
    runtime=once(runtime,"        else efu.sync(r, pipe.t);","""        else efu.sync(r, pipe.t);
        if (p_latency || p_op==0x64 || p_op==0x7B) observe_p(current,pipe.t,r.p);""")
    (out/"efu_runtime.inc").write_text(runtime)
    images=out/"code"
    images.mkdir()
    for pc in ("1D10","2410","2428","2A90"):
        image,=source.glob("*_"+pc+".bin")
        shutil.copyfile(image,images/image.name)
    subprocess.run(["./vurecomp-engine",images,out],check=True)
    unit,=[x for x in out.glob("vu1_*.cpp") if x.name!="vu1_table.cpp"]
    lines=unit.read_text().splitlines()
    if sum("EfuPipe ep;" in line for line in lines)!=4: raise ValueError("lighting program count")
    for fix in (False,True):
        body=["void observe_p(unsigned,unsigned,unsigned);"]
        for line in lines:
            if "ep.issue(" in line or "ep.sync(" in line or "ep.wait(" in line:
                label=re.match(r"L_([0-9A-F]{4}): ",line)
                if not label: raise ValueError("unlabelled EFU")
                if "ep.issue(" in line and "ep.wait(" not in line:
                    # Check the combined Q read and EFU issue separately.
                    if "fl.flush_q(r);" not in line: raise ValueError("unknown missing wait")
                    line=once(line,"fl.flush_q(r);",("ep.wait(r, fl.t); " if fix else "")+"fl.flush_q(r);")
                anchor=next(a for a in ("ep.sync(r, fl.t);","ep.wait(r, fl.t);","fl.flush_q(r);") if a in line)
                line=once(line,anchor,anchor+f" observe_p(0x{label[1]},fl.t,r.p);")
            body.append(line)
        name="joint" if fix else "traced"
        (out/(name+".cpp")).write_text("\n".join(body)+'\n#include "vu1_table.cpp"\n')


if __name__=="__main__":
    stage(Path(sys.argv[1]),Path(sys.argv[2]))
