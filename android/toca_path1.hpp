// Producer only. Never skip the GS consumer, the transfer itself or queue work.
#pragma once
#include <cstdint>
#include <cstring>

namespace toca_path1 {
inline bool enabled=false;
inline std::uint64_t accepted=0;

// Commit only after the entire message is known to have no scanner callbacks.
// In particular, an A+D address in a later tag can invalidate the whole attempt.
template<class Path>
inline bool silent(Path& p,const std::uint8_t* data,std::uint32_t count){
    if(p.active || !count) return false;
    std::uint32_t loops;
    std::uint64_t regs;
    do {
        std::uint64_t tag;
        std::memcpy(&tag,data,8);
        std::memcpy(&regs,data+8,8);
        data+=16;
        --count;
        loops=std::uint32_t(tag)&32767u;
        // Check FLG and NREG together. Match the entire descriptor word.
        if((tag>>58)==12 && regs==0x512){
            const auto payload=loops*3;
            if(payload>count) return false;
            count-=payload;
            data+=payload*16;
        }else if((tag>>58)==4 && regs==0xe){
            if(loops>count) return false;
            count-=loops;
            for(unsigned i=0;i<loops;++i,data+=16)
                if(data[8]>=0x4c) return false; // FRAME, transfer, SIGNAL, FINISH, LABEL or unknown
        }else return false;
    } while(count);
    // scan() leaves eop alone; it belongs to walk(), not the producer cursor.
    p.nloop=p.loop=loops;
    p.reg=p.flg=0;
    p.regs=regs;
    p.address_data=regs==0xe;
    p.nreg=p.address_data?1:3;
    return true;
}
}
