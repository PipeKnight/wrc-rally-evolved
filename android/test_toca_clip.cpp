// Verify the exact clipping object without submitting GIF data or booting a game.
#include "toca_clip.hpp"
#include "toca_clip_check.hpp"
#include <array>
#include <cstdio>
#include <map>

using U=std::uint32_t;
using Key=std::uint64_t;
struct Case {
    Key key;
    U field,entry,top,itop,efu,size;
    ps2::Vu0Regs r;
    std::array<std::uint8_t,16384> mem;
};
static_assert(sizeof(Case)==17024);
static std::map<Key,ps2::vu::ProgramFn> programs[2];
static unsigned arm;
static Case *current;
static toca_clip::Trace trace;
static void check(bool valid,const char* why){
    if(!valid){ std::fprintf(stderr,"clip: %s\n",why); std::exit(2); }
}
void register_mobile_vu();
void register_leaf_vu();
void toca_leaf_report(bool);
namespace ps2::vu {
void register_programs(const Program *p,U n){
    for(U i=0;i<n;++i)
        check(p[i].function && programs[arm].emplace(p[i].key,p[i].function).second,"registration");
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
bool toca_efu_enabled(){return CLIP_PC==0x2358;}
void interpret(int,U){check(false,"unexpected escape");}
}

static void compare(const Case& input){
    Case result[2];
    for(arm=0;arm<2;++arm){
        current=&result[arm];
        std::memcpy(current,&input,sizeof input);
        programs[arm].at(input.key)(current->r,current->mem.data());
    }
    trace.finish();
    check(!std::memcmp(result,result+1,sizeof input),"final state");
}

static void boundaries(){
    using namespace ps2;
    using namespace ps2::vuops;
    Vu0Regs r{};
    for(U i=0;i<65536;++i){
        U sign_extended=U(std::int32_t(std::int16_t(i)));
        check(toca_clip::weight(i)[3]==vitof(v4u{0,0,0,sign_extended},0)[3],"signed weight");
    }
    // Both signs of each limit, exact ties and adjacent magnitudes across
    // exponent transitions. The fourth lane must not enter the history.
    for(U e=0;e<256;++e) for(U m:{0u,1u,0x3fffffu,0x7ffffeu,0x7fffffu}){
        U x=(e<<23)|m;
        for(U signs=0;signs<16;++signs) for(U shift=0;shift<3;++shift){
            Reg128 v{};
            for(U j=0;j<3;++j) v.w[j]=((x+(j+shift)%3-1)&fp::kAbs)|(((signs>>j)&1)<<31);
            v.w[3]=~x;
            U limit=x|((signs>>3)<<31);
            r.clip=0x5a5a5au^x;
            check(toca_clip::planes(r,v,limit)==clip_value(r,v,limit),"clip planes");
        }
    }
}

int main(){
    register_mobile_vu();
    arm=1;
    register_leaf_vu();
    check(programs[0].size()==programs[1].size() && programs[0].count(CLIP_KEY),"table");
    for(auto [k,f]:programs[0]) check((f!=programs[1].at(k))==(k==CLIP_KEY),"unrelated program");
    boundaries();
    U h[8];
    constexpr bool dtm=CLIP_PC==0x238;
    check(std::fread(h,sizeof h,1,stdin)==1 && h[0]==0x31435556 && h[1]==sizeof(Case) &&
          h[2]==2048 && h[3]==(dtm?30:46) && h[4]==(dtm?8700:5500) && h[5]==(dtm?9700:6200) && !h[7],"header");
    U count=0,variants=0,multiple=0;
    for(U i=0;i<h[2]+h[3];++i){
        Case c;
        check(std::fread(&c,sizeof c,1,stdin)==1,"truncated case");
        if(c.key!=CLIP_KEY) continue;
        check(c.entry==CLIP_PC && c.top<1024 && c.size==sizeof c.r && c.r.vf[0].w[3]==ps2::fp::kOne &&
              c.field>=h[4] && c.field<h[5] && !c.efu,"case header");
        ++count;
        auto prior=trace.multiple;
        compare(c);
        multiple+=trace.multiple!=prior;
        for(U status:{0u,0xfffu}){
            Case v=c;
            v.r.status=status;
            v.r.clip=0x5a5a5au;
            compare(v);
            ++variants;
            // Three vertices, with the first position wrapping from 1022 to zero.
            U args[]={1021,3,1022,1023};
            std::memcpy(v.mem.data()+16*v.top,args,sizeof args);
            compare(v);
            ++variants;
        }
        U slot=0;
        for(U bits:{0u,0x80000000u,1u,0x807fffffu,0x00800000u,0x7f7fffffu,0x7f800000u,0xffffffffu}){
            Case v=c;
            v.r.status=(slot&1)?0u:0xfffu;
            v.r.vf[31-((slot+count)&3)].w[3]=bits;
            compare(v);
            ++slot;
            ++variants;
        }
        c.r.vf[0].w[3]=0x40000000u;
        compare(c);
        c.r.vf[0].w[3]=ps2::fp::kOne;
        c.entry+=8;
        compare(c);
    }
    check(count==(dtm?846:318) && multiple && variants==count*12 && std::getc(stdin)==EOF,"coverage");
    std::printf("clip cases=%u variants=%u fallback=%u multi_cases=%u kicks=%llu multiple=%llu\n",
                count,variants,2*count,multiple,trace.kicks,trace.multiple);
    toca_leaf_report(true);
}
