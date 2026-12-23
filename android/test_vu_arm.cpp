// Standalone Android comparison, using the original scalar and vector
// references in the pinned header, without a guest or a graphics driver.
#include "ps2/vu_ops.hpp"
#include <cstdio>
#include <random>
using namespace ps2;
using namespace ps2::vuops;
using U=std::uint32_t;

int main(){
    constexpr U special[]={0,1,0x7fffff,0x800000,0x800001,0x3f800000,
        0x4effffff,0x4f000000,0x4f000001,0x7f7fffff,0x7f800000,0x7f800001,
        0x7fc00000,0x7fffffff};
    std::mt19937 rand(0x10122026);
    Vu0Regs r{};
    for(unsigned n=0;n<1048576;++n){
        v4u v;
        for(int i=0;i<4;++i){
            v[i]=rand();
            if(n<4096 || (rand()&7)==0)
                v[i]=special[rand()%std::size(special)]|(rand()&0x80000000u);
        }
        const auto ref=vfix_generic(v);
        const auto got=vfix(v);
        if(std::memcmp(&ref,&got,16)) return 1;
        for(unsigned f:{0u,4u,12u,15u}){
            const auto a=vftoi_generic(v,f);
            const auto b=vftoi(v,f);
            if(std::memcmp(&a,&b,16)) return 2;
        }
        r.clip=rand();
        Reg128 reg;
        vstore(reg,v);
        const U w=(n&1)?v[3]:rand();
        if(clip_value(r,reg,w)!=vclip_value(r,reg,w)) return 3;
        flags(r,reg,15);
        if(r.mac!=FlagPipeV::mac_of(v)) return 4;
    }
    std::puts("VU ARM64: 4194304 lanes, 4 FTOI scales, 1048576 MAC and CLIP values, exact");
}
