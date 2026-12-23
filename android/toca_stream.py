"""Specialize the serial VIF1 command loop in a disposable build, retaining the pinned decoder."""
from pathlib import Path

from profile_frontend import once
import toca_unpack


SRC=Path(__file__).resolve().parent


def patch(code,*,shadow=False):
    """Keep the original partial command, history, stall and fallback execution paths."""
    head="std::size_t run(int unit, const std::uint32_t *words, std::size_t count, std::uint64_t base) {"
    begin=code.index(head)
    loop=code[code.index("    std::size_t pos = 0;",begin):code.index("\n}",begin)]
    # Use the stock pending-program rule before touching memory. In particular
    # a non-relative write may need the result of the preceding MSCNT.
    pending=code[code.index("    if (unit == 1 && u.vu_pending) {"):code.index("    u.code = cmd;")]
    if "if (!keep) flush_vu(1);" not in pending: raise ValueError("review VIF1 ordering")
    before=after=""
    if shadow:
        # The original unpack writes the old span to scratch and contributes
        # exactly one observation to the independent frontend census.
        anchor="void unpack(int unit, std::uint32_t cmd, const std::uint32_t *data, const Ctx &c) {"
        code=once(code,anchor,anchor[:-3]+", std::uint8_t *scratch = nullptr) {")
        code=once(code,"    std::uint8_t *mem = dry ? g_dry_run : vu_data(unit);",
                  "    std::uint8_t *mem = scratch ? scratch : dry ? g_dry_run : vu_data(unit);")
        before="""
    alignas(16) static std::uint8_t scratch[16384];
    const auto bytes=16*(1+(n-1)*cl);
    if(addr>=1024 || bytes>16384-16*addr) return false;
    std::memcpy(scratch+16*addr,g_vu1_mem+16*addr,bytes);"""
        after="""
    unpack(1,cmd,data,c,scratch);
    if(u.num || std::memcmp(scratch+16*addr,g_vu1_mem+16*addr,bytes)) std::abort();"""
    helper=r"""
unsigned long long serial_nops=0;
inline __attribute__((always_inline)) bool serial_write(std::uint32_t cmd,const std::uint32_t* data,const Ctx& c){
    constexpr int unit=1;
    Unit& u=c.u;
    const auto op=cmd>>24;  // including IRQ: any interrupt goes through execute()
    if(!op){
        u.code=cmd;
        ++g_commands[1][0];
        ++serial_nops;
        return true;
    }
    if((op!=0x6C && op!=0x68 && op!=0x6E && op!=0x74) ||
       u.mode || (u.cycle!=0x103 && u.cycle!=0x101)) return false;
"""+pending+"""
    const auto cl=u.cycle&255u;
    const auto num=(cmd>>16)&255u,n=num?num:256u;
    const auto addr=(cmd&1023u)+((cmd&0x8000u)?u.tops:0u);"""+before+"""
    if(!toca_unpack::write(g_vu1_mem,addr,op,n,cl,cmd&0x4000u,u.mask,u.row,data)) return false;
    u.code=cmd;
    ++g_commands[1][op];"""+after+"""
    u.num=0;
    return true;
}

std::size_t serial_run(const std::uint32_t* words,std::size_t count,std::uint64_t base){
    constexpr int unit=1;
    Unit& u=g_units[1];
    History& h=g_hist[1];
    const Ctx c{u,false,false};
"""
    anchor="        execute(unit, cmd, words + start, c);"
    loop=once(loop,anchor,"        if(!serial_write(cmd,words+start,c)) "+anchor.strip())
    code=once(code,head,helper+loop+"\n}\n\n"+head)
    # Test the queue role once per DMA fragment. Leave tickets, the EE
    # shadow and the vector worker on their unmodified paths.
    anchor="    if (shadow(unit)) gs::queue::vu().post(gs::queue::kVif1, count, 0, words, count * 4);"
    code=once(code,anchor,"""    if(unit==1 && toca_unpack::enabled && !gs::queue::vu_active() && !on_vu_thread()){
        Unit& u=g_units[1];
        auto& received=g_hist[1].received;
        const auto base=received;
        received+=count;
        if(u.pending.empty() && !u.stalled){
            const auto used=serial_run(words,count,base);
            if(used<count) u.pending.assign(words+used,words+count);
        }else{
            const auto old=u.pending.size();
            if(count) u.pending.insert(u.pending.end(),words,words+count);
            const auto used=serial_run(u.pending.data(),u.pending.size(),base-old);
            u.pending.erase(u.pending.begin(),u.pending.begin()+static_cast<std::ptrdiff_t>(used));
        }
        return;
    }
"""+anchor)
    code=once(code,"void stats() {",r"""void stats() {
    toca_unpack::report();
    std::fprintf(stderr,"[toca-stream] %u %llu\n",unsigned(toca_unpack::enabled),serial_nops);""")
    return '#include "toca_unpack.hpp"\n'+code


def generate(base,out,*,shadow=False):
    # Override only the private build's include, never the existing APK inputs.
    header=(SRC/"toca_unpack.hpp").read_text()
    (out/"toca_unpack.hpp").write_text(once(header,"inline bool write(","inline __attribute__((always_inline)) bool write("))
    path=out/"vif.cpp"
    path.write_text(patch((path if shadow else base/"vif.cpp").read_text(),shadow=shadow))


def receipt(log,game,enabled):
    hits=toca_unpack.receipt(log,game,enabled)
    nops={"toca2":67200112,"toca3":77109565}[game] if enabled else 0
    lines=[line for line in log.splitlines() if line.startswith("[toca-stream]")]
    if lines!=[f"[toca-stream] {int(enabled)} {nops}"]:
        raise ValueError("unmatched serial VIF1 NOP count")
    return dict(nops=nops,writes=hits)
