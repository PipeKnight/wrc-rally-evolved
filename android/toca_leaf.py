"""Specialize two translated VU1 leaves in private staging; keep the original functions as controls."""
import hashlib
from pathlib import Path
import re

from pilot_manifest import file_hash
from profile_frontend import once


SRC=Path(__file__).resolve().parent
LEAVES={
    "dtm":("C25CC7A60EED068B","0018",9691409,"bbed5d6d158da036cfae9ca92d8bd4677cea4d2becaf9891e53e4a0181257114"),
    "osc":("B424C39FC551A4D9","3048",11619146,"b38b871c227f02de768a152e0e34cd4ab49f15bbbc7f592458e31373942aabf7"),
}
HEADERS={"fpu.hpp":"44919f24bb607e424831919710d93ed908b0a3a366d36342b0da0bed6c007103",
         "vu.hpp":"b585332451592efe15509134bae553b366a014b372d837ba91fd4445e52d244f",
         "vu_ops.hpp":"6a5d582969b3f0afeec41700b0a6ad3c0ffe19faab46deb413560210eb2cfea1"}


def extract(unit,key):
    ident,pc,_,digest=LEAVES[key]
    name="vu1_"+ident
    start=unit.index("template <bool kSticky>\nPS2_VU_BODY void "+name+"_b")
    stop=unit.index("\n}\n",unit.index("\nvoid "+name+"(",start))+3
    leaf=unit[start:stop]
    if hashlib.sha256(leaf.encode()).hexdigest()!=digest:
        raise ValueError("unrecognized translated VU1 schedule")
    return leaf


def specialize(leaf,key):
    ident,pc,_,_=LEAVES[key]
    name="vu1_"+ident
    # Keep the generated flags, delayed Q reads, memory order and wrap.
    # Each leaf has a single unconditional last kick followed by a fixed
    # branch to E. End the non-aliasing region *before* handing the global
    # VU data memory back to the real GIF reader.
    first=leaf.index("    v4u n1 =")
    vi=leaf.index("    std::uint16_t i1")
    start=leaf.index("    goto L_"+pc+";")
    begin=leaf.index("L_"+pc+":")
    exit_line,=[l for l in leaf[start:begin].splitlines() if l.startswith("    if (ending) { ")]
    kick=leaf.index("vkick_last(")
    last=leaf.rindex("L_",begin,kick)
    wrapper=leaf.index("\n}",kick)
    code=leaf[begin:last]
    if key=="dtm":
        # 0068 -> 0088: 4 cycles, 00C0 -> 00E8: 5. At 00E8 the
        # lower read precedes the upper write. 00E8 -> 0138/01A0 is
        # >= 4; 0180 -> 0138 on the back edge or 01A0 on exit is 4.
        if code.count("fl.clip()")!=4: raise ValueError("unexpected CLIP reads")
        code=code.replace("fl.clip()","r.clip").replace("fl.set_clip(r.clip, fl.t - 4u);","")
        code=code.replace("fl.set_clip(uclip, fl.t);","")
    code,n=re.subn(r"vu::div\(r, r.vf\[0\].w\[3\], (r.vf\[\d+\].w\[3\])\);",r"divide(r, \1);",code)
    if n!=(4 if key=="dtm" else 6) or "fl.clip" in code or "fl.set_clip" in code:
        raise ValueError("unexpected divisor or CLIP dependency")
    code=once(code,"vu::top()","top")
    body=(leaf[:first]+leaf[vi:start]+"""
    const auto top=vu::top();
    auto packet=[&](Vu0Regs& __restrict r,std::uint8_t* __restrict mem) __attribute__((always_inline)) {
"""+leaf[first:vi]+code+"""
    };
    packet(r,mem);
    """+leaf[kick:leaf.index(";",kick)+1]+"\n    "+exit_line[len("    if (ending) { "):-2]+leaf[wrapper:])
    anchor="void "+name+"(Vu0Regs &r, std::uint8_t *mem) {"
    return once(body,anchor,anchor+f"""
    if(r.vf[0].w[3]!=fp::kOne || vu::entry()!=0x{pc}u) [[unlikely]] {{
        ++fallback;
        return mobile_gen::{name}(r,mem);
    }}
    ++calls;""")


