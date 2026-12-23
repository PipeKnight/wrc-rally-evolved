// Diagnostic only. One producer, no geometry thread. Keep code images local.
#pragma once
#include <array>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <map>
#include <random>
#include <time.h>
#include <tuple>
#include <vector>

namespace vu_probe {
using U=std::uint64_t;
using I=std::uint32_t;
constexpr I first=VU_FIRST,end=VU_END;
struct Row {
    U calls=0,wall=0,cpu=0;
    bool registered=false,bound=false,efu=false,timed=false;
};
struct Image {
    U key;
    I entry,size;
    std::array<std::uint8_t,16384> bytes;
};
static_assert(sizeof(Image)==16400);
using Key=std::tuple<I,I,U,bool,bool>;
static std::map<Key,Row> rows;
static std::map<U,Image> images;
static U miss_cpu;
static bool invalid=false;
// VUC1: one example for each (program, entry), plus a deterministic
// reservoir over actual compiled dispatches. Only used for CPU microtests.
struct Case {
    U key;
    I field,entry,top,itop,efu,reg_size;
    ps2::Vu0Regs regs;
    std::array<std::uint8_t,16384> mem;
};
static_assert(sizeof(Case)==32+sizeof(ps2::Vu0Regs)+16384);
static std::vector<Case> sample;
static std::map<std::pair<U,I>,Case> unique;
static U observed=0;
static void capture(I field,I pc,I top,I itop,U key,bool efu,const ps2::Vu0Regs& regs,const std::uint8_t* mem){
    static std::mt19937 rng(0x513ae);
    if(!sample.capacity()) sample.reserve(2048);
    const U i=observed<2048?observed:std::uniform_int_distribution<U>(0,observed)(rng);
    ++observed;
    auto save=[&](Case& dest){
        dest.key=key;
        dest.field=field;
        dest.entry=pc;
        dest.top=top;
        dest.itop=itop;
        dest.efu=efu;
        dest.reg_size=sizeof regs;
        std::memcpy(&dest.regs,&regs,sizeof regs);
        std::memcpy(dest.mem.data(),mem,16384);
    };
    if(i<2048){
        if(i==sample.size()) sample.emplace_back();
        save(sample[i]);
    }
    if(!unique.count({key,pc})){
        if(unique.size()>=256){invalid=true;return;}
        save(unique[{key,pc}]);
    }
}
static U clock_ns(clockid_t which){
    timespec t{};
    if(clock_gettime(which,&t)) invalid=true;
    return U(t.tv_sec)*1000000000+t.tv_nsec;
}
static Row& program(I field,I pc,U key,bool missed,bool chained){
    // Per-marker misses, per-block aggregates for compiled programs.
    return rows[{missed?field:field/100*100,pc,key,missed,chained}];
}
static void image(U key,I pc,const std::uint8_t* src){
    if(images.count(key)) return;
    if(images.size()>=256){invalid=true;return;}
    auto& img=images[key];
    img.key=key;
    img.entry=pc;
    img.size=img.bytes.size();
    std::memcpy(img.bytes.data(),src,img.size);
}
bool finish(const char* dir){
    std::ofstream out(std::string(dir)+"/vu-programs.txt");
    std::ofstream code(std::string(dir)+"/vu-missing.bin",std::ios::binary);
    U compiled=0,misses=0;
    for(auto& [key,v]:rows){
        auto [field,pc,id,missed,chained]=key;
        (missed?misses:compiled)+=v.calls;
        out<<field<<' '<<pc<<' '<<id<<' '<<missed<<' '<<chained<<' '<<v.registered
           <<' '<<v.bound<<' '<<v.efu<<' '<<v.timed<<' '<<v.calls<<' '<<v.wall<<' '<<v.cpu<<'\n';
    }
    for(auto& [id,img]:images) code.write(reinterpret_cast<const char*>(&img),sizeof img);
    out.close();
    code.close();
    std::ofstream corpus(std::string(dir)+"/vu-cases.bin",std::ios::binary);
    const I header[]={0x31435556,sizeof(Case),I(sample.size()),I(unique.size()),first,end,I(observed),0};
    corpus.write(reinterpret_cast<const char*>(header),sizeof header);
    corpus.write(reinterpret_cast<const char*>(sample.data()),sample.size()*sizeof(Case));
    for(auto& [key,v]:unique) corpus.write(reinterpret_cast<const char*>(&v),sizeof v);
    corpus.close();
    if(!out || !code || !corpus || !compiled || observed!=compiled) invalid=true;
    std::fprintf(stderr,"[vu-probe] first=%u end=%u compiled=%llu misses=%llu images=%zu invalid=%d\n",
        first,end,(unsigned long long)compiled,(unsigned long long)misses,images.size(),int(invalid));
    return !invalid;
}
}
