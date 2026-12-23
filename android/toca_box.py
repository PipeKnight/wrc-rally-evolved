"""Specialize the fixed VU0 corner schedule, keeping generated VI and min/max operations local."""
import hashlib
import re
import struct

from pilot_manifest import file_hash
from profile_frontend import once
from toca_leaf import HEADERS


KEY="3C0FD9FAC95B8BE1"
BODY="b29d843a82e0d7432adac4b5b53cbad0ef64ae2e1fac3a9eb70219fa7a4d88e6"
UNIT="5508eb2edf61c0e044c2513adc109a4d7052a78a406a3dace5f891ee331b93b4"
NAME="vu0_"+KEY


def extract(unit):
    start=unit.index("void "+NAME+"(")
    body=unit[start:unit.index("\n}\n",start)+3]
    if hashlib.sha256(body.encode()).hexdigest()!=BODY: raise ValueError("unrecognized VU0 schedule")
    return body


def schedule(body):
    rows=re.findall(r"^L_([A-F0-9]+): .*?\+\+fl.t; (.*)$",body,re.M)
    if ([int(pc,16) for pc,_ in rows]!=list(range(0,912,8)) or body.count("goto ")!=1 or
            body.count("fl.set_mac(")!=88 or body.count("fl.mac()")!=32 or "r.tpc = 912u;" not in body):
        raise ValueError("wrong VU0 control flow")
    lower=[]
    extrema=[]
    writers=[]
    reads=[]
    for cycle,(_,line) in enumerate(rows):
        if "fl.mac()" in line:
            ready=next(i for i in reversed(writers[-8:]) if i+4<=cycle)
            if ready!=cycle-4 or "fp::sub(" not in rows[ready][1]:
                raise ValueError("unexpected delayed MAC dependency")
            reads.append(ready)
        if "fl.set_mac(" in line: writers.append(cycle)
        lower.extend(re.findall(r"set_vi\(r, .*?;",line))
        if "fp::min(" in line or "fp::max(" in line:
            op,=re.findall(r"uw = (fp::m(?:in|ax)\(.*?\));",line)
            dest,=re.findall(r"(r\.vf\[\d+\]\.w\[3\]) = uw;",line)
            extrema.append(f"{dest} = {op};")
    if (len(extrema)!=14 or len(lower)!=104 or any(lower[i:i+12]!=lower[8:20] for i in range(20,104,12)) or
            reads!=[i for i,(_,l) in enumerate(rows) if "fp::sub(" in l]):
        raise ValueError("different corner reductions")
    init="\n    ".join(lower[:8])
    consume="\n        ".join(lower[8:20])
    for i in range(4): consume=consume.replace("fl.mac()",f"mac(flags[{i}])",1)
    return init,consume,"\n    ".join(extrema)


def generate(base,unit):
    if (file_hash(unit)!=UNIT or any(file_hash(base.parent/"include/ps2"/k)!=v for k,v in HEADERS.items())):
        raise ValueError("different VU0 translation or numerical helpers")
    init,consume,extrema=schedule(extract(unit.read_text()))
    # The only stop check in the 114 straight-line instructions is at
    # step 0. No load or store touches VU memory. The 32 delayed reads
    # depend only on the four subtractions for their respective corner.
    return f'''#include "toca_box.hpp"
namespace mobile_gen {{ void {NAME}(ps2::Vu0Regs&,std::uint8_t*); }}
namespace toca_box {{
inline constexpr std::uint64_t key=0x{KEY}ull;
inline std::uint64_t calls=0;
constexpr auto stock=mobile_gen::{NAME};
void {NAME}(Vu0Regs& r,std::uint8_t*){{
    if(vu::stopped()) return;
    ++calls;
    {init}
    v4u x[2],y[2],z[2],xy[4],sticky{{}},last{{}};
    for(unsigned i=0;i<2;++i){{
        x[i]=mul(vload(r.vf[28]),vsplat(r.vf[1+i].w[0]));
        y[i]=mul(vload(r.vf[29]),vsplat(r.vf[1+i].w[1]));
        z[i]=mul(vload(r.vf[30]),vsplat(r.vf[1+i].w[2]));
        sticky|=bits(x[i]);
    }}
    for(unsigned i=0;i<4;++i){{
        xy[i]=add(x[i>>1],y[i&1]);
        sticky|=bits(xy[i]);
    }}
    const auto offset=mul(vload(r.vf[31]),vsplat(fp::kOne));
    const v4u xy_mask{{~0u,~0u,0,0}};
    auto plane=[&](v4u a,v4u b,v4u w){{
        auto value=mul(a,w);
        sticky|=bits(value)&xy_mask;
        return vsel(b,value,xy_mask);
    }};
    const auto a=vload(r.vf[3]),b=vload(r.vf[4]),c=vload(r.vf[5]);
    v4u acc{{}},lo{{}},hi{{}},bound{{}};
#pragma clang loop unroll(disable)
    for(unsigned i=0;i<8;++i){{
        acc=add(xy[i>>1],z[i&1]);
        auto pos=add(acc,offset);
        sticky|=bits(acc)|bits(pos);
        vstore(r.vf[11+i],pos);
        auto w=vsplat(pos[3]);
        lo=plane(vload(r.vf[24]),a,w);
        hi=plane(vload(r.vf[25]),b,w);
        bound=plane(vload(r.vf[27]),c,w);
        v4u flags[]={{bits(sub(pos,lo)),bits(sub(hi,pos)),bits(sub(pos,vload(r.vf[26]))),bits(sub(bound,pos))}};
        sticky|=flags[0]|flags[1]|flags[2]|flags[3];
        last=flags[3];
        {consume}
    }}
    vstore(r.acc,acc);
    vstore(r.vf[3],lo);
    vstore(r.vf[4],hi);
    vstore(r.vf[5],bound);
    {extrema}
    r.mac=mac(last);
    r.status=(r.status&0xff0u)|__builtin_reduce_or(last)|(__builtin_reduce_or(sticky)<<6);
    r.tpc=912u;
}}
constexpr auto candidate={NAME};
}}
'''


