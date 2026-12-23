"""Specialize four complete VIF1 sequences without changing the general decoder."""
from pathlib import Path

from pilot_manifest import file_hash
from profile_frontend import once
from toca_role import ENGINE


SRC=Path(__file__).resolve().parent
NAMES=("padded","pairs","signed_rgb","unsigned_rgb","no_rgb","vertices")
PATTERNS={"dtm":"d9ed224e8523128c64cc0680d6255a5e0cd657f69b7c605cf1a35ecc7b8a752c",
          "osc":"35e46bd05a786fc56180c2d6fa775d23962b9bae9c3bf891d47648e20ca3aa8f"}


def sources(base):
    if file_hash(base/"vif.cpp")!=ENGINE["vif.cpp"]: raise ValueError("unmatched VIF decoder")
    return dict(generator=file_hash(SRC/"toca_bundle.py"),helper=file_hash(SRC/"toca_bundle.hpp"),
                vif=ENGINE["vif.cpp"])


def generate(base,work,*,shadow=False):
    sources(base)
    path=work/"vif.cpp"
    code=(path if shadow else base/"vif.cpp").read_text()
    head="std::size_t run(int unit, const std::uint32_t *words, std::size_t count, std::uint64_t base) {"
    start=code.index(head)
    body=code[code.index("    std::size_t pos = 0;",start):code.index("\n}",start)]
    hot="""__attribute__((noinline)) std::size_t bundled(const std::uint32_t* words,
        std::size_t count,std::uint64_t base){
    constexpr int unit=1;
    Unit& u=g_units[1];
    History& h=g_hist[1];
    const Ctx c{u,false,false};
"""
    hook="""        const auto used=toca_bundle::take(words+pos,count-pos,base+pos,u,h,g_commands[1],g_vu1_mem,[]{});
        if(used){ pos+=used; continue; }
"""
    if shadow:
        # The candidate writes only its isolated copy. The unmodified loop runs
        # on real state, contributing exactly one full stock census per command.
        for name in ("Unit","Seen","History"):
            marker="struct "+name+" {"
            code=once(code,marker,marker+"\n    bool operator==(const "+name+"&) const = default;")
        hot+=r"""
    alignas(16) static std::uint8_t scratch[16384];
    std::uint64_t commands[128];
    Unit candidate;
"""
        hook=r"""        candidate=u;
        auto history=h;
        const auto used=toca_bundle::take(words+pos,count-pos,base+pos,candidate,history,commands,scratch,[&]{
            std::memcpy(scratch,g_vu1_mem,sizeof scratch);
            std::memcpy(commands,g_commands[1],sizeof commands);
        });
        if(used){
            if(used>count-pos || stock_run(unit,words+pos,used,base+pos)!=used ||
               !(candidate==u) || !(history==h) ||
               std::memcmp(scratch,g_vu1_mem,sizeof scratch) ||
               std::memcmp(commands,g_commands[1],sizeof commands)) std::abort();
            pos+=used;
            continue;
        }
"""
    a="        const std::uint32_t cmd = words[pos];"
    hot+=once(body,a,hook+a)+"\n}\n\n"
    code=once(code,head,head.replace(" run("," stock_run("))
    wrapper=head+"""
    if(unit==1 && toca_bundle::enabled && !on_vu_thread() && !gs::queue::vu_active() &&
       toca_bundle::separate(words,count,g_vu1_mem))
        return bundled(words,count,base);
    return stock_run(unit,words,count,base);
}

"""
    a="void process(int unit) {"
    code=once(code,a,hot+wrapper+a)
    code=once(code,"void stats() {","void stats() {\n    toca_bundle::report();")
    path.write_text('#include "toca_bundle.hpp"\n'+code)
    return path


def instrument(work):
    from toca_frontend import host,instrument as census
    files=census(work)
    generate(host.BASE,work,shadow=True)
    main=work/"main.cpp"
    a="    std::thread worker;"
    code=once(main.read_text(),a,"    if(geometry::enabled) std::abort();\n    toca_bundle::enabled=true;\n"+a)
    a="        toca_frontend::boundary(f);"
    code=once(code,a,a+r"""
        if(!(f%100)) std::fprintf(stderr,"[bundle-check] %llu %llu %llu %llu %llu %llu %llu\n",
            static_cast<unsigned long long>(f),toca_bundle::padded,toca_bundle::pairs,toca_bundle::signed_rgb,toca_bundle::unsigned_rgb,
            toca_bundle::no_rgb,toca_bundle::vertices);""")
    main.write_text('#include "toca_bundle.hpp"\n'+code)
    return files


def receipt(log,enabled,counts):
    rows=[line for line in log.splitlines() if line.startswith("[toca-bundle]")]
    expected=[counts[k] if enabled else 0 for k in NAMES]
    if type(enabled)!=bool or rows!=["[toca-bundle] "+" ".join(map(str,[int(enabled),*expected]))]:
        raise ValueError("different bundled VIF1 workload")
    return dict(zip(NAMES,expected))


def coverage(log,blocks):
    lines=[line for line in log.splitlines() if line.startswith("[bundle-check]")]
    prior=[0]*len(NAMES)
    checks=[]
    for line,block in zip(lines,blocks,strict=True):
        tag,end,*raw=line.split()
        totals=list(map(int,raw))
        delta=[a-b for a,b in zip(totals,prior,strict=True)]
        pad,pairs,sign,usn,skip,n=delta
        def count(op):
            return sum(v[0] for k,v in block["unpack"].items() if k.startswith(op+"/"))
        triples=sign+usn
        if (tag!="[bundle-check]" or int(end)!=block["first"]+100 or min(delta)<0 or
                not 0<pad+2*pairs<=count("6C") or not 0<triples<=count("6E") or
                triples+skip>min(count("74"),count("68")) or not triples+skip<=n<=256*(triples+skip)):
            raise ValueError("changed bundle limits or census")
        checks.append(dict(first=block["first"],**dict(zip(NAMES,delta))))
        prior=totals
    result=receipt(log,True,dict(zip(NAMES,prior)))
    return dict(blocks=checks,**result)
