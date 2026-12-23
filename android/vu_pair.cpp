// Offline CPU replay. Read VUC1 on stdin, never load or submit a GIF packet.
// Both mobile archives are linked here; only external symbol names differ.
#include "ps2/vu_ops.hpp"
#include <cstdio>
#include <cstdlib>
#include <map>
#include <sched.h>
#include <set>
#include <time.h>

using U=std::uint64_t;
using I=std::uint32_t;
using Fn=ps2::vu::ProgramFn;
using Memory=std::array<std::uint8_t,16384>;
struct Case {
    U key;
    I field,entry,top,itop,efu,reg_size;
    ps2::Vu0Regs regs;
    Memory mem;
};
static_assert(sizeof(Case)==17024);
static std::map<U,Fn> programs[2];
static int arm;
static Case* active;
static bool checking=true,timing_p;
static std::int64_t hop;
static std::vector<std::pair<I,Memory>> *kicks;
static void check(bool valid,const char* why){
    if(!valid){std::fprintf(stderr,"VU replay: %s\n",why);std::exit(2);}
}
void register_mobile_vu();
void register_neon_vu();
namespace ps2::vu {
void register_programs(const Program *p,I count){
    for(I i=0;i<count;++i) if(p[i].unit==1)
        check(p[i].function && programs[arm].emplace(p[i].key,p[i].function).second,"registration");
}
void kick(int unit,I addr){
    if(checking){
        check(unit==1 && kicks->size()<1024,"unexpected kick");
        kicks->emplace_back(addr,active->mem);
    }
}
I entry(){ return active->entry; }
I top(){ return active->top; }
I itop(){ return active->itop; }
I itop(int unit){ check(unit==1,"unexpected VU0");return itop(); }
bool toca_efu_enabled(){ return timing_p; }
bool stopped(){ return false; }
void interpret(int unit,I pc){ check(unit==1 && hop<0,"multiple escapes");hop=pc; }
}
static U ns(clockid_t which){
    timespec t{};
    check(!clock_gettime(which,&t),"clock");
    return U(t.tv_sec)*1000000000+t.tv_nsec;
}
static void run(Case& c,Fn fn){
    active=&c;
    hop=-1;
    fn(c.regs,c.mem.data());
}
int main(int argc,char** argv){
    check(argc==2,"select timing policy");
    timing_p=std::string(argv[1])=="toca3";
    check(timing_p || std::string(argv[1])=="toca2","game");
    register_mobile_vu();
    arm=1;
    register_neon_vu();
    check(programs[0].size()==programs[1].size(),"different tables");
    for(const auto& [key,fn]:programs[0]) check(programs[1].count(key) && programs[1].at(key)!=fn,"different programs");
    I h[8];
    check(std::fread(h,sizeof h,1,stdin)==1 && h[0]==0x31435556 && h[1]==sizeof(Case) &&
          h[2]==2048 && h[3]>0 && h[3]<=256 && h[4]==(timing_p?5500:8700) &&
          h[5]==(timing_p?6200:9700) && h[6]>=h[2] && !h[7],"invalid corpus");
    std::vector<Case> data(h[2]+h[3]);
    check(std::fread(data.data(),sizeof(Case),data.size(),stdin)==data.size() && std::getc(stdin)==EOF,"length");
    std::vector<Fn> funcs[2];
    std::set<std::pair<U,I>> seen;
    U sends=0,escapes=0,efu=0;
    for(const auto& c:data){
        check(c.field>=h[4] && c.field<h[5] && !(c.entry&7u) && c.entry<16384 &&
              c.reg_size==sizeof(c.regs) && c.efu<=unsigned(timing_p) && programs[0].count(c.key),"case");
        seen.emplace(c.key,c.entry);
        Case a,b;
        std::memcpy(&a,&c,sizeof c);
        std::memcpy(&b,&c,sizeof c);
        std::vector<std::pair<I,Memory>> ref,got;
        kicks=&ref;
        run(a,programs[0].at(c.key));
        auto target=hop;
        kicks=&got;
        run(b,programs[1].at(c.key));
        check(target==hop && ref==got && !std::memcmp(&a,&b,sizeof a),"register, memory, kick or exit mismatch");
        sends+=ref.size();
        escapes+=target>=0;
        efu+=c.efu;
        for(int i:{0,1}) funcs[i].push_back(programs[i].at(c.key));
    }
    check(seen.size()==h[3] && sends,"incomplete cases");
    std::printf("exact=%zu unique=%zu kicks=%llu escapes=%llu efu=%llu compiled=%u\n",data.size(),seen.size(),
                (unsigned long long)sends,(unsigned long long)escapes,(unsigned long long)efu,h[6]);
    checking=false;
    cpu_set_t mask;
    CPU_ZERO(&mask);
    CPU_SET(4,&mask);
    check(!sched_setaffinity(0,sizeof mask,&mask),"core 4 unavailable");
    std::vector<Case> work(h[2]);
    for(int trial=-2;trial<12;++trial){
        const int id=trial==-1 || trial==7 || trial==8 || trial==11;
        U wall=0,cpu=0;
        // Restore before the clock. Time lookup-free dispatches with cold
        // case data and empty kick callbacks, not game or renderer throughput.
        constexpr int rounds=40;
        for(int pass=0;pass<rounds;++pass){
            std::memcpy(work.data(),data.data(),work.size()*sizeof(Case));
            const auto before=ns(CLOCK_MONOTONIC),start=ns(CLOCK_THREAD_CPUTIME_ID);
            for(I i=0;i<h[2];++i) run(work[i],funcs[id][i]);
            cpu+=ns(CLOCK_THREAD_CPUTIME_ID)-start;
            wall+=ns(CLOCK_MONOTONIC)-before;
            check(sched_getcpu()==4,"placement");
        }
        std::printf("trial=%d arm=%d core=4 calls=%u cpu_ns=%llu wall_ns=%llu\n",trial,id,h[2]*rounds,
                    (unsigned long long)cpu,(unsigned long long)wall);
    }
}
