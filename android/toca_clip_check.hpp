// Differential only. Keep the full sequence: clipping can emit more
// than one packet, with different register and memory images.
#pragma once
#include <cstdlib>
#include <cstring>
#include <vector>
#include "ps2/vu_ops.hpp"

namespace toca_clip {
struct Trace {
    struct Image {
        std::uint32_t address;
        ps2::Vu0Regs r;
        std::uint8_t mem[16384];
    };
    std::vector<Image> history;
    unsigned recorded=0,seen=0;
    unsigned long long kicks=0,multiple=0;
    void kick(bool dry,std::uint32_t address,const ps2::Vu0Regs& r,const std::uint8_t* mem){
        if(dry){
            if(recorded==history.size()) history.emplace_back();
            auto& x=history[recorded++];
            x.address=address;
            std::memcpy(&x.r,&r,sizeof r);
            std::memcpy(x.mem,mem,sizeof x.mem);
        }else{
            if(seen>=recorded) std::abort();
            const auto& x=history[seen++];
            if(address!=x.address || std::memcmp(&x.r,&r,sizeof r) || std::memcmp(x.mem,mem,sizeof x.mem))
                std::abort();
        }
    }
    void finish(){
        if(seen!=recorded) std::abort();
        kicks+=seen;
        multiple+=seen>1;
        seen=recorded=0;
    }
};
}
