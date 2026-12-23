// Render thread only. No instrumentation writes to disk during a timed replay.
#pragma once
#include "wrc_pass.hpp"
#include <algorithm>

namespace wrc_upload {
inline unsigned fixed=2;
struct Stats {
    unsigned long long visits,requests,bytes,hits,cached,blocked,disjoint,submits;
    unsigned long long inserts,evictions,wraps,forced,retry_miss;
    std::size_t resident,peak;
};
inline Stats fields[15000]{};
inline Stats& row(){
    return fields[wrc_pass::field<15000?wrc_pass::field:0];
}
inline void begin(unsigned field){
    wrc_pass::field=field;
    ++row().visits;
}
inline bool report(){
    bool ok=fixed<=1 && !fields[0].requests && !fields[0].submits && !fields[0].visits;
    std::size_t live=0;
    for(unsigned f=1;f<15000;++f){
        const auto& s=fields[f];
        if(!s.visits && !s.submits && !s.requests) continue;
        if(s.visits!=1 || (fixed && s.disjoint) || s.cached!=s.hits+s.inserts ||
           s.evictions>live+s.inserts) ok=false;
        live+=s.inserts-s.evictions;
        if(s.requests && live!=s.resident) ok=false;
        std::fprintf(stderr,"[ss1-ring] %u %llu %llu %llu %llu %llu %llu %zu %zu %llu %llu %llu %llu %llu %llu\n",
                     f,s.requests,s.bytes,s.hits,s.cached,s.blocked,s.disjoint,live,s.peak,s.submits,
                     s.inserts,s.evictions,s.wraps,s.forced,s.retry_miss);
    }
    std::fprintf(stderr,"[ss1-upload] fixed=%u invalid=%d\n",fixed,!ok);
    return ok;
}
}
