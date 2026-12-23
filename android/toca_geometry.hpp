// Linux differential only. Hash the actual consumer-side traffic and SPU2
// payloads. Retain one receipt per picture rather than gigabytes of packets.
#pragma once
#include <openssl/evp.h>
#include "gs/queue.hpp"

extern "C" void pilot_end_geometry();
namespace geometry {
struct Digest {
    EVP_MD_CTX* ctx=EVP_MD_CTX_new();
    Digest(){reset();}
    ~Digest(){EVP_MD_CTX_free(ctx);}
    void reset(){if(!ctx || !EVP_DigestInit_ex(ctx,EVP_sha256(),nullptr)) std::abort();}
    void add(const void* data,size_t n){if(n && !EVP_DigestUpdate(ctx,data,n)) std::abort();}
    std::string take(){
        unsigned char bytes[32];
        unsigned size=0;
        if(!EVP_DigestFinal_ex(ctx,bytes,&size) || size!=32) std::abort();
        reset();
        std::string result;
        for(auto byte:bytes){
            result+="0123456789abcdef"[byte>>4];
            result+="0123456789abcdef"[byte&15];
        }
        return result;
    }
};
inline bool enabled=false;
inline Digest audio,packets;
inline std::ofstream out("geometry.txt");
inline unsigned gifts[3]{},vblanks=0;
inline unsigned long long bytes=0;
inline void emit(unsigned picture){
    out<<picture<<' '<<vblanks;
    for(auto& n:gifts){out<<' '<<n;n=0;}
    out<<' '<<bytes<<' '<<packets.take()<<'\n';
    vblanks=0;
    bytes=0;
}
inline void finish(){
    emit(0);
    out<<"end "<<enabled<<' '<<ps2::vu1_interpreted_calls()<<' '<<audio.take()<<'\n';
    out.close();
    if(!out) std::abort();
}
}

void geometry_packet(unsigned type,unsigned n,unsigned a,unsigned b,const void* data){
    using namespace ps2::gs::queue;
    // Unknown queue messages may contain pointers or tickets. Reject them.
    const unsigned header[]={type,n,a,b};
    if(type==kGif && a>=1 && a<=3 && b && n==16ull*b){
        ++geometry::gifts[a-1];
        geometry::bytes+=n;
    }else if(type==kVblank && !n && !b){
        ++geometry::vblanks;
    }else if(type!=kPresent || n!=48 || b) std::abort();
    geometry::packets.add(header,sizeof header);
    geometry::packets.add(data,n);
    if(type==kPresent) geometry::emit(a);
}
