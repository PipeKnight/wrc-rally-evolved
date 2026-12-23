// Private WRC experiment. One writer per counter, sampled after the workers join.
#pragma once
#include <cstdio>

namespace wrc_matrix {
using U=unsigned long long;
inline unsigned mode=8;
inline bool check_stream=false,registered=false,tile_bounds=false;
inline U runs=0,vertices=0,adc=0,shapes=0,rejected=0;
inline U batches=0,prims=0,inline_lists=0,helper_lists=0,tiles=0,entries=0,words=0;
inline unsigned calls=0,eligible=0,hits=0,transformed=0;
inline bool integer(){ return mode&1; }
inline bool bounds(){ return mode&2; }
inline bool native(){ return mode&4; }

template<class T> void lists(const T& l,bool deferred){
    ++(deferred?helper_lists:inline_lists);
    tiles+=l.tiles;
    entries+=l.total;
    words+=l.words;
}

inline bool report(bool live){
    const bool valid=mode<8 && registered==(live && native()) && bool(calls)==registered &&
        (!calls || (eligible && hits && transformed && hits<=eligible && eligible<=calls)) &&
        tile_bounds==bounds() && batches && batches==inline_lists+helper_lists &&
        runs && vertices>=shapes+adc && rejected<shapes && prims && entries && tiles && words;
    std::fprintf(stderr,"[wrc-matrix] mode=%u integer=%d bounds=%d native=%d verify=%d "
        "runs=%llu vertices=%llu adc=%llu shapes=%llu rejected=%llu "
        "batches=%llu prims=%llu inline=%llu helper=%llu tiles=%llu entries=%llu words=%llu "
        "calls=%u eligible=%u hits=%u transformed=%u invalid=%d\n",
        mode,integer(),tile_bounds,registered,check_stream,runs,vertices,adc,shapes,rejected,
        batches,prims,inline_lists,helper_lists,tiles,entries,words,calls,eligible,hits,transformed,!valid);
    return valid;
}
}
