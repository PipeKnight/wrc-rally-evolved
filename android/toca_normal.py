"""Specialize eager VU1 cleanup on the sampled programs, with the original DIV and schedule."""
from collections import Counter
import hashlib
import re

from pilot_manifest import file_hash
from profile_frontend import once
from toca_leaf import HEADERS,SRC
from toca_recip import PROGRAMS,UNITS,schedules,selection


OPS={"vfix":"clean","vshadow":"shadow","vqd":"broadcast","vaddd":"plus","vsubd":"minus",
     "vmuld":"product","vmaddd":"madd","vmsubd":"msub"}
SITES={"dtm":[202,93,278,184],"osc":[263,195,117,201,199,52,134,263]}
CALL=re.compile(r"\b("+"|".join(OPS)+r")(?=\()")


def specialize(code,expected):
    out,n=CALL.subn(lambda m:"toca_normal::"+OPS[m[1]],code)
    if n!=expected or CALL.search(out):
        raise ValueError("changed cleanup sites")
    return out


def generate(stage,key):
    programs,table=schedules(stage,key)
    lines=['#include "toca_normal.hpp"','#include <cstdio>',"namespace toca_normal {",
           f"inline Count visits[{len(programs)}]{{}};"]
    report=[]
    for i,((ident,code),n) in enumerate(zip(programs.items(),SITES[key],strict=True)):
        name="vu1_"+ident
        anchor=f"void {name}(Vu0Regs &r, std::uint8_t *mem) {{"
        lines.append(once(specialize(code,n),anchor,anchor+f"\n    ++visits[{i}];"))
        table=once(table,name+", 1}","toca_normal::"+name+", 1}")
        report.append(f'    std::fprintf(stderr,"[normal-program] {ident} %llu\\n",visits[{i}]);')
    lines+=["void report(bool enabled){",r'    std::fprintf(stderr,"[toca-normal] %u\n",unsigned(enabled));',
            *report,"}","}"]
    return "\n".join(lines)+"\n",table


def inputs(stage,key):
    code,table=generate(stage,key)
    return dict(**selection(key),units=UNITS[key],headers=HEADERS,sites=SITES[key],
                sources={p:file_hash(SRC/p) for p in ("toca_normal.py","toca_normal.hpp","toca_recip.py",
                                                       "toca_clip_check.hpp")},
                candidate=hashlib.sha256((code+table).encode()).hexdigest())


def shadow(work,key):
    import dtm_host as host
    from toca_frontend import instrument
    paths=instrument(work)
    vu=paths[1]
    src,_=generate(host.BUILD.parent,key)
    names=["vu1_"+k for k in PROGRAMS[key]]
    decl="namespace mobile_gen {\n"+"".join(
        f"void {n}(ps2::Vu0Regs&,std::uint8_t*);\n" for n in names)+"}\n"
    code=once(vu.read_text(),"bool g_reference_dry = false;","""bool g_reference_dry = false;
bool checking_normal=false;
toca_clip::Trace normal_trace;""")
    a="    if (g_reference_dry) return;"
    code=once(code,a,"    if(checking_normal) normal_trace.kick(g_reference_dry,address,g_vu1,g_vu1_mem);\n"+a)
    a="void register_programs(const Program *programs, std::uint32_t count) {"
    marker=r"""template<ProgramFn Stock,ProgramFn Candidate,unsigned PC>
static void check_normal(Vu0Regs& r,std::uint8_t* mem){
    if(checking_normal || g_reference_dry || g_capture || &r!=&g_vu1 || mem!=g_vu1_mem ||
       entry()!=PC) std::abort();
    checking_normal=true;
    Vu0Regs initial,expected;
    std::uint8_t before[16384],after[16384];
    std::memcpy(&initial,&r,sizeof r);
    std::memcpy(before,mem,sizeof before);
    g_reference_dry=true;
    Stock(r,mem);
    g_reference_dry=false;
    std::memcpy(&expected,&r,sizeof r);
    std::memcpy(after,mem,sizeof after);
    std::memcpy(&r,&initial,sizeof r);
    std::memcpy(mem,before,sizeof before);
    Candidate(r,mem);
    normal_trace.finish();
    if(std::memcmp(after,mem,sizeof after) || std::memcmp(&r,&expected,sizeof r)) std::abort();
    checking_normal=false;
}
void normal_boundary(unsigned f){
    if(checking_normal || g_reference_dry) std::abort();
    if(f%100) return;
    std::fprintf(stderr,"[normal-check] %u %llu %llu %llu@format@\n",f,toca_normal::vectors,
                 normal_trace.kicks,normal_trace.multiple@counts@);
}
"""
    marker=once(marker,"@format@"," %llu"*len(names))
    marker=once(marker,"@counts@","".join(f",toca_normal::visits[{i}]" for i in range(len(names))))
    code=once(code,a,marker+a)
    a="\n    for (Vu0Entry &entry : g_vu0_entries) entry.generation = 0;"
    checks=[]
    for ident,(pc,_,_) in PROGRAMS[key].items():
        checks.append(f"""
    if(auto it=g_programs.find(0x{ident}ull);it!=g_programs.end()){{
        const auto fn=check_normal<mobile_gen::vu1_{ident},toca_normal::vu1_{ident},0x{pc}u>;
        if(it->second==mobile_gen::vu1_{ident}) it->second=fn;
        else if(it->second!=fn) std::abort();
    }}""")
    code=once(code,a,"".join(checks)+a)
    vu.write_text('#define TOCA_NORMAL_SHADOW\n#include "toca_clip_check.hpp"\n'+decl+src+code)
    main=work/"main.cpp"
    a="        toca_frontend::boundary(f);"
    main.write_text("namespace ps2::vu { void normal_boundary(unsigned); }\n"+
                    once(main.read_text(),a,a+"\n        ps2::vu::normal_boundary(f);"))
    return paths


def coverage(log,key,blocks):
    lines=[s for s in log.splitlines() if s.startswith("[normal-check]")]
    visits=Counter()
    kicks=vectors=multiple=0
    records=[]
    for b,line in zip(blocks,lines,strict=True):
        f,n,q,m,*counts=map(int,line.split()[1:])
        old=kicks
        for ident,(pc,_,_) in PROGRAMS[key].items():
            calls,issued,_=b["programs"].get(f"{ident}/{pc}/0/0",[0,0,0])
            visits[ident]+=calls
            kicks+=issued
        if (line.split()[0]!="[normal-check]" or f!=b["first"]+100 or
                counts!=[visits[k] for k in PROGRAMS[key]] or
                q!=kicks or not 0<=2*(m-multiple)<=q-old or n<=vectors):
            raise ValueError("wrong cleanup dispatches, kicks or shadow boundaries")
        records.append(dict(first=b["first"],vectors=n-vectors,kicks=q-old,multiple=m-multiple))
        vectors,multiple=n,m
    if not multiple or visits!={k:v[2] for k,v in PROGRAMS[key].items()}:
        raise ValueError("unmatched cleanup programs")
    return dict(visits=dict(visits),vectors=vectors,kicks=kicks,multiple=multiple,blocks=records)
