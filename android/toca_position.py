"""Specialize only full-lane affine positions in the sampled stock VU1 schedules."""
import hashlib
import re

from pilot_manifest import file_hash
from profile_frontend import once
import toca_normal as harness
from toca_recip import PROGRAMS,SRC,UNITS,schedules,selection


# Matrix high register and entry labels in linearized program order.
GROUPS={
    "dtm":[(31,"02D0"),(24,"0030 0060 0090 0148"),(31,"0620 0790 0908 0AC8"),(31,"2018 21C8")],
    "osc":[(31,"1E28 1F88 2150"),(31,"23F0"),(31,"3080 30A0 3108 3160 31B0"),(31,"13A8"),
           (31,"1858 1A68"),(27,"11A0 11C8 1248"),(31,"02A0 0300 03B0 0478"),(31,"1E28 1F88 2150")],
}
SOURCES={"toca_matrix.hpp":"42b85182fb7736b677ab8f5b365845add4648722590f749c9e61aa020d106094",
         "toca_normal.py":"5b8fb5600647c73ec28e5a36d6e9c93f729a17663f43d53862a2df63fd7e5f32",
         "toca_recip.py":"947ef604e331bef4c4ef8ee122d814ce9dbe02a2080565e3067207b6735b6517",
         "toca_clip_check.hpp":"31b50b3de218a10da2cc66cf24712f2a1711f85b1c48944ca56554195dd9b22a"}


def specialize(code,high,labels,index):
    """Consume each precomputed step at its original flag and ACC site."""
    columns=[f"n{high-i}" for i in range(4)]
    for i,c in enumerate(columns):
        if (len(re.findall(rf"\b{c} = ",code))!=1 or
                f"v4u {c} = vshadow(r.vf[{high-i}]);" not in code):
            raise ValueError("matrix changes inside the program")
    anchor="    v4u nacc = vshadow(r.acc);"
    code=once(code,anchor,anchor+f"""
    const toca_matrix::Matrix matrix({','.join(columns)});
    toca_matrix::Steps position;""")
    lines=code.splitlines(keepends=True)
    starts=[]
    for i,line in enumerate(lines):
        hit=re.search(rf"const v4u uv = vmuld\(n{high}, vsplat\((n\d+)\[0\]\)\);",line)
        if not hit or "fl.stick<15u, kSticky>(uv);" not in line: continue
        starts.append(line[2:6])
        v=hit[1]
        ops=[f"vmuld(n{high}, vsplat({v}[0]))",f"vmaddd(nacc, n{high-1}, vsplat({v}[1]))",
             f"vmaddd(nacc, n{high-2}, vsplat({v}[2]))",
             f"vaddd(nacc, (v4u)((v4f)n{high-3} * (v4f)vsplat(0x3F800000u)))"]
        part=0
        for j in range(i,len(lines)):
            text=lines[j]
            label=re.match(r"L_([A-F0-9]{4}):",text)
            if ("goto " in text or "vkick" in text or "return;" in text or
                    j>i and label and f"goto L_{label[1]};" in code):
                raise ValueError("branch or kick inside transform")
            op="const v4u uv = "+ops[part]+";"
            if op not in text:
                if "nacc =" in text or part<3 and re.search(rf"\b{v} = ",text):
                    raise ValueError("position input overwritten between steps")
                continue
            # A lower load may overwrite the vertex at the Z instruction,
            # but only after its last upper read. Never skip that load.
            if (not label or "fl.stick<15u, kSticky>(uv);" not in text or
                    part<3 and "nacc = uv;" not in text or
                    part<2 and re.search(rf"\b{v} = ",text)):
                raise ValueError("wrong position flags, output mask or vertex")
            prefix=f"position = transform<{index}>(matrix, {v}); " if not part else ""
            field=("x","xy","xyz","position")[part]
            lines[j]=once(text,op,prefix+f"const v4u uv = position.{field};")
            part+=1
            if part==4: break
        if part!=4: raise ValueError("incomplete position")
    if starts!=labels.split(): raise ValueError("different full-lane positions")
    return "".join(lines)