def shadow(work):
    import dtm_host as host
    from toca_frontend import instrument
    paths=instrument(work)
    vu=paths[1]
    src=generate(host.BASE,host.BUILD/"osc-vu/vu1_002.cpp")
    anchor="void register_programs(const Program *programs, std::uint32_t count) {"
    code=once(vu.read_text(),anchor,r'''static std::FILE* corners=nullptr;
static unsigned box_field=~0u,box_records=0;
static void check_box(Vu0Regs& r,std::uint8_t* mem){
    if(&r!=&g_cpu.vu0 || mem!=g_vu0_mem || stopped()) std::abort();
    Vu0Regs expected;
    std::uint8_t bytes[4096];
    std::memcpy(&expected,&r,sizeof r);
    std::memcpy(bytes,mem,sizeof bytes);
    static_assert(sizeof r==608);
    unsigned field=frame_count();
    if(field!=box_field){
        if(!corners) corners=std::fopen("box.bin","wb");
        unsigned header[]={0x31584f42,field};
        if(!corners || !std::fwrite(header,sizeof header,1,corners) ||
           !std::fwrite(&toca_box::calls,8,1,corners) || !std::fwrite(&r,sizeof r,1,corners)) std::abort();
        box_field=field;
        ++box_records;
    }
    toca_box::stock(expected,bytes);
    toca_box::candidate(r,mem);
    if(std::memcmp(&r,&expected,sizeof r) || std::memcmp(bytes,mem,sizeof bytes)) std::abort();
}
void box_report(){
    if(!corners || std::fclose(corners)) std::abort();
    std::fprintf(stderr,"[toca-box] %016llX %llu %u\n",(unsigned long long)toca_box::key,
                 (unsigned long long)toca_box::calls,box_records);
}
'''+anchor)
    anchor="\n    for (Vu0Entry &entry : g_vu0_entries) entry.generation = 0;"
    code=once(code,anchor,"""
    if(auto it=g_vu0_programs.find(toca_box::key);it!=g_vu0_programs.end()){
        if(it->second==toca_box::stock) it->second=check_box;
        else if(it->second!=check_box) std::abort();
    }"""+anchor)
    vu.write_text(src+code)
    main=work/"main.cpp"
    main.write_text("namespace ps2::vu { void box_report(); }\n"+
                    once(main.read_text(),"    geometry::finish();","    geometry::finish();\n    ps2::vu::box_report();"))
    return paths


def receipt(log,path):
    row,=[s for s in log.splitlines() if s.startswith("[toca-box]")]
    tag,key,n,records=row.split()
    calls=int(n)
    data=path.read_bytes()
    if tag!="[toca-box]" or key!=KEY or len(data)!=624*int(records) or not 0<int(records)<=3900:
        raise ValueError("missing VU0 corpus")
    blocks=[0]*39
    prev=5099
    for off in range(0,len(data),624):
        magic,f,start=struct.unpack_from("<IIQ",data,off)
        if magic!=0x31584f42 or not prev<f<9000 or not start<calls or (not off and start):
            raise ValueError("wrong VU0 field or dispatch")
        if off:
            if start<=prior: raise ValueError("unordered VU0 corpus")
            blocks[(prev-5100)//100]+=start-prior
        prev,prior=f,start
    blocks[(prev-5100)//100]+=calls-prior
    if min(blocks)<=0 or sum(blocks)!=calls: raise ValueError("incomplete VU0 minute")
    return dict(key=KEY,schedule=BODY,calls=calls,records=int(records),blocks=blocks)
