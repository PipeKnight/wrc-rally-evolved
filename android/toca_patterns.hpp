// Linux census. Record only complete adjacent VIF1 commands within one call
// of run(). No payloads, lookahead, writes or changes to the decoder.
#pragma once
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <map>
#include <utility>

namespace toca_patterns {
using U=std::uint32_t;
using Count=std::uint64_t;
struct Group {
    std::array<U,12> words{};
    U size=0;
    auto operator<=>(const Group&) const = default;
};
inline std::map<Group,Count> groups;
inline Group current;
inline std::array<Count,128> skipped{},payload{};
inline Count calls=0,partial=0,irqs=0;
inline std::ofstream output("patterns.txt");
inline std::map<Count,Count> visits;
inline U commands=0,words=0,unpacks=0,eligible=0,paired=0,paired_v4=0;

inline void flush(){
    if(!current.size) return;
    ++groups[current];
    if(current.size>1){
        paired+=current.size;
        for(U i=0;i<current.size;++i) paired_v4+=(current.words[i]>>24)==0x6C;
    }
    current={};
}

template<class Unit>
void observe(U cmd,U need,const Unit& u,bool tail){
    const U op=cmd>>24;
    ++commands;
    words+=need;
    unpacks+=(op&0x60u)==0x60u;
    const U n=1u+(((cmd>>16)-1u)&255u);
    const U addr=(cmd&1023u)+((cmd&0x8000u)?u.tops:0u);
    const bool unpack=(op==0x6c && n==1) || op==0x68 || op==0x6e ||
                      (op==0x74 && u.mask==0xffffff50u);
    const bool keep=!u.vu_pending || ((cmd&0x8000u) && u.ofst);
    if(!tail && !u.mode && u.cycle==0x103 &&
       (!cmd || (unpack && keep && addr+3*(n-1)<1024))){
        ++eligible;
        current.words[current.size++]=cmd;
        if(current.size==current.words.size()) flush();
    }else{
        flush();
        irqs+=op>>7;
        ++skipped[op&127];
        payload[op&127]+=need;
    }
}

inline void boundary(U field){
    if(current.size) std::abort();
    output<<"F "<<field<<' '<<commands<<' '<<words<<' '<<unpacks<<' '<<eligible<<' '<<paired<<' '<<paired_v4;
    for(auto [key,n]:visits)
        output<<' '<<std::uppercase<<std::hex<<std::setw(16)<<std::setfill('0')<<key<<std::dec<<':'<<n;
    output<<'\n';
    visits.clear();
    commands=words=unpacks=eligible=paired=paired_v4=0;
    if(field%100) return;
    output<<"B "<<field<<' '<<calls<<' '<<partial<<' '<<irqs<<'\n';
    for(unsigned op=0;op<128;++op) if(skipped[op])
        output<<"O "<<std::hex<<std::setw(2)<<op<<std::dec<<' '<<skipped[op]<<' '<<payload[op]<<'\n';
    for(const auto& [g,n]:groups){
        char line[128];
        for(unsigned i=0;i<g.size;++i) std::snprintf(line+9*i,10," %08X",g.words[i]);
        output<<"R "<<n<<line<<'\n';
    }
    calls=partial=irqs=0;
    groups.clear();
    skipped={};
    payload={};
}
}
