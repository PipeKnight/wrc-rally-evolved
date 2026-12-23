// Fault injection through the same differential used by check-leaf.
#include <csignal>
#define CLIP_PC 0x238
#include "comparison.hpp"

static int fault;
static void emit(ps2::Vu0Regs& r,std::uint8_t* mem){
    int mode=arm?fault:0;
    for(unsigned i=0;i<2;++i){
        if(mode==1 && i==1) continue;
        if(mode==5 && i==0) r.vf[31].w[3]^=1;
        if(mode==6 && i==0) mem[16383]^=1;
        ps2::vu::kick(1,mode==3?1-i:mode==4?i+1:i);
        if(mode==5 && i==0) r.vf[31].w[3]^=1;
        if(mode==6 && i==0) mem[16383]^=1;
    }
    if(mode==2) ps2::vu::kick(1,2);
    if(mode==7) ++r.tpc;
    if(mode==8) ++mem[0];
}

int main(int,char** argv){
    std::signal(SIGABRT,[](int){std::_Exit(3);});
    fault=std::atoi(argv[1]);
    programs[0][1]=programs[1][1]=emit;
    Case sample{};
    sample.key=1;
    compare(sample);
    compare(sample);
    return trace.kicks!=4 || trace.multiple!=2;
}
