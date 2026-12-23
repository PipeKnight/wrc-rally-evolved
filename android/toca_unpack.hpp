// Private serial VIF1 trial. The caller has already checked the complete
// command payload, applied TOPS and handled pending MSCAL/MSCNT ordering.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>

namespace toca_unpack {
using U=std::uint32_t;
using Byte=std::uint8_t;
inline bool enabled=false;
inline unsigned long long hits[4]{};

inline void report(){
    std::fprintf(stderr,"[toca-unpack] %u %llu %llu %llu %llu\n",
                 unsigned(enabled),hits[0],hits[1],hits[2],hits[3]);
}

template<class T>
inline void colors(Byte* out,const Byte* src,U n){
    for(U i=0;i<n;++i){
        T v[4];
        std::memcpy(v,src+4*i,4);
        const U rgba[]={U(v[0]),U(v[1]),U(v[2]),U(v[3])};
        std::memcpy(out+48*i,rgba,16);
    }
}

inline bool write(Byte* mem,U addr,U op,U n,U cl,bool usn,U mask,const U* row,const U* data){
    // WL=1: the mask uses its low byte on every write. No fill, wrap,
    // STMOD feedback, or partial element can enter these four paths.
    if((cl!=1 && cl!=3) || !n || n>256 || addr>=1024 || addr+(n-1)*cl>=1024) return false;
    auto* out=mem+16*addr;
    auto* src=reinterpret_cast<const Byte*>(data);
    switch(op){
    case 0x6C:
        if(n==1) std::memcpy(out,src,16);
        else if(cl==1) std::memcpy(out,src,16*n);
        else return false;
        ++hits[0];
        return true;
    case 0x68:
        for(U i=0;i<n;++i){
            U xyz[4]={};
            std::memcpy(xyz,src+12*i,12);
            std::memcpy(out+16*cl*i,xyz,16);
        }
        ++hits[1];
        return true;
    case 0x6E:
        if(cl!=3) return false;
        if(usn) colors<Byte>(out,src,n);
        else colors<std::int8_t>(out,src,n);
        ++hits[2];
        return true;
    case 0x74:
        if(cl!=3 || mask!=0xFFFFFF50u) return false;
        for(U i=0;i<n;++i){
            std::memcpy(out+48*i,src+8*i,8);
            std::memcpy(out+48*i+8,row+2,8);
        }
        ++hits[3];
        return true;
    default: return false;
    }
}
}
