// Standalone VUC1 differential. Never submit packets, even on a mismatch.
#include "toca_leaf.hpp"
#include <array>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <vector>

using U=std::uint32_t;
using Key=std::uint64_t;
using Fn=ps2::vu::ProgramFn;
struct Case {
    Key key;
    U field,entry,top,itop,efu,size;
    ps2::Vu0Regs r;
    std::array<std::uint8_t,16384> mem;
};
static_assert(sizeof(Case)==17024);
static std::map<Key,Fn> table[2];
static int arm;
static Case *current;
static Case packet;
static U address,kicks;
static void check(bool valid,const char* why){
    if(!valid){std::fprintf(stderr,"leaf: %s\n",why);std::exit(2);}
}
void register_mobile_vu();
void register_leaf_vu();
void toca_leaf_report(bool);
namespace ps2::vu {
void register_programs(const Program *p,U n){
    for(U i=0;i<n;++i) check(p[i].function && table[arm].emplace(p[i].key,p[i].function).second,"registration");
}
void kick(int unit,U dest){
    check(unit==1 && kicks<2,"unexpected kick");
    if(!kicks){
        address=dest;
        std::memcpy(&packet,current,sizeof packet);
    }else check(address==dest && !std::memcmp(&packet,current,sizeof packet),"state at kick");
    ++kicks;
}
U entry(){return current->entry;}
U top(){return current->top;}
U itop(){return current->itop;}
U itop(int unit){check(unit==1,"unexpected unit");return itop();}
bool stopped(){return false;}
bool toca_efu_enabled(){return LEAF_PC==0x3048;}
void interpret(int,U){check(false,"unexpected escape");}
}

static void compare(const Case& input){
    Case a,b;
    std::memcpy(&a,&input,sizeof a);
    std::memcpy(&b,&input,sizeof b);
    kicks=0;
    current=&a;
    table[0].at(a.key)(a.r,a.mem.data());
    check(kicks==1,"missing reference kick");
    current=&b;
    table[1].at(b.key)(b.r,b.mem.data());
    check(kicks==2 && !std::memcmp(&a,&b,sizeof a),"final state");
}

static void division(U x){
    ps2::Vu0Regs a{},b{};
    a.status=b.status=0xffffu;
    ps2::vu::div(a,ps2::fp::kOne,x);
    toca_leaf::divide(b,x);
    check(a.q==b.q && a.status==b.status,"reciprocal");
}

int main(){
    register_mobile_vu();
    arm=1;
    register_leaf_vu();
    check(table[0].size()==table[1].size() && table[0].count(LEAF_KEY),"missing control");
    for(auto [k,f]:table[0]) check((f!=table[1].at(k))==(k==LEAF_KEY),"unrelated function changed");
    for(U e=0;e<256;++e) for(U sign:{0u,0x80000000u})
        for(U m:{0u,1u,2u,0x100u,0x3fffffu,0x400000u,0x7ffffeu,0x7fffffu})
            division(sign|(e<<23)|m);
#ifdef LEAF_SWEEP
    for(U m=0;m<0x800000;++m) for(U e:{0u,1u,127u,252u,253u,254u,255u})
        division((e<<23)|m|((m&1)<<31));
#endif
    U h[8];
    check(std::fread(h,sizeof h,1,stdin)==1 && h[0]==0x31435556 && h[1]==sizeof(Case) &&
          h[2]==2048 && h[3]==(LEAF_PC==24?30:46) && !h[7],"header");
    U count=0,variants=0;
    for(U i=0;i<h[2]+h[3];++i){
        Case c;
        check(std::fread(&c,sizeof c,1,stdin)==1,"truncated case");
        if(c.key!=LEAF_KEY) continue;
        check(c.entry==LEAF_PC && c.top<1024 && c.size==sizeof c.r && c.r.vf[0].w[3]==ps2::fp::kOne &&
              c.field>=h[4] && c.field<h[5] && !c.efu,"case header");
        compare(c);
        ++count;
        for(U n:{0u,1u,2u,3u,4u,5u,17u,127u}){
            Case v;
            std::memcpy(&v,&c,sizeof c);
            v.r.status=(n&1)?0u:0xfffu;
            v.r.clip=0x5a5a5au;
            // Exercise the no-loop exit and the back edge across the end of VU memory.
            U args[]={1022u,n,1021u,1023u};
            std::memcpy(v.mem.data()+16*v.top,args,sizeof args);
            compare(v);
            ++variants;
        }
        c.r.vf[0].w[3]=0x40000000u;
        compare(c);
        c.r.vf[0].w[3]=ps2::fp::kOne;
        c.entry=(c.entry+8)&16383;
        compare(c);
    }
    check(count==(LEAF_PC==24?640:712) && std::getc(stdin)==EOF,"coverage");
    std::printf("leaf cases=%u variants=%u fallback=%u\n",count,variants,2*count);
    toca_leaf_report(true);
}
