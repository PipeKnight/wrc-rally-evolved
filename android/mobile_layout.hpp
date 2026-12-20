#pragma once
#include <array>
#include <vector>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <unordered_set>

// Offline audit. Fit a projection on training vertices, then test on
// withheld vertices. Nothing reconstructed here may reach the renderer.
namespace mobile_layout {
using Row=std::array<double,4>;
struct Point { double x,y,q; };
struct Blob {
    std::vector<std::uint16_t> xyz;
    bool operator==(const Blob&) const=default;
};
struct Hash {
    size_t operator()(const Blob& b)const{
        size_t h=1469598103934665603ull;
        for(auto v:b.xyz) h=(h^v)*1099511628211ull;
        return h;
    }
};
struct Score {
    unsigned eligible=0,solved=0,projected=0,hits=0,hitVertices=0,unique=0;
    std::unordered_set<Blob,Hash> prev,cur;
    void advance() {
        prev.swap(cur);
        cur.clear();
    }
    void test(const std::vector<std::uint32_t>& src,const Point* screen,unsigned n,unsigned layout) {
        ++eligible;
        Blob blob;blob.xyz.reserve(3*n);
        Row rows[64];
        for(unsigned j=0;j<n;++j){
            const unsigned v=(layout<2?2*j:j)+(layout%2)*(layout<2?1:n);
            std::int16_t xyzw[4];std::memcpy(xyzw,src.data()+2*v,8);
            rows[j]={double(xyzw[0]),double(xyzw[1]),double(xyzw[2]),1.};
            for(unsigned k=0;k<3;++k)blob.xyz.push_back(static_cast<std::uint16_t>(xyzw[k]));
        }
        if(prev.contains(blob)){++hits;hitVertices+=n;}
        if(cur.size()<8192 && cur.insert(std::move(blob)).second)++unique;
        // Solve q*(aX+bY+cZ+d) ~= x (and y,1) by pivoted elimination.
        // Hold out every third point. Degenerate/planar inputs do not count.
        double m[4][7]{};
        for(unsigned j=0;j<n;++j){
            double q=screen[j].q/screen[0].q;
            if(!(q>0.01 && q<100))return;
            for(unsigned i=0;i<4;i++)rows[j][i]*=q;
            if(j%3==2)continue;
            for(unsigned i=0;i<4;++i){
                auto a=rows[j][i];
                for(unsigned k=0;k<4;++k)m[i][k]+=a*rows[j][k];
                m[i][4]+=a*screen[j].x;m[i][5]+=a*screen[j].y;m[i][6]+=a;
            }
        }
        for(unsigned i=0;i<4;++i){
            unsigned p=i;
            for(unsigned k=i+1;k<4;++k)if(std::abs(m[k][i])>std::abs(m[p][i]))p=k;
            if(std::abs(m[p][i])<1e-8)return;
            if(i!=p)std::swap(m[i],m[p]);
            const auto scale=m[i][i];
            for(unsigned k=i;k<7;++k)m[i][k]/=scale;
            for(unsigned r=0;r<4;++r)if(r!=i){
                const auto f=m[r][i];
                for(unsigned k=i;k<7;++k)m[r][k]-=f*m[i][k];
            }
        }
        ++solved;
        double loX=65535,hiX=0,loY=65535,hiY=0;
        for(unsigned j=0;j<n;++j) {
            double x=0,y=0,w=0;
            for(unsigned i=0;i<4;i++){
                x+=rows[j][i]*m[i][4]; y+=rows[j][i]*m[i][5]; w+=rows[j][i]*m[i][6];
            }
            if(!(std::abs(x-screen[j].x)<2 && std::abs(y-screen[j].y)<2 && std::abs(w-1)<0.0001))return;
            loX=std::min(loX,x);hiX=std::max(hiX,x);loY=std::min(loY,y);hiY=std::max(hiY,y);
        }
        if(hiX-loX>=16 && hiY-loY>=16)++projected;
    }
};
struct Probe {
    std::array<Score,4> scores;
    void advance(){for(auto& x:scores)x.advance();}
    void finish(){
        unsigned i=0;
        for(auto& x:scores){
            std::fprintf(stderr,"[layout-fit] layout=%u eligible=%u fullrank=%u projected=%u repeated=%u vertices=%u distinct=%u\n",i++,x.eligible,x.solved,x.projected,x.hits,x.hitVertices,x.unique);
            x=Score{};
        }
    }
    void sample(const std::vector<std::uint32_t>& src,const std::uint8_t* data,unsigned n) {
        if(n<12 || n>64 || src.size()!=4*n)return;
        Point points[64];
        for(unsigned j=0;j<n;++j){
            float q;
            std::uint32_t xy[2];
            std::memcpy(&q,data+j*48+8,4);
            std::memcpy(xy,data+j*48+32,8);
            if(!std::isfinite(q)||q==0)return;
            points[j]={double(xy[0]&65535),double(xy[1]&65535),q};
        }
        for(unsigned i=0;i<4;i++)scores[i].test(src,points,n,i);
    }
};
}
