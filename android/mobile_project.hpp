#pragma once
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>

// Coordinates in the first V4-16 vector. Read before the VU call. No reads
// of the GIF stream or guest memory during projection. Validation only.
namespace mobile_project {
struct Vertex { float x,y,z,q; };
struct Stream {
    Vertex result[64]{};
    unsigned count=0;
    void predict(const std::uint32_t* src,unsigned words,const std::uint8_t* mem,unsigned base) {
        count=0;
        if(!src || !mem || words<48 || words>256 || words%4 || base>1020)return;
        float m[4][4];
        std::memcpy(m,mem+16*base,sizeof m);
        for(unsigned j=0;j<words/4;++j){
            std::int16_t in[4];std::memcpy(in,src+4*j,8);
            float c[4];
            for(unsigned k=0;k<4;k++){
                float dot=(float(in[0])/4096.f)*m[0][k];
                dot+=(float(in[1])/4096.f)*m[1][k];
                dot+=(float(in[2])/4096.f)*m[2][k];
                c[k]=dot+m[3][k];
                if(!std::isfinite(c[k]))return;
            }
            if(!(c[3]>0))return;
            const float q=1.f/c[3];
            if(!std::isfinite(q))return;
            result[j]={c[0]*q*16,c[1]*q*16,c[2]*q,q};
        }
        count=words/4;
    }
};
struct Audit {
    unsigned asked=0,valid=0,perspective=0,xy=0,exact=0,z0=0,z4=0,zNear=0;
    unsigned vertices=0,exactXY=0;
    void compare(const Stream& stream,const std::uint8_t* packet,unsigned n) {
        ++asked;
        if(n!=stream.count || !n)return;
        ++valid;
        bool w=true,pos=true,bits=true,depth0=true,depth4=true,near=true;
        for(unsigned j=0;j<n;++j){
            auto& p=stream.result[j];
            float q;
            std::uint32_t v[3];
            std::memcpy(&q,packet+j*48+8,4);
            std::memcpy(v,packet+j*48+32,12);
            const int x=int(v[0]&65535),y=int(v[1]&65535);
            w&=std::isfinite(q) && std::abs(q/p.q-1.f)<0.0001f;
            pos&=std::abs(p.x-x)<2 && std::abs(p.y-y)<2;
            const bool match=std::trunc(p.x)==x && std::trunc(p.y)==y;
            ++vertices;exactXY+=match;bits&=match;
            depth0&=std::trunc(double(p.z))==v[2];
            depth4&=std::trunc(double(p.z)*16)==v[2];
            near&=std::abs(double(p.z)*16-v[2])<2;
        }
        perspective+=w;xy+=w&&pos;exact+=w&&bits;
        z0+=w&&pos&&depth0;z4+=w&&pos&&depth4;zNear+=w&&pos&&near;
    }
    void report() const {
        std::fprintf(stderr,"[pre-vu] asked=%u valid=%u q=%u xy=%u exact=%u z0=%u z4=%u near=%u vertices=%u exactXY=%u\n",asked,valid,perspective,xy,exact,z0,z4,zNear,vertices,exactXY);
    }
};
}
