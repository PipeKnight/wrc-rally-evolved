"""Guard the position dot products of the pinned DTM and World Tour schedules."""
import re

from profile_frontend import once
import toca_leaf


# Source VF and the four upper instruction sites, in program order.
GROUPS={
    "dtm":(24,[(6,"0030 0038 0040 0048"),(2,"0060 0070 0080 0088"),
               (5,"0090 00A0 00A8 00C8"),(6,"0148 0150 0158 0160")]),
    "osc":(31,[(2,"3080 3088 3090 3098"),(3,"30A0 30A8 30B0 30C8"),
               (6,"3108 3110 3120 3128"),(8,"3160 3170 3178 3180"),(8,"31B0 31C8 31D0 31D8")]),
}


def specialize(source,key):
    a,groups=GROUPS[key]
    registers=",".join(f"vload(r.vf[{a-i}])" for i in range(4))
    anchor="    v4u nacc = vshadow(r.acc);"
    source=once(source,anchor,anchor+f"""
    const toca_matrix::Matrix matrix({registers});
    toca_matrix::Steps steps;""")
    for vf,labels in groups:
        ops=[f"vmuld(n{a}, vsplat(n{vf}[0]))",f"vmaddd(nacc, n{a-1}, vsplat(n{vf}[1]))",
             f"vmaddd(nacc, n{a-2}, vsplat(n{vf}[2]))",
             f"vaddd(nacc, (v4u)((v4f)n{a-3} * (v4f)vsplat(0x3F800000u)))"]
        for pc,op,part in zip(labels.split(),ops,("x","xy","xyz","position"),strict=True):
            line,=[s for s in source.splitlines() if s.startswith("L_"+pc+":")]
            if "fl.stick<15u, kSticky>(uv);" not in line: raise ValueError("unmatched transform flags")
            begin=f"steps = matrix.apply(vload(r.vf[{vf}])); " if part=="x" else ""
            source=once(source,line,once(line,"const v4u uv = "+op+";",begin+"const v4u uv = steps."+part+";"))
    if "vmaddd(" in source: raise ValueError("unmatched position accumulation")
    return '#include "toca_matrix.hpp"\n'+source


def shadow(work,key):
    import dtm_host as host
    paths=toca_leaf.shadow(work,key)
    original=toca_leaf.generate(host.BASE,host.BUILD/f"{key}-vu/vu1_000.cpp",key)
    vu=paths[1]
    code=once(vu.read_text(),original,specialize(original,key))
    code=once(code,"void leaf_report(){",r'''void leaf_report(){
    std::fprintf(stderr,"[toca-matrix] %llu %llu\n",(unsigned long long)toca_matrix::fast,
                 (unsigned long long)toca_matrix::slow);''')
    vu.write_text("#define TOCA_MATRIX_COUNT\n"+code)
    return paths


def receipt(log,key,blocks):
    leaf=toca_leaf.receipt(log,key,blocks)
    line,=[s for s in log.splitlines() if s.startswith("[toca-matrix]")]
    match=re.fullmatch(r"\[toca-matrix\] (\d+) (\d+)",line)
    if not match: raise ValueError("invalid transform count")
    fast,slow=map(int,match.groups())
    if fast<=0 or fast+slow<3*leaf["calls"]: raise ValueError("incomplete position transforms")
    return dict(leaf,transforms=fast,original=slow)
