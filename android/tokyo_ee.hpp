// Private desktop diagnostic: preserve the first observed instruction page at
// every new entry, including replacements at the same virtual address.
#pragma once
#include "ps2/memory.hpp"
#include "ps2/system.hpp"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <unordered_map>
#include <vector>

namespace tokyo_ee {
struct Hit {
    unsigned first=0,last=0,page=0,word=0;
    unsigned long long calls=0;
};
struct History {
    std::unordered_map<unsigned,Hit> seen;
    std::unordered_map<unsigned,unsigned> latest;
    std::vector<std::vector<unsigned char>> images;
    std::FILE* out=std::fopen("entries.txt","wb");
    void emit(unsigned pc,const Hit& h) {
        if(!out || std::fprintf(out,"%08x %u %u %llu %u %08x\n",pc,h.first,h.last,h.calls,h.page,h.word)<=0)
            std::abort();
    }
    ~History(){
        for(const auto& [pc,h]:seen) emit(pc,h);
        if(!out || std::fclose(out)) std::abort();
    }
    void record(unsigned pc) {
        auto& hit=seen[pc];
        unsigned word;
        std::memcpy(&word,ps2::g_ram+pc,4);
        const unsigned f=static_cast<unsigned>(ps2::frames_run());
        if(!hit.calls || word!=hit.word) {
            if(hit.calls) emit(pc,hit);
            constexpr unsigned size=16384;
            const auto base=pc&~(size-1);
            const auto* src=ps2::g_ram+base;
            auto& index=latest[base];
            if(!index || std::memcmp(images[index-1].data(),src,size)) {
                images.emplace_back(src,src+size);
                index=static_cast<unsigned>(images.size());
                char path[64];
                std::snprintf(path,sizeof path,"ee/%08x-%u.bin",base,index);
                auto* file=std::fopen(path,"wb");
                if(!file || std::fwrite(src,1,size,file)!=size || std::fclose(file)) std::abort();
            }
            hit={f,f,index,word,0};
        }
        ++hit.calls;
        hit.last=f;
    }
};
inline void record(unsigned pc) {
    static History history;
    history.record(pc);
}
}
