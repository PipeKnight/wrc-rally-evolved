"""Specialize the two fixed-point output formats on the sampled VU1 schedules."""
import hashlib
import re

from pilot_manifest import file_hash
from profile_frontend import once
import toca_normal as harness
from toca_recip import PROGRAMS,SRC,UNITS,schedules,selection


SITES={"dtm":[[2,2],[0,4],[8,4],[4,2]],
       "osc":[[6,3],[3,2],[0,8],[4,2],[4,2],[0,3],[1,2],[6,3]]}
CALL=re.compile(r"\bvftoi\((vload\(r\.vf\[\d+\]\)), ([04])\)")


def specialize(code,expected):
    seen=[0,0]
    def replace(m):
        seen[int(m[2])//4]+=1
        return "toca_fixed::quantize<"+m[2]+">("+m[1]+")"
    out=CALL.sub(replace,code)
    if seen!=expected or "vftoi" in out: raise ValueError("different FTOI sites")
    return out


def generate(stage,key):
    programs,table=schedules(stage,key)
    lines=['#include "toca_fixed.hpp"','#include <cstdio>',"namespace toca_fixed {",
           f"inline Count visits[{len(programs)}]{{}};"]
    report=[]
    for i,((ident,code),counts) in enumerate(zip(programs.items(),SITES[key],strict=True)):
        name="vu1_"+ident
        anchor=f"void {name}(Vu0Regs &r, std::uint8_t *mem) {{"
        lines.append(once(specialize(code,counts),anchor,anchor+f"\n    ++visits[{i}];"))
        table=once(table,name+", 1}","toca_fixed::"+name+", 1}")
        report.append(f'    std::fprintf(stderr,"[fixed-program] {ident} %llu\\n",visits[{i}]);')
    lines+=["void report(bool enabled){",r'    std::fprintf(stderr,"[toca-fixed] %u\n",unsigned(enabled));',
            *report,"}","}"]
    return "\n".join(lines)+"\n",table


def inputs(stage,key):
    code,table=generate(stage,key)
    return dict(**selection(key),units=UNITS[key],headers=harness.HEADERS,sites=SITES[key],
                sources={k:file_hash(SRC/k) for k in ("toca_fixed.py","toca_fixed.hpp","toca_normal.py",
                                                       "toca_recip.py","toca_clip_check.hpp")},
                candidate=hashlib.sha256((code+table).encode()).hexdigest())


def shadow(work,key):
    import dtm_host as host
    paths=harness.shadow(work,key)
    vu=paths[1]
    stage=host.BUILD.parent
    code=once(vu.read_text(),harness.generate(stage,key)[0],generate(stage,key)[0])
    code=once(code,"#define TOCA_NORMAL_SHADOW","#define TOCA_FIXED_SHADOW")
    code=once(code,"toca_normal::vectors","toca_fixed::calls[0]+toca_fixed::calls[1]")
    code=once(code,'    std::fprintf(stderr,"[normal-check]',r'''    std::fprintf(stderr,"[fixed-count] %u %llu %llu\n",f,toca_fixed::calls[0],toca_fixed::calls[1]);
    std::fprintf(stderr,"[fixed-check]''')
    code=code.replace("toca_normal::","toca_fixed::")
    if "toca_normal" in code or "toca_recip" in code: raise ValueError("mixed VU candidates")
    vu.write_text(code)
    return paths


def coverage(log,key,blocks):
    if "[normal-check]" in log: raise ValueError("wrong FTOI shadow")
    data=harness.coverage(log.replace("[fixed-check]","[normal-check]"),key,blocks)
    lines=[s for s in log.splitlines() if s.startswith("[fixed-count]")]
    zero=four=0
    for b,line in zip(data["blocks"],lines,strict=True):
        label,f,x,y=line.split()
        values=int(x),int(y)
        if (label!="[fixed-count]" or int(f)!=b["first"]+100 or values[0]<zero or values[1]<four or
                sum(values)-zero-four!=b["vectors"]):
            raise ValueError("different output precision coverage")
        b.update(ftoi0=values[0]-zero,ftoi4=values[1]-four)
        zero,four=values
    if min(zero,four)<=0 or zero+four!=data["vectors"]: raise ValueError("missing output format")
    return dict(data,ftoi0=zero,ftoi4=four)
