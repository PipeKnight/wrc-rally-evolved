// SS1 raster-only experiment. All counters belong to the render thread.
#pragma once
#include <cstdint>
#include <cstdio>
#include <string>

namespace wrc_pass {
using I=std::uint32_t;
using U=unsigned long long;
inline I mode=0,field=0,first=0;
inline bool clocked=false;
inline U batches=0,shapes=0,bounds=0,alias=0,texture=0,state=0,eligible=0,prims=0,used=0;
inline bool active(){return clocked && first && field-first<8;}
inline bool report(){
    const bool ok=mode<=5 && eligible && prims && prims<=shapes &&
        batches==bounds+alias+texture+state+eligible && used==(mode>=2?eligible:0);
    std::fprintf(stderr,"[wrc-pass] mode=%u clock=%d batches=%llu shapes=%llu bounds=%llu "
        "alias=%llu texture=%llu state=%llu eligible=%llu prims=%llu used=%llu invalid=%d\n",
        mode,clocked,batches,shapes,bounds,alias,texture,state,eligible,prims,used,!ok);
    return ok;
}
bool finish(const std::string&);
}
