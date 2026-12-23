// Include the disposable translation unit so the test can inspect private
// history, pending payloads and VU state after every DMA fragment.
#include "vif.cpp"
#include <cassert>

using U=std::uint32_t;
using Bytes=std::vector<std::uint8_t>;
static Bytes trace;
static bool worker=false;
static U next_pc;
template<class T> void add(const T& value){
    auto* p=reinterpret_cast<const std::uint8_t*>(&value);
    trace.insert(trace.end(),p,p+sizeof(value));
}
namespace ps2 {
std::uint8_t g_vu0_code[4096],g_vu0_mem[4096],g_vu1_code[16384],g_vu1_mem[16384];
namespace gs {
int download_left(){return 0;}
Bytes trip_fetch(const TripTicket&){std::abort();}
namespace queue {
bool vu_active(){return worker;}
Role& role(){static Role value=Role::Emulation;return value;}
Ring& vu(){static Ring ring;return ring;}
void Ring::post(Type t,U a,U b,const void*,U n){add(t);add(a);add(b);add(n);}
}
}
namespace hw { void intc_raise(unsigned n){add(n);} }
namespace dmac {
U read(U){std::abort();}
void resume(int ch){add(ch);}
}
namespace gif {
void set_path3_masked(bool){std::abort();}
void transfer(int,const std::uint8_t*,U){std::abort();}
void transfer_ticket(int,const gs::TripTicket&,U){std::abort();}
void scan_signals(int,const std::uint8_t*,U){std::abort();}
}
namespace vu {
void code_changed(int){std::abort();}
void set_tops(U top,U itop){add(top);add(itop);}
U tpc(int unit){add(unit);return next_pc;}
void run(int unit,U pc){
    add(unit);add(pc);add(g_vu1_mem);
    next_pc=(pc+8)&16383;
    g_vu1_mem[16*9]^=0x40; // Detect reordered flushes relative to absolute writes.
}
}
namespace vif {
static void snapshot(int unit){
    const auto& u=on_vu_thread()?g_vu_side:g_units[unit];
    for(U v:{u.stat,u.err,u.mark,u.cycle,u.mode,u.num,u.mask,u.code,u.itops,u.base,u.ofst,
             u.tops,u.itop,u.top,u.vu_addr}) add(v);
    add(u.row);add(u.col);add(u.dbf);add(u.stalled);add(u.vu_pending);
    add(u.pending.size());
    for(U v:u.pending) add(v);
    const auto& h=g_hist[hist_index(unit)];
    add(h.head);add(h.received);add(h.unknown);
    for(auto& row:h.last){add(row.cmd);add(row.words);add(row.at);}
    add(g_commands);add(g_vu_starts.load());add(g_vu_held.load());
    add(g_vu1_mem);add(g_vu0_mem);
}
static Bytes drive(const std::vector<U>& tape,size_t split,int unit,bool fast){
    reset();reset_vu_side();
    trace.clear();
    next_pc=0x3008;
    std::memset(g_vu1_mem,0xa5,sizeof g_vu1_mem);
    std::memset(g_vu0_mem,0x55,sizeof g_vu0_mem);
    std::memset(g_commands,0,sizeof g_commands);
    g_vu_starts=0;g_vu_held=0;
    serial_nops=0;
#ifdef TEST_BURST
    burst_cycles=burst_fences=burst_starts=0;
#endif
    std::memset(toca_unpack::hits,0,sizeof toca_unpack::hits);
    toca_unpack::enabled=fast;
    transfer_words(unit,tape.data(),split);
    snapshot(unit);
    transfer_words(unit,tape.data()+split,tape.size()-split);
    snapshot(unit);
    while(!on_vu_thread() && g_units[unit].stalled){
        write(unit,0x10,8);
        snapshot(unit);
    }
    flush(unit);
    snapshot(unit);
    assert((serial_nops!=0)==(fast && !worker && unit==1));
    for(auto n:toca_unpack::hits) assert(bool(n)==(fast && !worker && unit==1));
#ifdef TEST_BURST
    const bool serial=fast && !worker && unit==1;
    assert((burst_cycles!=0)==serial && (burst_fences!=0)==serial);
    assert((burst_starts!=0)==(serial && defer_enabled()));
#endif
    return trace;
}
static void compare(const std::vector<U>& tape,int unit){
    for(size_t split=1;split<tape.size();++split){
        auto reference=drive(tape,split,unit,false);
        assert(drive(tape,split,unit,true)==reference);
    }
}
}
}
int main(){
    using namespace ps2;
    std::vector<U> tape={
        0x01000103,0x03000008,0x02000040,0x04000002,0x20000000,0xffffff50,
        0x30000000,1,2,3,4,0x14000003,0x00001000,0x6c018001,5,6,7,8,
        0x68028002,5,6,7,8,9,10,0x6e02c003,0x80ff7f01,0x1234,0x74028004,9,8,7,6,
        0x17000000,0x6c010009,9,10,11,12,0x17000000,0x01000101,0x6c0203ff,1,2,3,4,5,6,7,8,
        0x05000002,0x68010001,4,5,6,0x05000000,0x01000500,0x6c030010,0x01000103,
        0x6e020004,0x807f00ff,0xfffffefe,0x20000000,0xffffffff,0x74010003,3,4,
        0x64010005,0x11,0x22,0x10000000};
#ifdef TEST_BURST
    // Compare the length decoder for all opcodes (including IRQ), fill,
    // skip, and zero-as-256 fields. The stock decoder remains the oracle.
    for(U cycle:{0u,0x101u,0x103u,0x305u,0x501u,0x100u,0x1u,0xFFFFu}){
        vif::Unit u;
        u.cycle=cycle;
        for(U header=0;header<65536;++header){
            const U cmd=(header<<16)|0x8fffu;
            assert(vif::burst_words(cmd,u)==vif::data_words(cmd,u));
        }
    }
    tape.insert(tape.end(),{0x01000103,0x15000007,0x17000000,0x17000000,0x11000000,
        0x14000009,0x01000000,0x17000000,0x13000000,0x02000000,0x17000000,0x81000103,
        0x02000020,0x97000000,0x90000000,0x14000008,0x6C018001,1,2,3,4,0x01000101});
#endif
    vif::compare(tape,1);
    vif::compare(tape,0);
    worker=true;
    vif::compare(tape,1); // EE shadow
    gs::queue::role()=gs::queue::Role::Vu;
    vif::compare(tape,1); // actual vector worker
    gs::queue::role()=gs::queue::Role::Emulation;
    worker=false;
    tape.insert(tape.end(),{0xec010009,8,7,6,5,0x00000000,0x80000000,0x8700feed,0x01000101,0x6c000300});
    for(U i=0;i<1024;++i) tape.push_back(i);
    vif::compare(tape,1);
}
