"""Specialize the two multi-kick clipping loops without changing their polygon paths."""
import hashlib
import re

from pilot_manifest import file_hash
from profile_frontend import once
from toca_leaf import HEADERS,SRC


# Program, entry, first loop edge, exit, total calls, kicks, VUC1 cases, original schedule.
CLIPS={
    "dtm":("CF97DA6E36A7A699","0238","02C0","03C0",5498532,5780838,846,
           "a25614a47eb1c0246c32f88e5cdadb68550ea34b23ee76ca08cda26765236c3f"),
    "osc":("93237EA1DD0758CF","2358","23E0","24E0",3252439,3322845,318,
           "6984ade2ad0e92af697d85483d2befac4a6b9892241bfdff2280d2b107ca59eb"),
}


def extract(unit,key):
    ident,_,_,_,_,_,_,digest=CLIPS[key]
    name="vu1_"+ident
    a=unit.index("template <bool kSticky>\nPS2_VU_BODY void "+name+"_b")
    b=unit.index("\n}\n",unit.index("\nvoid "+name+"(",a))+3
    code=unit[a:b]
    if hashlib.sha256(code.encode()).hexdigest()!=digest:
        raise ValueError("unrecognized multi-kick schedule")
    return code


def generate(base,unit,key):
    include=base.parent/"include/ps2"
    if any(file_hash(include/k)!=h for k,h in HEADERS.items()):
        raise ValueError("different numerical or pipeline helpers")
    ident,pc,loop,end,*_=CLIPS[key]
    name="vu1_"+ident
    code=extract(unit.read_text(),key)
    a,b=code.index("L_"+loop+":"),code.index("L_"+end+":")
    body=code[a:b]
    # DTM: 02F8 -> 0318 = 7 cycles; 0320 -> 0340 = 4.
    # OSC: 2410 -> 2430 = 5 (read before write); 2430 -> 2450 = 4.
    # All paths enter at the first transform and no cold branch reads CLIP.
    if (code.count("fl.clip()")!=2 or body.count("fl.clip()")!=2 or body.count("fl.set_clip(")!=2 or
            body.count("vclip_value(")!=2 or body.count("goto ")!=1 or "vkick" in body or
            code.count("goto L_"+loop+";")!=3 or "vu::top()" in body):
        raise ValueError("different loop, kick or CLIP dependency")
    body=body.replace("fl.clip()","r.clip").replace("fl.set_clip(uclip, fl.t);","")
    body=body.replace("vclip_value(","planes(")
    body=once(body,"vu::div(r, r.vf[0].w[3], r.vf[2].w[3]);","toca_leaf::divide(r, r.vf[2].w[3]);")
    body=once(body,"vitof(vload(r.vf[1]), 0)","weight(i14)")
    # The cold clipping edges re-enter with their own register shadows and
    # flag pipeline. End the restricted scope before any kick or re-entry.
    body=once(body,"L_"+loop+":","next_vertex:")
    body=once(body,"goto L_"+loop+";","goto next_vertex;")
    code=code[:a]+f"""L_{loop}: {{
    auto vertices=[&](Vu0Regs& __restrict r,std::uint8_t* __restrict mem) __attribute__((always_inline)) {{
{body}
    }};
    vertices(r,mem);
}}
"""+code[b:]
    code=once(code,"fl.set_clip(r.clip, fl.t - 4u);","")
    anchor="void "+name+"(Vu0Regs &r, std::uint8_t *mem) {"
    code=once(code,anchor,anchor+"""
    if(r.vf[0].w[3]!=fp::kOne || vu::entry()!=pc) [[unlikely]] {
        ++fallback;
        return stock(r,mem);
    }
    ++calls;""")
    return f"""#include "toca_clip.hpp"
namespace mobile_gen {{ void {name}(ps2::Vu0Regs&,std::uint8_t*); }}
namespace toca_clip {{
inline constexpr std::uint64_t key=0x{ident}ull;
inline constexpr U pc=0x{pc}u;
inline std::uint64_t calls=0,fallback=0;
constexpr auto stock=mobile_gen::{name};
{code}
constexpr auto candidate={name};
}}
"""


