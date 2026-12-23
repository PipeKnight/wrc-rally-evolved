"""Use the exact VF00.w reciprocal in the most sampled VU1 programs only."""
from collections import Counter
import hashlib
import json
import re

from pilot_manifest import file_hash
from profile_frontend import once
from toca_leaf import HEADERS,SRC
from toca_ram import CONFIG


# Entry, static DIV sites, full drive dispatches. Select from main-thread
# samples, in descending hit order, independently of any timing comparison.
PROGRAMS={
    "dtm":{"CF97DA6E36A7A699":("0238",9,5498532),"C25CC7A60EED068B":("0018",4,9691409),
           "6B92479C1DDBAC4E":("0CF0",4,2031091),"42976C412071CD2F":("2420",2,749434)},
    "osc":{"F2B7FD5E9106CC15":("2410",3,3038227),"93237EA1DD0758CF":("2358",9,3252439),
           "B424C39FC551A4D9":("3048",6,11619146),"4298CE24065B1A2D":("1318",9,900325),
           "DC18DD6C1DF72D56":("1D00",2,759530),"F64CB6FE68039520":("1158",3,1916361),
           "B7534FC1C9DC3EDB":("0518",3,754905),"007ACDE9EEAA5056":("1D10",3,178731)},
}
UNITS={
    "dtm":["21b3c7ccaec3e4a39654c6a5f4f815cc2839f42b7e8a337a8f433810cbaa34e8",
           "eff6a5002712e7633046f443ca74ef1d3b1d5b41c7ce0b2c6975214ffb1117b7",
           "386aa7880be45a75081d599c7d175a21159faf9195a2b1a223b29f8cca4df262"],
    "osc":["967e7a7e934476a41a32ac71eb41feb9dea9c958b3051c9d862331dff900c75a",
           "f5ab0f33a27db26fe1c4d35b1d2448492ee7204a014aa6a939f14afc621af149",
           "82f198831b420a1eb2490071b3bb623b1d0af44959bde6067780d6d9808dcb64"],
}
SITE=re.compile(r"const std::uint32_t qb = fl\.begin_q\(r\); vu::div\(r, r\.vf\[0\]\.w\[3\], "
                r"r\.vf\[\d+\]\.w\[[0-3]\]\); fl\.end_q\(r, qb, 7u\);")


def selection(key):
    game,stamp,sha,*_=CONFIG[key]
    root=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"
    path=root/("toca-samples-20261223-"+stamp)/"samples-v1.json"
    if file_hash(path)!=sha: raise ValueError("different main-thread PC profile")
    hits=Counter()
    for symbol,n in json.loads(path.read_bytes())["totals"]["main"].items():
        match=re.match(r"mobile_gen::vu1_([A-F0-9]{16})(?:_c)?\(",symbol)
        if match: hits[match[1]]+=n
    selected={k:n for k,n in hits.most_common() if n>=100}
    if list(selected)!=list(PROGRAMS[key]): raise ValueError("different VU1 selection")
    return dict(samples=sha,vu1=sum(hits.values()),selected=selected)


def schedules(stage,key):
    base=stage/"engine/runtime"
    folder=stage/"ordered-host"/(key+"-vu")
    files=[folder/("vu1_"+s+".cpp") for s in ("000","001","table")]
    if ([file_hash(p) for p in files]!=UNITS[key] or
            any(file_hash(base/"include/ps2"/k)!=v for k,v in HEADERS.items()) or
            file_hash(base/"src/vu_micro.cpp")!="89f66fce9299c2b884f231d2b7cb649c9faa3c2cd18d34105fd75a92d123e13a" or
            file_hash(SRC/"toca_leaf.hpp")!="b56ee7f4e20d1dadb3e6a6439a10898b15226d05211ae996abc6743e76c1685e" or
            file_hash(SRC/"toca_clip_check.hpp")!="31b50b3de218a10da2cc66cf24712f2a1711f85b1c48944ca56554195dd9b22a"):
        raise ValueError("different VU schedules, helpers or shadow")
    source="\n".join(p.read_text() for p in files[:2])
    out={}
    for ident,(pc,sites,_) in PROGRAMS[key].items():
        name="vu1_"+ident
        start=source.index("template <bool kSticky>\nPS2_VU_BODY void "+name+"_b")
        stop=source.index("\n}\n",source.index("\nvoid "+name+"(",start))+3
        code=source[start:stop]
        if (code.count("vu::div(")!=sites or len(SITE.findall(code))!=sites or
                f"vu::entry() - {int(pc,16)}u" not in code or code.count("vu::interpret(")!=1):
            raise ValueError("different entry or Q dependencies for "+ident)
        out[ident]=code
    return out,files[-1].read_text()


