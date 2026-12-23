"""Specialize four serial VIF1 writes in disposable pilots, keeping the complete fallback."""
import re

from profile_frontend import once


OPS=("6C","68","6E","74")
COUNTS={"toca2":[80529863,23973589,19565115,19565115],
        "toca3":[80242997,28779043,17940747,23346245]}


def receipt(text,game,enabled):
    line,=[s for s in text.splitlines() if s.startswith("[toca-unpack]")]
    stats,=re.findall(r"^\[vif1\] ((?:[0-9A-F]{2}:\d+ ?)+)$",text,re.M)
    entries=[s.split(":") for s in stats.split()]
    counts={k:int(n) for k,n in entries}
    expected=COUNTS[game]
    fast=expected if enabled else [0]*4
    if (len(entries)!=len(counts) or [counts.get(k) for k in OPS]!=expected or
            line.split()!=["[toca-unpack]",str(int(enabled)),*map(str,fast)]):
        raise ValueError("unmatched VIF1 command or specialized unpack counts")
    return dict(zip(OPS,fast))


def patch(code,*,shadow=False):
    # Keep data_words(), interrupt/stall effects and the shadow EE unchanged.
    # run() supplies separate command storage, never VU data memory.
    header='#include "toca_unpack.hpp"\n'
    anchor="    const std::uint32_t wrap = vu_qwords(unit);"
    start="void unpack(int unit, std::uint32_t cmd, const std::uint32_t *data, const Ctx &c) {"
    before=after=""
    if shadow:
        # Use the staged stock decoder on a scratch copy of the complete
        # destination span, including untouched qwords between vertices.
        original=code[code.index(start):code.index("\nstd::uint32_t data_words(")]
        original=once(original,start,start.replace("unpack(","reference_unpack(std::uint8_t* mem, "))
        original=once(original,"    std::uint8_t *mem = dry ? g_dry_run : vu_data(unit);","")
        original=once(original,'''    if(unit==1 && !dry)
        toca_frontend::input(cmd,u.mode,u.mask,wl,cl,addr,num,unpack_words(cmd,u,num));''',"")
        before="""
        alignas(16) static std::uint8_t reference[16384];
        const auto span=16*(1+(num-1)*cl);
        if(addr>=1024 || span>16384-16*addr) std::abort();
        std::memcpy(reference+16*addr,mem+16*addr,span);"""
        after="""
            reference_unpack(reference,unit,cmd,data,c);
            if(u.num || std::memcmp(reference+16*addr,mem+16*addr,span)) std::abort();"""
    hook="""
    if(toca_unpack::enabled && unit==1 && !dry && !c.vu_thread && !u.mode && wl==1 &&
       (cl==1 || cl==3) && wrap==1024){"""+before+"""
        if(toca_unpack::write(mem,addr,(cmd>>24)&127,num,cl,usn,u.mask,u.row,data)){"""+after+"""
            u.num=0;
            return;
        }
    }"""
    code=once(code,anchor,anchor+hook)
    if shadow: code=once(code,start,original+"\n"+start)
    code=once(code,"void stats() {","void stats() {\n    toca_unpack::report();")
    return header+code


def android(base,out):
    (out/"vif.cpp").write_text(patch((base/"vif.cpp").read_text()))
    path=out/"game.cpp"
    code=once(path.read_text(),"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean unpack){")
    code=once(code,"    toca_sound::mode=mode;","    toca_unpack::enabled=unpack;\n    toca_sound::mode=mode;")
    path.write_text('#include "toca_unpack.hpp"\n'+code)
    path=out/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean unpack);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String variant=args.getString("tocaUnpack","");
                    boolean unpack="1".equals(variant);
                    if((!unpack && !"0".equals(variant)) || !"0".equals(args.getString("geometry")) ||
                       (unpack && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid TOCA unpack arm");
                    tocaSound(cell,detail,inject,unpack);'''))
