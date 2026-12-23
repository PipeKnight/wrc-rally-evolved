// Linux serial census only. Count work between actual producer boundaries.
// The consumer hashes the unmodified packets independently on its own thread.
#pragma once
#include <array>
#include <cstdint>
#include <fstream>
#include <map>
#include <tuple>

namespace toca_frontend {
using U=std::uint32_t;
using Counts=std::array<std::uint64_t,3>;
inline std::map<std::array<U,7>,Counts> unpack;
inline std::map<std::tuple<std::uint64_t,U,bool,bool>,Counts> programs;
inline U kicks=0,words=0,field_kicks=0,field_starts=0;
inline std::ofstream output("frontend.txt");

inline void input(U cmd,U mode,U mask,U wl,U cl,U addr,U num,U source){
    const U op=(cmd>>24)&127;
    const U tail=addr+num-1+(cl>wl?(num-1)/wl*(cl-wl):0);
    auto& r=unpack[{op,mode,op&16?mask:0,wl,cl,num,(cmd>>14)&1}];
    ++r[0];
    r[1]+=source;
    r[2]+=tail>=1024;
}

inline void dispatch(std::uint64_t key,U pc,bool chain,bool fallback){
    auto& r=programs[{key,pc,chain,fallback}];
    ++r[0];
    r[1]+=kicks;
    r[2]+=words;
    field_kicks+=kicks;
    field_starts+=!chain;
    kicks=words=0;
}

inline void boundary(U field){
    output<<"F "<<field<<' '<<field_starts<<' '<<field_kicks<<'\n';
    field_starts=field_kicks=0;
    if(field%100) return;
    for(auto& [key,counts]:unpack){
        output<<"U";
        for(auto n:key) output<<' '<<n;
        for(auto n:counts) output<<' '<<n;
        output<<'\n';
    }
    for(auto& [id,counts]:programs){
        const auto [key,pc,chain,fallback]=id;
        output<<"V "<<key<<' '<<pc<<' '<<chain<<' '<<fallback;
        for(auto n:counts) output<<' '<<n;
        output<<'\n';
    }
    unpack.clear();
    programs.clear();
}
}