def shadow(work,key):
    import dtm_host as host
    from toca_frontend import instrument
    paths=instrument(work)
    vu=paths[1]
    src=generate(host.BASE,host.BUILD/f"{key}-vu/vu1_000.cpp",key)
    code=once(vu.read_text(),"bool g_reference_dry = false;","""bool g_reference_dry = false;
bool checking_clip=false;
toca_clip::Trace clip_trace;""")
    anchor="    if (g_reference_dry) return;"
    code=once(code,anchor,"    if(checking_clip) clip_trace.kick(g_reference_dry,address,g_vu1,g_vu1_mem);\n"+anchor)
    anchor="void register_programs(const Program *programs, std::uint32_t count) {"
    code=once(code,anchor,r"""static void check_clip(Vu0Regs& r,std::uint8_t* mem){
    if(checking_clip || g_reference_dry || g_capture || &r!=&g_vu1 || mem!=g_vu1_mem ||
       entry()!=toca_clip::pc || r.vf[0].w[3]!=fp::kOne) std::abort();
    checking_clip=true;
    Vu0Regs initial,expected;
    std::uint8_t before[16384],after[16384];
    std::memcpy(&initial,&r,sizeof r);
    std::memcpy(before,mem,sizeof before);
    g_reference_dry=true;
    toca_clip::stock(r,mem);
    g_reference_dry=false;
    std::memcpy(&expected,&r,sizeof r);
    std::memcpy(after,mem,sizeof after);
    std::memcpy(&r,&initial,sizeof r);
    std::memcpy(mem,before,sizeof before);
    toca_clip::candidate(r,mem);
    clip_trace.finish();
    if(std::memcmp(after,mem,sizeof after) || std::memcmp(&r,&expected,sizeof r)) std::abort();
    checking_clip=false;
}
void clip_report(){
    if(checking_clip || g_reference_dry) std::abort();
    std::fprintf(stderr,"[toca-clip] %016llX %llu %llu %llu %llu\n",(unsigned long long)toca_clip::key,
                 (unsigned long long)toca_clip::calls,(unsigned long long)toca_clip::fallback,
                 clip_trace.kicks,clip_trace.multiple);
}
"""+anchor)
    anchor="\n    for (Vu0Entry &entry : g_vu0_entries) entry.generation = 0;"
    code=once(code,anchor,"""
    if(auto it=g_programs.find(toca_clip::key);it!=g_programs.end()){
        if(it->second==toca_clip::stock) it->second=check_clip;
        else if(it->second!=check_clip) std::abort();
    }"""+anchor)
    vu.write_text('#include "toca_clip_check.hpp"\n'+src+code)
    main=work/"main.cpp"
    main.write_text("namespace ps2::vu { void clip_report(); }\n"+
                    once(main.read_text(),"    geometry::finish();","    geometry::finish();\n    ps2::vu::clip_report();"))
    return paths


def receipt(log,key,blocks):
    ident,pc,_,_,calls,kicks,_,digest=CLIPS[key]
    line,=[s for s in log.splitlines() if s.startswith("[toca-clip]")]
    match=re.fullmatch(rf"\[toca-clip\] {ident} {calls} 0 {kicks} (\d+)",line)
    stats=[b["programs"].get(f"{ident}/{pc}/0/0",[0,0,0]) for b in blocks]
    if (not match or not 0<int(match[1])<=min(kicks//2,calls) or
            sum(r[0] for r in stats)!=calls or sum(r[1] for r in stats)!=kicks):
        raise ValueError("different multi-kick coverage, schedule or fallback")
    return dict(key=ident,entry=pc,schedule=digest,calls=calls,kicks=kicks,multiple=int(match[1]),
                words=sum(r[2] for r in stats))
