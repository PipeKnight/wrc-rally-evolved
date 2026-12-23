// Private TOCA trial: join complete, adjacent square upload commands.
// The original image, cache and batch hazard checks run before this point.
#pragma once
#include <cstdint>

namespace ordered_strip {
struct UploadStats {
    std::uint64_t commands=0,records=0,pixels=0,squares=0,linear=0,joined=0,wraps=0;
};
inline UploadStats uploads;

struct UploadRun {
    using U=std::uint32_t;
    static constexpr U limit=16;
    struct Span { U lo,hi; }; // Half-open 256-byte block indices.
    Span spans[limit];
    U used=0;

    // At 1x CT32 interleaves block X,Y bits; CT16 interleaves Y,X.
    // Both are monotone in each block coordinate, even when the last
    // block is only partly written. Reject page/coordinate alias and wrap.
    static Span span(const U* r){
        const U bp=r[0],bw=r[1],psm=r[2],w=r[5],n=r[7];
        if((psm!=0 && psm!=2) || r[3] || r[4] || r[6] || r[9] ||
           !bw || bw>63 || bp>=16384 || !w || w>2048 || w>bw*64 ||
           !n || n>w*2048 || n%w || (r[10]&0x7fffffffu)!=(psm?16u:32u)) return {};
        const U x=w-1,y=n/w-1;
        const U page=x/64+(y/(psm?64:32))*bw;
        const U a=psm ? (y/8)&7 : (x/8)&7;
        const U b=psm ? (x/16)&3 : (y/8)&3;
        const U block=(a&1)|((b&1)<<1)|((a&2)<<1)|((b&2)<<2)|((a&4)<<2);
        const U end=bp+page*32+block+1;
        return end<=16384 ? Span{bp,end} : Span{};
    }

    // Treat an original command as indivisible. A failed proof starts
    // a new run; it can never license a merge across the failed command.
    bool append(const U* r,U count,bool adjacent){
        if(!adjacent) used=0;
        if(!count || count>limit){ used=0; return false; }
        if(used+count>limit) used=0;
        U prior=used;
        for(U i=0;i<count;++i){
            const auto v=span(r+i*16);
            if(!v.hi){ used=0; return false; }
            for(U j=0;j<prior;++j){
                if(v.lo<spans[j].hi && spans[j].lo<v.hi){ prior=0; break; }
            }
            spans[used+i]=v;
        }
        if(!prior && used)
            for(U i=0;i<count;++i) spans[i]=spans[used+i];
        used=prior+count;
        return prior!=0;
    }
};
}
