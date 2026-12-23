"""Specialize the corrected World Tour ESUM schedule in disposable staging."""
import hashlib
import re

from pilot_manifest import file_hash
from profile_frontend import once
import toca_leaf


SRC=toca_leaf.SRC
KEY="F2B7FD5E9106CC15"
NAME="vu1_"+KEY
SCHEDULE="9d7c159c015e0e490deefa16b75103f0a009a3512c566dcc508aa3efeb86c6b6"
CALLS=3038227
WORDS=113848200


def extract(unit):
    a=unit.index("template <bool kSticky>\nPS2_VU_BODY void "+NAME+"_b")
    b=unit.index("\n}\n",unit.index("\nvoid "+NAME+"(",a))+3
    body=unit[a:b]
    if hashlib.sha256(body.encode()).hexdigest()!=SCHEDULE:
        raise ValueError("unrecognized World Tour ESUM schedule")
    return body


def schedule(body):
    """Track P retirement and CLIP age through the prologue, back edge and exit."""
    lines={int(l[2:6],16):l for l in body.splitlines() if l.startswith("L_")}
    if any(f"ks_{pc}[] = {{0, 0}};" not in body for pc in ("2130","2138")):
        raise ValueError("variable loop stalls")
    reads={}
    for loops in (1,2,3):
        t=0
        ready=clip=None
        for pc in [*range(0x1e18,0x2130,8),*list(range(0x2130,0x22f8,8))*loops,*range(0x22f8,0x23f8,8)]:
            line=lines[pc]
            m=re.search(r"fl\.t \+= (\d+)u",line)
            t+=int(m[1]) if m else 1
            if "ep.wait(" in line and ready is not None: t=max(t,ready-1)
            if "ep.issue(" in line: ready=t+12
            if "fl.set_clip(" in line: clip=t
            if "ep.sync(" in line or "fl.clip()" in line:
                # WAITP makes the last P visible even one cycle before retirement.
                new=t>=ready if "ep.sync(" in line else t>=clip+4
                if reads.setdefault(pc,new)!=new: raise ValueError("path-dependent result")
    if (len(reads)!=12 or {k for k,v in reads.items() if not v}!={0x1eb0,0x2048,0x2210,0x2008,0x21c8}):
        raise ValueError("changed P or CLIP delay")
    return reads