def generate(stage,key):
    if any(file_hash(SRC/k)!=v for k,v in SOURCES.items()): raise ValueError("different position dependencies")
    programs,table=schedules(stage,key)
    lines=['#include "toca_matrix.hpp"','#include <cstdio>',"namespace toca_position {",
           "using namespace ps2; using namespace ps2::vuops; using Count=unsigned long long;",
           f"inline Count visits[{len(programs)}]{{}};",r"""
#ifdef TOCA_MATRIX_COUNT
inline Count transforms[sizeof visits / sizeof visits[0]]{};
#endif
template<unsigned I>
inline __attribute__((always_inline)) toca_matrix::Steps transform(const toca_matrix::Matrix& m,v4u v){
    const auto steps=m.apply(v);
#ifdef TOCA_MATRIX_COUNT
    const auto ref=toca_matrix::Matrix::original(m.a,m.b,m.c,m.d,v);
    static_assert(sizeof steps==64);
    if(std::memcmp(&steps,&ref,sizeof steps)) std::abort();
    ++transforms[I];
#endif
    return steps;
}"""]
    report=[]
    for i,((ident,code),(high,labels)) in enumerate(zip(programs.items(),GROUPS[key],strict=True)):
        name="vu1_"+ident
        anchor=f"void {name}(Vu0Regs &r, std::uint8_t *mem) {{"
        lines.append(once(specialize(code,high,labels,i),anchor,anchor+f"\n    ++visits[{i}];"))
        table=once(table,name+", 1}","toca_position::"+name+", 1}")
        report.append(f'    std::fprintf(stderr,"[position-program] {ident} %llu\\n",visits[{i}]);')
    lines+=["void report(bool enabled){",r'    std::fprintf(stderr,"[toca-position] %u\n",unsigned(enabled));',
            *report,"}","}"]
    return "\n".join(lines)+"\n",table


def inputs(stage,key):
    code,table=generate(stage,key)
    return dict(**selection(key),units=UNITS[key],headers=harness.HEADERS,dependencies=SOURCES,
                generator=file_hash(SRC/"toca_position.py"),candidate=hashlib.sha256((code+table).encode()).hexdigest())


def shadow(work,key):
    import dtm_host as host
    # Keep the existing dry-stock / ordered kick / exit comparison but
    # replace the entire candidate. There is no cleanup or DIV change here.
    paths=harness.shadow(work,key)
    vu=paths[1]
    stage=host.BUILD.parent
    code=once(vu.read_text(),harness.generate(stage,key)[0],generate(stage,key)[0])
    code=once(code,"#define TOCA_NORMAL_SHADOW","#define TOCA_MATRIX_COUNT")
    code=once(code,"toca_normal::vectors","(unsigned long long)toca_matrix::fast")
    code=once(code,"[normal-check]","[position-check]")
    code=code.replace("toca_normal::","toca_position::")
    if "toca_normal" in code or "toca_recip" in code: raise ValueError("mixed VU candidates")
    anchor="    if(f%100) return;\n    std::fprintf(stderr,\"[position-check]"
    counts="".join(f",toca_position::transforms[{i}]" for i in range(len(PROGRAMS[key])))
    code=once(code,anchor,r'''    if(f%100) return;
    std::fprintf(stderr,"[position-count] %u %llu'''+(" %llu"*len(PROGRAMS[key]))+
              r'''\n",f,(unsigned long long)toca_matrix::slow'''+counts+''');
    std::fprintf(stderr,"[position-check]''')
    vu.write_text(code)
    return paths


def coverage(log,key,blocks):
    if "[normal-check]" in log: raise ValueError("wrong position shadow")
    data=harness.coverage(log.replace("[position-check]","[normal-check]"),key,blocks)
    fast=data.pop("vectors")
    lines=[s for s in log.splitlines() if s.startswith("[position-count]")]
    prior=[0]*len(PROGRAMS[key])
    slow=0
    for b,line in zip(data["blocks"],lines,strict=True):
        f,n,*values=map(int,line.split()[1:])
        delta=[y-x for x,y in zip(prior,values,strict=True)]
        if (f!=b["first"]+100 or n<slow or min(delta)<0 or
                sum(delta)!=b["vectors"]+n-slow):
            raise ValueError("inconsistent fallback or position counts")
        b.update(fast=b.pop("vectors"),slow=n-slow,programs=delta)
        prior,slow=values,n
    if min(prior)<=0 or sum(prior)!=fast+slow: raise ValueError("missing affine transform")
    return dict(data,fast=fast,slow=slow,transforms=dict(zip(PROGRAMS[key],prior,strict=True)))
