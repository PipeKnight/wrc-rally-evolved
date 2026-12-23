"""Specialize complete silent PATH1 scans in the disposable TOCA builds."""
from pathlib import Path

from pilot_manifest import file_hash
from profile_frontend import once


SRC=Path(__file__).resolve().parent
GIF="2fcd220808dd4806044698ab2d6d91a570e7bb6116b78f1b065b78c8881e6729"


def patch(code,*,shadow=False):
    head="void scan(Path &p,"
    if code.count(head)!=1 or code.count("if (!gs_probe::replaying && ((p.regs >>")!=1:
        raise ValueError("review the pinned GIF replay guard")
    call="scan(g_scan[1], data, qwc, true, 1);"
    if code.count(call)!=2: raise ValueError("different PATH1 entry points")
    code=code.replace(call,"scan_one(g_scan[1], data, qwc);")
    oracle=before=after=""
    if shadow:
        # A stock scan of the same input must never emit a side effect for
        # an accepted message. On a miss, run the real stock path just once.
        oracle=code[code.index(head):code.index("\nPath g_scan[4];")]
        oracle=once(oracle,head,"void silent_reference(Path &p,")
        for callback,n in (("keep_path1",2),("gs::signal",1),("gs::frame_set",1),("gs::note_transfer",1)):
            if oracle.count(callback+"(")!=n: raise ValueError("changed GIF scanner callbacks")
            oracle=oracle.replace(callback+"(","unexpected_effect(")
        oracle="[[noreturn]] void unexpected_effect(int,std::uint64_t){ std::abort(); }\n"+oracle
        before="""
    const Path initial=p;
    ++toca_path1::packets;
    toca_path1::words+=qwc;"""
        after="""
        auto expected=initial;
        silent_reference(expected,data,qwc,true,1);
        if(p.active!=expected.active || p.nloop!=expected.nloop || p.loop!=expected.loop ||
           p.nreg!=expected.nreg || p.reg!=expected.reg || p.flg!=expected.flg ||
           p.regs!=expected.regs || p.eop!=expected.eop || p.address_data!=expected.address_data)
            std::abort();
        toca_path1::fast_words+=qwc;"""
    body=oracle+"""
inline void scan_one(Path& p,const std::uint8_t* data,std::uint32_t qwc){"""+before+"""
    if(toca_path1::enabled && !gs_probe::replaying && toca_path1::silent(p,data,qwc)){"""+after+"""
        ++toca_path1::accepted;
        return;
    }
    scan(p,data,qwc,true,1);
}
"""
    header='#include "toca_path1.hpp"\n'
    if shadow: header+="namespace toca_path1 { std::uint64_t packets=0,words=0,fast_words=0; }\n"
    return header+once(code,"Path g_scan[4];",body+"\nPath g_scan[4];")


def instrument(work):
    import toca_frontend
    import dtm_host as host
    if file_hash(host.BASE/"gs/gif.cpp")!=GIF: raise ValueError("wrong scanner revision")
    paths=toca_frontend.instrument(work)
    gif=work/"gif.cpp"
    gif.write_text(patch(gif.read_text(),shadow=True))
    main=work/"main.cpp"
    code=once(main.read_text(),"    std::thread worker;","""    if(geometry::enabled) std::abort();
    toca_path1::enabled=true;
    std::thread worker;""")
    anchor="        toca_frontend::boundary(f);"
    code=once(code,anchor,anchor+r"""
        if(f%100==0){
            using namespace toca_path1;
            std::fprintf(stderr,"[path1-scan] %u %llu %llu %llu %llu\n",unsigned(f),
                (unsigned long long)packets,(unsigned long long)words,
                (unsigned long long)accepted,(unsigned long long)fast_words);
            packets=words=accepted=fast_words=0;
        }""")
    main.write_text('#include "toca_path1.hpp"\nnamespace toca_path1 { extern std::uint64_t packets,words,fast_words; }\n'+code)
    return paths


def receipt(log,blocks):
    lines=[line for line in log.splitlines() if line.startswith("[path1-scan]")]
    checked=[]
    for line,block in zip(lines,blocks,strict=True):
        label,*args=line.split()
        end,n,words,fast,fast_words=map(int,args)
        programs=block["programs"].values()
        if (label!="[path1-scan]" or end!=block["first"]+100 or
                n!=sum(p[1] for p in programs) or words!=sum(p[2] for p in programs) or
                not 0<fast<=n or not fast<=fast_words<=1024*fast or not n-fast<=words-fast_words<=1024*(n-fast)):
            raise ValueError("unmatched PATH1 scanner or VU1 kick coverage")
        checked.append(dict(first=end-100,packets=n,words=words,accepted=fast,fast_words=fast_words))
    if not checked: raise ValueError("missing scanner differential")
    return dict(blocks=checked,**{k:sum(b[k] for b in checked) for k in ("packets","words","accepted","fast_words")})
