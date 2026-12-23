// Only ordinary main RAM can bypass an EE memory call. Keep all other
// addresses, watchpoints and left/right merge operations in the runtime.
#pragma once
#include "ps2/memory.hpp"
#include <cstdio>
#include <cstdlib>

namespace toca_ram {
using U=std::uint32_t;
using Count=unsigned long long;
inline __attribute__((visibility("hidden"))) bool enabled=false;
inline __attribute__((visibility("hidden"))) Count visits[32]{};

#ifdef TOCA_RAM_SHADOW
inline Count traffic[4]{};
inline void boundary(unsigned f){
    if(f%100==0) std::fprintf(stderr,"[ram-check] %u %llu %llu %llu %llu\n",
                              f,traffic[0],traffic[1],traffic[2],traffic[3]);
}
#endif

inline void report(){
    std::fprintf(stderr,"[toca-ram] %u",unsigned(enabled));
    for(auto count:visits) std::fprintf(stderr," %llu",count);
    std::fputc('\n',stderr);
}

template<class T,auto Stock>
[[gnu::always_inline]] inline void read(U a,T& v){
    const bool direct=a<ps2::kRamSize;
#ifdef TOCA_RAM_SHADOW
    ++traffic[!direct];
#endif
    if(direct) [[likely]] {
        __builtin_memcpy(&v,ps2::g_ram+a,sizeof v);
#ifdef TOCA_RAM_SHADOW
        T reference;
        if constexpr(sizeof(T)==16) Stock(a,reference);
        else reference=Stock(a);
        if(std::memcmp(&v,&reference,sizeof v)) std::abort();
#endif
    }else{
        if constexpr(sizeof(T)==16) Stock(a,v);
        else v=Stock(a);
    }
}

template<class T,auto Other>
[[gnu::always_inline]] inline void write(U a,const T& v){
    const bool direct=a<ps2::g_store_ram_end;
#ifdef TOCA_RAM_SHADOW
    ++traffic[2+!direct];
#endif
    if(direct) [[likely]] {
        __builtin_memcpy(ps2::g_ram+a,&v,sizeof v);
#ifdef TOCA_RAM_SHADOW
        if(std::memcmp(ps2::g_ram+a,&v,sizeof v)) std::abort();
#endif
    }else Other(a,v);
}

#define TOCA_SCALAR(bits) \
    [[gnu::always_inline]] inline std::uint##bits##_t ld##bits(U a){ \
        std::uint##bits##_t v; read<decltype(v),ps2::ld##bits>(a,v); return v; \
    } \
    [[gnu::always_inline]] inline void st##bits(U a,std::uint##bits##_t v){ \
        write<decltype(v),ps2::st##bits##_other>(a,v); \
    }
TOCA_SCALAR(8)
TOCA_SCALAR(16)
TOCA_SCALAR(32)
TOCA_SCALAR(64)
#undef TOCA_SCALAR
[[gnu::always_inline]] inline void ld128(U a,ps2::Reg128& v){read<ps2::Reg128,ps2::ld128>(a,v);}
[[gnu::always_inline]] inline void st128(U a,const ps2::Reg128& v){write<ps2::Reg128,ps2::st128_other>(a,v);}
}