def generate(base,unit):
    if any(file_hash(base.parent/"include/ps2"/k)!=v for k,v in toca_leaf.HEADERS.items()):
        raise ValueError("different numerical helpers")
    body=extract(unit.read_text())
    reads=schedule(body)
    a=body.index("    v4u n1 =")
    b=body.index("    std::uint16_t i1")
    c=body.index("    goto L_2410;")
    d=body.index("L_23F8:")
    e=body.index("\n}",d)
    exit_line,=[l for l in body[d:e].splitlines() if l.startswith("    if (ending) { ")]
    finish=once(exit_line[len("    if (ending) { "):-2],"ep.flush(r); ","")
    packet=body[body.index("L_1D10:"):d]
    # 2410 and its delay slot are a fixed, unconditional jump. Stop
    # restricting register/memory accesses before the one observable kick.
    packet=once(packet,"vu::top()","top")
    packet=packet.replace("ep.wait(r, fl.t);","r.p=next_p;")
    packet,n=re.subn(r"ep\.issue\(r, fl\.t, 118u, (\d+)u, 3u, timed_p \? 12u : 0u\);",
                     r"next_p=sum(r.vf[\1]);",packet)
    if n!=9 or packet.count("ep.sync(")!=9 or packet.count("fl.clip()")!=3:
        raise ValueError("different ESUM loop")
    for pc,new in reads.items():
        line,=[l for l in packet.splitlines() if l.startswith(f"L_{pc:04X}:")]
        if "ep.sync(" in line: replacement=once(line,"ep.sync(r, fl.t);","r.p=next_p;" if new else "")
        else: replacement=once(line,"fl.clip()","r.clip" if new else "previous_clip")
        packet=once(packet,line,replacement)
    packet=packet.replace("vclip_value(","toca_clip::planes(")
    packet=packet.replace("r.clip = uclip; fl.set_clip(uclip, fl.t);","previous_clip=r.clip; r.clip=uclip;")
    packet=once(packet,"fl.set_clip(r.clip, fl.t - 4u);","")
    packet,n=re.subn(r"vu::div\(r, r.vf\[0\].w\[3\], (r.vf\[\d+\].w\[3\])\);",r"toca_leaf::divide(r, \1);",packet)
    if n!=3 or "ep." in packet or "fl.set_clip" in packet or packet.count("previous_clip=r.clip;")!=3:
        raise ValueError("unexpected pipeline or divisor")
    header=once(body[:a],"    EfuPipe ep;\n    const bool timed_p = vu::toca_efu_enabled();","")
    code=header+body[b:c]+"""
    const auto top=vu::top();
    auto packet=[&](Vu0Regs& __restrict r,std::uint8_t* __restrict mem) __attribute__((always_inline)) {
    U next_p=r.p,previous_clip=r.clip;
    fl.t+=2u;
"""+body[a:b]+packet+"""
    };
    packet(r,mem);
    vkick_last(daz, 1, i2);
    """+finish+body[e:]
    anchor="void "+NAME+"(Vu0Regs &r, std::uint8_t *mem) {"
    code=once(code,anchor,anchor+"""
    if(!vu::toca_efu_enabled() || r.vf[0].w[3]!=fp::kOne || vu::entry()!=pc) [[unlikely]] {
        ++fallback;
        return stock(r,mem);
    }
    ++calls;""")
    return f"""#include "toca_esum.hpp"
namespace mobile_gen {{ void {NAME}(ps2::Vu0Regs&,std::uint8_t*); }}
namespace toca_esum {{
inline constexpr std::uint64_t key=0x{KEY}ull;
inline constexpr U pc=0x2410u;
inline std::uint64_t calls=0,fallback=0;
constexpr auto stock=mobile_gen::{NAME};
{code}
constexpr auto candidate={NAME};
}}
"""


def shadow(work):
    import dtm_host as host
    paths=toca_leaf.shadow(work,"osc")
    unit=host.BUILD/"osc-vu/vu1_000.cpp"
    vu=paths[1]
    # Reuse the stock single-kick differential, including the dry-run
    # and full memory/state comparisons at both the kick and return.
    code=once(vu.read_text(),toca_leaf.generate(host.BASE,unit,"osc"),"")
    code=code.replace("toca_leaf::","toca_esum::")
    code=once(code,"void leaf_report(){",r'''void leaf_report(){
    std::fprintf(stderr,"[toca-esum] %llu %llu\n",toca_esum::issued,toca_esum::other_z);''')
    vu.write_text("#define TOCA_ESUM_COUNT\n"+generate(host.BASE,unit)+code)
    return paths


def receipt(log,blocks):
    lines=[s for s in log.splitlines() if s.startswith(("[toca-esum]","[toca-leaf]"))]
    count,marker=lines
    tag,n,z=count.split()
    issued,other=map(int,(n,z))
    stats=[b["programs"].get(KEY+"/2410/0/0",[0,0,0]) for b in blocks]
    if (tag!="[toca-esum]" or marker!=f"[toca-leaf] {KEY} {CALLS} 0" or
            any(n!=k for n,k,_ in stats) or [sum(x) for x in zip(*stats)]!=[CALLS,CALLS,WORDS] or
            issued<9*CALLS or issued%3 or not 0<=other<=issued):
        raise ValueError("different World Tour calls, sums or kicks")
    return dict(key=KEY,entry="2410",schedule=SCHEDULE,calls=CALLS,kicks=CALLS,words=WORDS,issued=issued,other_z=other)
