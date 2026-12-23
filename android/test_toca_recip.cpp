// Compare the actual VU1 dispatch objects at each kick, then at return.
// The corpus and the program list are private build inputs.
#include "toca_clip_check.hpp"
#include "toca_recip.hpp"
#include <array>
#include <cstdio>
#include <map>

using Key=std::uint64_t;
using U=std::uint32_t;
struct Case {
    Key key;
    U field,entry,top,itop,efu,size;
    ps2::Vu0Regs r;
    std::array<std::uint8_t,16384> mem;
};
static_assert(sizeof(Case)==17024);
struct Target { Key key; U pc,count,efu; };
#include "targets.hpp"
static std::map<Key,ps2::vu::Program> tables[2];
static unsigned arm;
static Case *current;
static toca_clip::Trace trace;
static void check(bool valid,const char* why){
    if(!valid){ std::fprintf(stderr,"recip: %s\n",why); std::exit(2); }
}
void register_mobile_vu();
void register_leaf_vu();
void toca_leaf_report(bool);
namespace ps2::vu {
void register_programs(const Program *p,U n){
    check(n==PROGRAM_COUNT && tables[arm].empty(),"table size");
    for(U i=0;i<n;++i)
        check(p[i].function && tables[arm].emplace(p[i].key,p[i]).second,"registration");
}
void kick(int unit,U dest){
    check(unit==1 && trace.recorded<1024,"unit or kick bound");
    trace.kick(!arm,dest,current->r,current->mem.data());
}
U entry(){return current->entry;}
U top(){return current->top;}
U itop(){return current->itop;}
U itop(int unit){check(unit==1,"unit");return itop();}
bool stopped(){return false;}
bool toca_efu_enabled(){return current->efu==1;}
void interpret(int,U){check(false,"unexpected escape");}
}

static void compare(const Case& input){
    Case result[2];
    for(arm=0;arm<2;++arm){
        current=&result[arm];
        std::memcpy(current,&input,sizeof input);
        tables[arm].at(input.key).function(current->r,current->mem.data());
    }
    trace.finish();
    check(!std::memcmp(result,result+1,sizeof input),"exit registers or memory");
}

static void division(U s,U t){
    ps2::Vu0Regs a{},b{};
    a.q=b.q=~t;
    a.status=b.status=s^t;
    const auto old=toca_recip::fallback;
    ps2::vu::div(a,s,t);
    toca_recip::quotient(b,s,t);
    check(a.q==b.q && a.status==b.status && toca_recip::fallback==old+(s!=ps2::fp::kOne),
          "quotient, flags or fallback");
}

int main(){
    register_mobile_vu();
    arm=1;
    register_leaf_vu();
    std::map<Key,Target> selected;
    for(auto t:targets)
        check(selected.emplace(t.key,t).second && tables[0].at(t.key).unit==1,"selected key");
    for(auto [k,p]:tables[0]){
        auto q=tables[1].at(k);
        check(p.unit==q.unit && (p.function!=q.function)==selected.contains(k),"wrong dispatch");
    }
    for(U e=0;e<256;++e) for(U sign:{0u,0x80000000u})
        for(U m:{0u,1u,2u,0x100u,0x3fffffu,0x400000u,0x7ffffeu,0x7fffffu})
            for(U s:{ps2::fp::kOne,0u,0x00000001u,0x80000000u,0xbf800000u,0x40000000u,0xffffffffu})
                division(s,sign|(e<<23)|m);
    check(toca_recip::fallback==24576,"direct fallback total");
    toca_recip::fallback=0;
    U h[8];
    check(std::fread(h,sizeof h,1,stdin)==1 && h[0]==0x31435556 && h[1]==sizeof(Case) &&
          h[2]==2048 && h[3]==(dtm?30:46) && h[4]==(dtm?8700:5500) &&
          h[5]==(dtm?9700:6200) && h[6]==(dtm?4716088:3754796) && !h[7],"header");
    U count=0;
    std::map<Key,U> seen;
    for(U i=0;i<h[2]+h[3];++i){
        Case c;
        check(std::fread(&c,sizeof c,1,stdin)==1,"truncated case");
        if(!selected.contains(c.key)) continue;
        const auto t=selected.at(c.key);
        check(c.entry==t.pc && c.top<1024 && c.size==sizeof c.r && c.r.vf[0].w[3]==ps2::fp::kOne &&
              c.field>=h[4] && c.field<h[5] && c.efu==t.efu,"case header");
        ++count;
        ++seen[c.key];
        const auto before=toca_recip::fallback;
        compare(c);
        for(U status:{0u,0x30u,0xc0u,0xfffu}){
            Case v=c;
            v.r.status=status;
            v.r.clip=0x5a5a5au;
            v.r.q=(status&0xc0u)?0x80000000u:0xffffffffu;
            compare(v);
        }
        check(before==toca_recip::fallback,"unexpected fallback");
        c.r.vf[0].w[3]=0x40000000u;
        compare(c);
    }
    for(auto t:targets) check(seen[t.key]==t.count,"missing program cases");
    check(std::getc(stdin)==EOF && trace.multiple && toca_recip::fallback,"incomplete corpus");
    std::printf("recip pairs=28672 cases=%u variants=%u kicks=%llu multiple=%llu\n",
                count,5*count,trace.kicks,trace.multiple);
    toca_leaf_report(true);
}