def generate(stage,key):
    programs,table=schedules(stage,key)
    lines=['#include "toca_recip.hpp"','#include <cstdio>',"namespace toca_recip {",
           f"inline Count visits[{len(programs)}]{{}};"]
    report=[]
    for i,(ident,code) in enumerate(programs.items()):
        name="vu1_"+ident
        anchor=f"void {name}(Vu0Regs &r, std::uint8_t *mem) {{"
        lines.append(once(code.replace("vu::div(","quotient("),anchor,anchor+f"\n    ++visits[{i}];"))
        table=once(table,name+", 1}","toca_recip::"+name+", 1}")
        report.append(f'    std::fprintf(stderr,"[recip-program] {ident} %llu\\n",visits[{i}]);')
    lines+=["void report(bool enabled){",
            r'    std::fprintf(stderr,"[toca-recip] %u %llu\n",unsigned(enabled),fallback);',
            *report,"}","}"]
    return "\n".join(lines)+"\n",table


def inputs(stage,key):
    code,table=generate(stage,key)
    return dict(**selection(key),units=UNITS[key],generator=file_hash(SRC/"toca_recip.py"),
                helper=file_hash(SRC/"toca_recip.hpp"),headers=HEADERS,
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
bool checking_recip=false;
toca_clip::Trace recip_trace;""")
    a="    if (g_reference_dry) return;"
    code=once(code,a,"    if(checking_recip) recip_trace.kick(g_reference_dry,address,g_vu1,g_vu1_mem);\n"+a)
    a="void register_programs(const Program *programs, std::uint32_t count) {"
    marker=r"""template<ProgramFn Stock,ProgramFn Candidate,unsigned PC>
static void check_recip(Vu0Regs& r,std::uint8_t* mem){
    if(checking_recip || g_reference_dry || g_capture || &r!=&g_vu1 || mem!=g_vu1_mem ||
       entry()!=PC || r.vf[0].w[3]!=fp::kOne) std::abort();
    checking_recip=true;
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
    recip_trace.finish();
    if(std::memcmp(after,mem,sizeof after) || std::memcmp(&r,&expected,sizeof r)) std::abort();
    checking_recip=false;
}
void recip_boundary(unsigned f){
    if(checking_recip || g_reference_dry || toca_recip::fallback) std::abort();
    if(f%100) return;
    std::fprintf(stderr,"[recip-check] %u %llu %llu %llu %llu@format@\n",f,toca_recip::divisions,
                 recip_trace.kicks,recip_trace.multiple,toca_recip::fallback@counts@);
}
"""
    marker=once(marker,"@format@"," %llu"*len(names))
    marker=once(marker,"@counts@","".join(f",toca_recip::visits[{i}]" for i in range(len(names))))
    code=once(code,a,marker+a)
    a="\n    for (Vu0Entry &entry : g_vu0_entries) entry.generation = 0;"
    checks=[]
    for ident,(pc,_,_) in PROGRAMS[key].items():
        checks.append(f"""
    if(auto it=g_programs.find(0x{ident}ull);it!=g_programs.end()){{
        const auto fn=check_recip<mobile_gen::vu1_{ident},toca_recip::vu1_{ident},0x{pc}u>;
        if(it->second==mobile_gen::vu1_{ident}) it->second=fn;
        else if(it->second!=fn) std::abort();
    }}""")
    code=once(code,a,"".join(checks)+a)
    vu.write_text('#define TOCA_RECIP_SHADOW\n#include "toca_clip_check.hpp"\n'+decl+src+code)
    main=work/"main.cpp"
    a="        toca_frontend::boundary(f);"
    main.write_text("namespace ps2::vu { void recip_boundary(unsigned); }\n"+
                    once(main.read_text(),a,a+"\n        ps2::vu::recip_boundary(f);"))
    return paths


def coverage(log,key,blocks):
    lines=[s for s in log.splitlines() if s.startswith("[recip-check]")]
    visits=Counter()
    kicks=divisions=multiple=0
    records=[]
    for b,line in zip(blocks,lines,strict=True):
        f,n,q,m,fallback,*counts=map(int,line.split()[1:])
        old=kicks
        for ident,(pc,_,_) in PROGRAMS[key].items():
            calls,issued,_=b["programs"].get(f"{ident}/{pc}/0/0",[0,0,0])
            visits[ident]+=calls
            kicks+=issued
        if (line.split()[0]!="[recip-check]" or f!=b["first"]+100 or fallback or
                counts!=[visits[k] for k in PROGRAMS[key]] or
                q!=kicks or not 0<=2*(m-multiple)<=q-old or n<=divisions):
            raise ValueError("wrong reciprocal dispatches, kicks or shadow boundaries")
        records.append(dict(first=b["first"],divisions=n-divisions,kicks=q-old,multiple=m-multiple))
        divisions,multiple=n,m
    if not multiple or visits!={k:v[2] for k,v in PROGRAMS[key].items()}:
        raise ValueError("unmatched reciprocal programs")
    return dict(visits=dict(visits),divisions=divisions,kicks=kicks,multiple=multiple,fallback=0,blocks=records)
