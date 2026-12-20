#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
// Private probe only. Deliberately invalid rendering after 14249.
// Single VU producer, no save, no player mode. Never use as a game setting.
namespace mobile_probe {
inline unsigned pc=0,mode=0;
inline bool collect=false;
struct Record { uint64_t regs; unsigned entry,leaf,layout,n,qwc; };
inline Record report[512]{};
inline unsigned used=0, overflow=0;
inline void begin(unsigned field, unsigned entry) {
    pc=entry;
    if (collect && field>=14240) {
        for (unsigned i=0;i<used;i++){
            const auto &r=report[i];
            std::fprintf(stderr,"[mesh] pc=%x emit=%x fmt=%x regs=%llx n=%u qwc=%u\n",r.entry,r.leaf,r.layout,(unsigned long long)r.regs,r.n,r.qwc);
        }
        std::fprintf(stderr,"[mesh-end] records=%u overflow=%u\n",used,overflow);
    }
    collect=field>=14220 && field<14240;
    const unsigned next=field<14250?0:field<14300?1:field<14400?2:3;
    if (next!=mode) std::fprintf(stderr,"[exclusion] diagnostic only field=%u mode=%u\n",field,next);
    mode=next;
}
inline void packet(uint64_t tag,const void* bytes,unsigned body,unsigned leaf) {
    uint64_t regs; std::memcpy(&regs,static_cast<const unsigned char*>(bytes)+8,8);
    unsigned layout=unsigned(tag>>46);
    unsigned nr=unsigned(tag>>60);
    if(nr)regs&=(1ull<<(4*nr))-1;
    unsigned i=0;
    for (;i<used;i++) {
        const auto &r=report[i];
        if (r.entry==pc && r.leaf==leaf && r.layout==layout && r.regs==regs) break;
    }
    if (i==used) {
        if (used==512) {++overflow; return;}
        report[used++]={regs,pc,leaf,layout,0,0};
    }
    ++report[i].n;report[i].qwc+=body+1;
}
}