def generate(base,unit,key):
    include=base.parent/"include/ps2"
    if any(file_hash(include/k)!=h for k,h in HEADERS.items()):
        raise ValueError("changed VU numerical or flag helpers")
    ident,pc,count,_=LEAVES[key]
    name="vu1_"+ident
    leaf=extract(unit.read_text(),key)
    return f"""#include "toca_leaf.hpp"
namespace mobile_gen {{ void {name}(ps2::Vu0Regs&,std::uint8_t*); }}
namespace toca_leaf {{
using namespace ps2;
using namespace ps2::vuops;
inline constexpr std::uint64_t key=0x{ident}ull;
inline constexpr U pc=0x{pc}u;
inline std::uint64_t calls=0,fallback=0;
constexpr auto stock=mobile_gen::{name};
{specialize(leaf,key)}
constexpr auto candidate={name};
}}
"""


def shadow(work,key):
    """Run the original with GIF delivery suppressed, comparing both the kick and the final state."""
    import dtm_host as host
    from toca_frontend import instrument
    paths=instrument(work)
    vu=paths[1]
    src=generate(host.BASE,host.BUILD/f"{key}-vu/vu1_000.cpp",key)
    code=once(vu.read_text(),"bool g_reference_dry = false;",r"""bool g_reference_dry = false;
struct PacketShadow {
    bool active=false;
    unsigned kicks=0,address=0;
    Vu0Regs regs;
    std::uint8_t mem[16384];
    void kick(unsigned dest){
        if(!active) return;
        if(!kicks && g_reference_dry){
            address=dest;
            std::memcpy(&regs,&g_vu1,sizeof regs);
            std::memcpy(mem,g_vu1_mem,sizeof mem);
        }else if(kicks!=1 || g_reference_dry || dest!=address ||
                 std::memcmp(&regs,&g_vu1,sizeof regs) || std::memcmp(mem,g_vu1_mem,sizeof mem)){
            std::abort();
        }
        ++kicks;
    }
} packet_shadow;""")
    code=once(code,"    if (g_reference_dry) return;",
              "    packet_shadow.kick(address);\n    if (g_reference_dry) return;")
    anchor="void register_programs(const Program *programs, std::uint32_t count) {"
    code=once(code,anchor,r"""static void check_packet(Vu0Regs& r,std::uint8_t* mem){
    auto& p=packet_shadow;
    if(p.active || g_reference_dry || g_capture || &r!=&g_vu1 || mem!=g_vu1_mem ||
       entry()!=toca_leaf::pc || r.vf[0].w[3]!=fp::kOne) std::abort();
    p.active=true;
    p.kicks=0;
    Vu0Regs initial,expected;
    std::uint8_t bytes[16384];
    std::memcpy(&initial,&r,sizeof r);
    std::memcpy(bytes,mem,sizeof bytes);
    g_reference_dry=true;
    toca_leaf::stock(r,mem);
    g_reference_dry=false;
    if(p.kicks!=1 || std::memcmp(p.mem,mem,sizeof bytes)) std::abort();
    std::memcpy(&expected,&r,sizeof r);
    std::memcpy(&r,&initial,sizeof r);
    std::memcpy(mem,bytes,sizeof bytes);
    toca_leaf::candidate(r,mem);
    if(p.kicks!=2 || std::memcmp(p.mem,mem,sizeof bytes) || std::memcmp(&r,&expected,sizeof r)) std::abort();
    p.active=false;
}
void leaf_report(){
    if(packet_shadow.active || g_reference_dry) std::abort();
    std::fprintf(stderr,"[toca-leaf] %016llX %llu %llu\n",(unsigned long long)toca_leaf::key,
                 (unsigned long long)toca_leaf::calls,(unsigned long long)toca_leaf::fallback);
}
"""+anchor)
    anchor="\n    for (Vu0Entry &entry : g_vu0_entries) entry.generation = 0;"
    code=once(code,anchor,"""
    if(auto it=g_programs.find(toca_leaf::key);it!=g_programs.end()){
        if(it->second==toca_leaf::stock) it->second=check_packet;
        else if(it->second!=check_packet) std::abort();
    }"""+anchor)
    vu.write_text(src+code)
    main=work/"main.cpp"
    main.write_text("namespace ps2::vu { void leaf_report(); }\n"+
                    once(main.read_text(),"    geometry::finish();","    geometry::finish();\n    ps2::vu::leaf_report();"))
    return paths


def receipt(log,key,blocks):
    ident,pc,count,digest=LEAVES[key]
    rows=[s for s in log.splitlines() if s.startswith("[toca-leaf]")]
    stats=[b["programs"].get(f"{ident}/{pc}/0/0",[0,0,0]) for b in blocks]
    if (rows!=[f"[toca-leaf] {ident} {count} 0"] or sum(r[0] for r in stats)!=count or
            any(n!=k for n,k,_ in stats)):
        raise ValueError("unmatched leaf shadow, fallback or kick count")
    return dict(key=ident,entry=pc,schedule=digest,calls=count,kicks=count,words=sum(r[2] for r in stats))
