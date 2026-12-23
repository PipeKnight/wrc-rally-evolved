// Compare the real mobile archive, traced code and run_fast on the same inputs.
// Each run owns fresh VU state; no GIF, VIF, disc, or per-game I/O is executed.
#include "ps2/vu_ops.hpp"
#include <map>
#include <cstdio>
#include <cstdlib>
using U=std::uint64_t;
using I=std::uint32_t;
using Memory=std::array<std::uint8_t,16384>;
struct Case {
    U key;
    I field,entry,top,itop,efu,reg_size;
    ps2::Vu0Regs regs;
    Memory mem;
};
static_assert(sizeof(Case)==17024);
using Event=std::array<I,3>;
struct Output {
    ps2::Vu0Regs regs;
    Memory mem;
    std::vector<std::pair<I,Memory>> kicks;
    std::vector<Event> events;
    bool same(const Output& o) const {
        return mem==o.mem && kicks==o.kicks && !std::memcmp(&regs,&o.regs,sizeof regs);
    }
};
static Output* current;
static bool enable_p;
static void check(bool valid,const char* why){
    if(!valid){std::fprintf(stderr,"EFU: %s\n",why);std::exit(2);}
}
void observe_p(I pc,I cycle,I value){ current->events.push_back({pc,cycle,value}); }
static void observe_kick(I addr,const std::uint8_t* mem){
    check(current->kicks.size()<1024,"too many kicks");
    auto& p=current->kicks.emplace_back();
    p.first=addr;
    std::memcpy(p.second.data(),mem,16384);
}
#include "efu_runtime.inc"
namespace ps2 {
Cpu g_cpu;
std::uint8_t g_vu0_code[4096],g_vu0_mem[4096],g_vu1_code[16384],g_vu1_mem[16384];
bool halted(){ return false; }
namespace vif { I itop(int){ std::abort(); } }
}
void register_mobile_vu();
void register_traced_vu();
void register_joint_vu();
#ifdef CHECK_JOINT_ARCHIVE
void register_fixed_vu();
#endif
using namespace ps2;
using namespace ps2::vu;
static Output execute(const Case& c,ProgramFn fn){
    Output result{};
    current=&result;
    std::memcpy(&g_vu1,&c.regs,sizeof c.regs);
    std::memcpy(g_vu1_mem,c.mem.data(),16384);
    set_tops(c.top,c.itop);
    g_vu1_entry=c.entry;
    if(fn) fn(g_vu1,g_vu1_mem);
    else run_fast(1,c.entry);
    std::memcpy(&result.regs,&g_vu1,sizeof g_vu1);
    std::memcpy(result.mem.data(),g_vu1_mem,16384);
    current=nullptr;
    return result;
}
struct Counts {
    I cases=0,kicks=0,events=0,changed=0,stock_diff=0,joint_diff=0,stock_trace=0,joint_trace=0;
    I regs=0,mem=0,at_kick=0;
};
int main(){
    register_mobile_vu();
    const auto archive=g_programs;
    check(archive.size()==65,"unexpected VU1 table");
#ifdef CHECK_JOINT_ARCHIVE
    g_programs.clear();
    register_fixed_vu();
    const auto fixed=g_programs;
    check(fixed.size()==archive.size(),"fixed registration count");
    for(auto [key,fn]:archive) check(fixed.count(key) && fixed.at(key)!=fn,"fixed registration");
#endif
    g_programs.clear();
    register_traced_vu();
    const auto traced=g_programs;
    g_programs.clear();
    register_joint_vu();
    const auto joint=g_programs;
    check(traced.size()==4 && joint.size()==4,"instrumented tables");
    std::map<I,Memory> code;
    std::map<I,Counts> sums;
    for(I pc:{0x2888,0x1D10,0x2410,0x2428,0x2A90}){
        auto& m=code[pc];
        check(std::fread(m.data(),m.size(),1,stdin)==1,"image");
        U key=program_key_moved(m.data(),reachable(m.data(),16383,pc),pc,16383);
        if(pc==0x2888){
            check(key==0x3AEB87CCF81C9054ull && branch_in_delay_slot(m.data(),16383,pc) &&
                  !archive.count(key) && !toca_efu_program(m.data(),pc),"wrong interpreter fallback");
            std::puts("fallback=2888 nested_branch=1 registered=0 efu=0");
        }else check(toca_efu_program(m.data(),pc) && archive.count(key) && traced.count(key) &&
                    joint.count(key),"unregistered lighting entry");
    }
    I h[8];
    check(std::fread(h,sizeof h,1,stdin)==1 && h[0]==0x31435556 && h[1]==sizeof(Case) &&
          h[2]==2048 && h[3]>0 && h[3]<=256 && h[4]==5500 && h[5]==6200 && !h[7],"VUC1");
    for(I i=0;i<h[2]+h[3];++i){
        Case c;
        check(std::fread(&c,sizeof c,1,stdin)==1,"case");
        if(!c.efu) continue;
        check(code.count(c.entry) && c.reg_size==sizeof c.regs,"entry");
        std::memcpy(g_vu1_code,code.at(c.entry).data(),16384);
        code_changed(1);
        check(c.key==program_key_moved(g_vu1_code,reachable(g_vu1_code,16383,c.entry),c.entry,16383),"key");
        enable_p=true;
        auto ref=execute(c,nullptr);
        auto stock=execute(c,archive.at(c.key));
        auto a=execute(c,traced.at(c.key));
        auto b=execute(c,joint.at(c.key));
        check(a.same(stock),"adding trace changed archive output");
#ifdef CHECK_JOINT_ARCHIVE
        auto candidate=execute(c,fixed.at(c.key));
        check(b.same(candidate) && ref.same(candidate),"fixed archive differs from traced code or interpreter");
#endif
        enable_p=false;
        auto immediate=execute(c,archive.at(c.key));
        auto& s=sums[c.entry];
        ++s.cases;
        s.events+=ref.events.size();
        s.kicks+=ref.kicks.size();
        s.changed+=!stock.same(immediate);
        s.stock_diff+=!ref.same(a);
        s.regs+=std::memcmp(&ref.regs,&a.regs,sizeof ref.regs)!=0;
        s.mem+=ref.mem!=a.mem;
        s.at_kick+=ref.kicks!=a.kicks;
        s.joint_diff+=!ref.same(b);
        if(ref.events!=a.events && !s.stock_trace++){
            for(size_t j=0;j<std::min(a.events.size(),ref.events.size());++j){
                if(a.events[j]==ref.events[j]) continue;
                auto [pc,t,p]=ref.events[j];
                std::printf("first=%04X field=%u pc=%04X cycle=%u/%u p=%08X/%08X\n",
                            c.entry,c.field,pc,t,a.events[j][1],p,a.events[j][2]);
                break;
            }
        }
        s.joint_trace+=ref.events!=b.events;
    }
    check(std::getc(stdin)==EOF && sums.size()==4,"incomplete corpus");
    bool ok=true;
    for(const auto& [pc,s]:sums){
        std::printf("entry=%04X cases=%u events=%u kicks=%u immediate_change=%u stock_diff=%u joint_diff=%u stock_trace=%u joint_trace=%u stock_regs=%u stock_mem=%u stock_kick=%u\n",
            pc,s.cases,s.events,s.kicks,s.changed,s.stock_diff,s.joint_diff,s.stock_trace,s.joint_trace,s.regs,s.mem,s.at_kick);
        ok&=!s.joint_diff && !s.joint_trace;
    }
#ifdef CHECK_JOINT_ARCHIVE
    if(ok) std::puts("fixed_archive=exact");
#endif
    return ok?0:1;
}
