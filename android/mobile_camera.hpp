#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>

// Downsample the expensive search. Capture only input data before VU execution.
// The direct predictor uses no fitted constants. A separate diagnostic
// searches for proportional depth gradients. Only the latter fits Q.
namespace mobile_camera {
struct Probe {
    float state[1056][4]{};
    unsigned samples=0,eligible=0,examined=0;
    bool valid=false;
    struct Row {unsigned match=0, x=0, y=0, both=0;};
    Row rows[1056]{};
    Row fixed[1056]{};
    unsigned top=0,anyW=0,anyXY=0;
    std::array<unsigned,1024> relativeW{},relativeXY{};
    struct Depth { unsigned n=0,constant=0,unit=0; double a=0,b=0; };
    Depth depth[2][4][1056]{};
    void start(const void* regs,const void* mem,bool candidate,unsigned base=0) {
        top=base&1023;
        valid=candidate && (++samples%53==0);
        if(!valid)return;
        std::memcpy(state,regs,32*16);
        std::memcpy(state+32,mem,1024*16);
    }
    void sample(const std::uint32_t* words,unsigned size,const std::uint8_t* strip,unsigned n){
        if(!valid || n<12 || n>64 || size!=4*n)return;
        ++eligible;
        struct Point {float x,y,z,q;int sx,sy;};
        Point v[64];
        float lo=1e30f,hi=-1e30f;
        for(unsigned j=0;j<n;j++){
            std::int16_t p[4];float q;std::uint32_t xy[2];
            std::memcpy(p,words+j*4,8);
            std::memcpy(&q,strip+j*48+8,4);
            std::memcpy(xy,strip+j*48+32,8);
            if(!std::isfinite(q)||q<=0)return;
            v[j]={float(p[0]),float(p[1]),float(p[2]),q,int(xy[0]&65535),int(xy[1]&65535)};
            lo=std::min(lo,q);hi=std::max(hi,q);
        }
        if(!(hi>lo*1.001f))return;
        ++examined;
        // Use two points to propose a scale and translation, then test
        // every other vertex. Try both orientations and all four lanes.
        unsigned low=0,high=0;
        for(unsigned j=0;j<n;++j){
            if(v[j].q==lo)low=j;
            if(v[j].q==hi)high=j;
        }
        for(unsigned k=0;k+3<1056;++k){
            if(k>=29 && k<32)continue;
            for(unsigned axis=0;axis<2;++axis)for(unsigned lane=0;lane<4;++lane){
                if(axis==1 && lane!=0)continue;
                auto at=[&](unsigned i){return double(axis?state[k][i]:state[k+i][lane]);};
                const double x=at(0),y=at(1),z=at(2),bias=at(3);
                auto linear=[&](unsigned j){return v[j].x*x+v[j].y*y+v[j].z*z;};
                const double diff=linear(low)-linear(high);
                if(!(std::abs(diff)>1e-10 && std::abs(diff)<1e16))continue;
                const double a=(1./lo-1./hi)/diff, b=1./lo-a*linear(low);
                bool ok=true;
                for(unsigned j=0;j<n;++j) {
                    if(!(std::abs((a*linear(j)+b)*v[j].q-1)<0.00001)){ok=false;break;}
                }
                if(!ok)continue;
                auto& d=depth[axis][lane][k];
                ++d.n;
                const double r=bias!=0?b/bias:0;
                if(d.n==1){d.a=a;d.b=r;}
                if(std::abs(a-d.a)<std::abs(d.a)*0.0005 && r!=0 && std::abs(r-d.b)<std::abs(d.b)*0.0005)++d.constant;
                if(std::abs(a-1)<0.0005)++d.unit;
            }
        }
        bool seenW=false,seenXY=false;
        for(unsigned k=0;k+3<1056;k++){
            if(k>=29 && k<32)continue;
            const auto* a=state+k;
            auto check=[&](float scale,Row& row){
            bool mx=true,my=true,ok=true;
            for(unsigned j=0;j<n;++j){
                const auto& p=v[j];
                auto dot=[&](unsigned i){return (p.x*a[0][i]+p.y*a[1][i]+p.z*a[2][i])*scale+a[3][i];};
                const float w=dot(3);
                if(!(std::abs(w*p.q-1.f)<0.0001f)){ok=false;break;}
                const float x=dot(0)*(16.f/w),y=dot(1)*(16.f/w);
                mx&=std::abs(x-float(p.sx))<2;
                my&=std::abs(y-float(p.sy))<2;
            }
            if(ok){++row.match;row.x+=mx;row.y+=my;row.both+=mx&&my;}
            return ok?(mx&&my?2:1):0;
            };
            check(1.f,rows[k]);
            const int result=check(1.f/4096,fixed[k]);
            seenW|=result>0;seenXY|=result==2;
            if(k>=32 && result){
                unsigned off=(k-32-top)&1023;
                ++relativeW[off];relativeXY[off]+=result==2;
            }
        }
        anyW+=seenW;anyXY+=seenXY;
    }
    void finish() const {
        std::fprintf(stderr,"[camera] eligible=%u varying=%u\n",eligible,examined);
        std::fprintf(stderr,"[predict] distinctW=%u distinctXY=%u varying=%u\n",anyW,anyXY,examined);
        for(unsigned i=0;i<1056;i++){
            const auto& d=fixed[i];
            if(d.match>=3)std::fprintf(stderr,"[predict] bank=%s addr=%u w=%u x=%u y=%u xy=%u\n",i<32?"vf":"mem",i<32?i:i-32,d.match,d.x,d.y,d.both);
            if(i<1024 && relativeW[i]>=3)std::fprintf(stderr,"[predict] offset=%u w=%u xy=%u\n",i,relativeW[i],relativeXY[i]);
        }
        for(unsigned i=0;i<1056;++i)for(unsigned axis=0;axis<2;++axis)for(unsigned lane=0;lane<4;++lane){
            auto& d=depth[axis][lane][i];
            if(d.n>=10 && d.n*100>=examined)
                std::fprintf(stderr,"[camera-fit] bank=%s start=%u row=%u lane=%u count=%u constant=%u unit=%u a=%g ratio=%g\n",i<32?"vf":"mem",i<32?i:i-32,axis,lane,d.n,d.constant,d.unit,d.a,d.b);
        }
        for(unsigned i=0;i<1056;++i)if(rows[i].match>=3)
            std::fprintf(stderr,"[camera-row] bank=%s start=%u w=%u x=%u y=%u xy=%u\n",
                i<32?"vf":"mem",i<32?i:i-32,rows[i].match,rows[i].x,rows[i].y,rows[i].both);
    }
};
}
