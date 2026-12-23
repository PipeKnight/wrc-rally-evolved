"""Specialize serial command lengths, fences and deferred VU starts on top of stream v1."""
import re

from profile_frontend import once
import toca_stream


SRC=toca_stream.SRC


def generate(base,out,*,shadow=False):
    toca_stream.generate(base,out,shadow=shadow)
    path=out/"vif.cpp"
    code=path.read_text()
    start=code.index("unsigned long long serial_nops=0;")
    stop=code.index("std::size_t run(int unit,",start)
    loop=code[start:stop]
    # The stream path already proved VIF1, EE, no shadow and no VU worker.
    # Retain the engine's exact TOPS/ITOP and deferred-launch transitions.
    begin=code.index("        u.top = u.tops;")
    launch=code[begin:code.index("        if (c.dry) return;",begin)]
    launch=once(launch,"        if (u.ofst != 0 && defer_enabled()) {","        {")
    helper=r"""
unsigned long long burst_cycles=0,burst_fences=0,burst_starts=0;
inline __attribute__((always_inline)) void burst_flush(Unit& u){
    if(!u.vu_pending) return;
    u.vu_pending=false;
    vu::set_tops(u.top,u.itop);
    vu::run(1,u.vu_addr);
}

inline __attribute__((always_inline)) std::uint32_t burst_words(std::uint32_t cmd,const Unit& u){
    const auto op=cmd>>24;
    if(op<0x20) return 0;
    if(u.cycle==0x103 || u.cycle==0x101){
        const auto n=1u+(((cmd>>16)-1u)&255u);
        switch(op){
        case 0x6C: return 4*n;
        case 0x68: return 3*n;
        case 0x6E: return n;
        case 0x74: return 2*n;
        }
    }
    return data_words(cmd,u);
}
"""
    control=r"""
    if(op==0x01){
        u.code=cmd;
        ++g_commands[1][op];
        ++burst_cycles;
        u.cycle=cmd&0xffffu;
        if((u.cycle&255u)<=write_length(u)) burst_flush(u);
        return true;
    }
    if(op==0x10 || op==0x11 || op==0x13){
        burst_flush(u);
        u.code=cmd;
        ++g_commands[1][op];
        ++burst_fences;
        return true;
    }
    if((op==0x17 || op==0x14 || op==0x15) && u.ofst && defer_enabled()){
        // The previous program can change TPC. Read it only after that kick.
        burst_flush(u);
        u.code=cmd;
        ++g_commands[1][op];
        ++burst_starts;
        const auto address=op==0x17 ? vu::tpc(1) : (cmd&0xffffu)*8u;
"""+once(launch,"            return;","            return true;")+"""
    }
"""
    loop=once(loop,"    if((op!=0x6C",control+"    if((op!=0x6C")
    loop=once(loop,"if (!keep) flush_vu(1);","if (!keep) burst_flush(u);")
    length="const std::uint32_t need = burst_words(cmd, u);"
    if shadow: length+="\n        if(need!=data_words(cmd,u)) std::abort();"
    loop=once(loop,"const std::uint32_t need = data_words(cmd, u);",length)
    code=code[:start]+helper+loop+code[stop:]
    path.write_text(once(code,"    toca_unpack::report();",r"""    toca_unpack::report();
    std::fprintf(stderr,"[toca-burst] %u %llu %llu %llu\n",unsigned(toca_unpack::enabled),
                 burst_cycles,burst_fences,burst_starts);"""))


def receipt(log,game,enabled):
    prior=toca_stream.receipt(log,game,enabled)
    stats,=re.findall(r"^\[vif1\] ((?:[0-9A-F]{2}:\d+ ?)+)$",log,re.M)
    counts={k:int(n) for k,n in (s.split(":") for s in stats.split())}
    expected=[counts["01"],counts["10"]+counts["11"]+counts["13"],
              counts["14"]+counts.get("15",0)+counts["17"]]
    cycles,fences,starts=expected if enabled else (0,0,0)
    lines=[line for line in log.splitlines() if line.startswith("[toca-burst]")]
    if type(enabled)!=bool or lines!=[f"[toca-burst] {int(enabled)} {cycles} {fences} {starts}"]:
        raise ValueError(f"unmatched STCYCL, fences or deferred starts: {lines} vs {expected}")
    return dict(**prior,cycles=cycles,fences=fences,starts=starts)
