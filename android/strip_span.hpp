#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>

// Whole PACKED ST/RGBAQ/XYZ2 triangle strips. API is agnostic to the title,
// addresses, VU program ID, and producer. Never cache transformed coordinates.
namespace mobile_strip {
using u32=std::uint32_t;
using u64=std::uint64_t;
struct Stats {u64 runs=0,vertices=0,adc=0,shapes=0,rejected=0;};
struct Word { u32 v[4]; };
inline u32 color(const Word& c) {
    return (c.v[0]&255u)|((c.v[1]&255u)<<8)|((c.v[2]&255u)<<16)|((c.v[3]&255u)<<24);
}
inline bool accepts(u32 n, u64 regs, u32 nr, u32 r, u64 prim, int queued) {
    return nr==3 && !r && (regs&4095)==0x512 && (prim&7)==4 && !queued && n>=9 && n%3==0;
}
struct Clip {
    int lx,hx,ly,hy,ox,oy;
    template<class S> explicit Clip(const S& s) {
        const auto& c=s.ctx[((s.prmodecont&1?s.prim:s.prmode)>>9)&1];
        lx=c.scissor&2047; hx=(c.scissor>>16)&2047;
        ly=(c.scissor>>32)&2047; hy=(c.scissor>>48)&2047;
        ox=c.xyoffset&65535; oy=(c.xyoffset>>32)&65535;
    }
    // Same integer sample box as triangle_scalar at 1x. The upper endpoint
    // is exclusive. No orientation, occlusion, or LOD heuristics.
    static bool empty(int a,int b,int c,int offset,int lo,int hi) {
        int begin=(std::min({a,b,c})-offset+15)>>4;
        int end=(std::max({a,b,c})-offset+15)>>4;
        return lo>hi || end<=std::max(lo,begin) || begin>hi;
    }
    template<class V> bool misses(const V* v) const {
        return empty(v[0].x,v[1].x,v[2].x,ox,lx,hx) ||
               empty(v[0].y,v[1].y,v[2].y,oy,ly,hy);
    }
    // At 1x, use integer coordinates in sixteenths. Retain every boundary
    // sample regardless of edge convention. With both spans below 4096,
    // float edge products on the GPU have the same sign test as int32.
    template<class V> bool no_samples(const V* v) const {
        int ax=v[0].x,ay=v[0].y,bx=v[1].x,by=v[1].y,cx=v[2].x,cy=v[2].y;
        int x0=std::min({ax,bx,cx}),x1=std::max({ax,bx,cx});
        int y0=std::min({ay,by,cy}),y1=std::max({ay,by,cy});
        if(x1-x0>=4096 || y1-y0>=4096)return false;
        int left=std::max(lx,(x0-ox+15)>>4),right=std::min(hx,(x1-ox-1)>>4);
        int top=std::max(ly,(y0-oy+15)>>4),bottom=std::min(hy,(y1-oy-1)>>4);
        if(left>right || top>bottom)return true;
        if((right-left+1)*(bottom-top+1)>12)return false;
        for(int y=oy+top*16;y<=oy+bottom*16;y+=16){
            for(int x=ox+left*16;x<=ox+right*16;x+=16){
                int ab=(ax-x)*(by-y)-(ay-y)*(bx-x);
                int bc=(bx-x)*(cy-y)-(by-y)*(cx-x);
                int ca=(cx-x)*(ay-y)-(cy-y)*(ax-x);
                if((ab>=0 && bc>=0 && ca>=0)||(ab<=0 && bc<=0 && ca<=0))return false;
            }
        }
        return true;
    }
};
template<class V,class S,class Read,class Draw>
inline Stats execute_from(S& s,u32 n,Read read,Draw draw) {
    // One decode per vertex. Batch up to 32 adjacent triangles, with their
    // two predecessors carried across block boundaries without re-decoding.
    V mesh[34];
    const Clip box(s);
    Stats stats{1,n};
    Word st{},rgba{};
    const u32 u=s.uv&16383, v=(s.uv>>16)&16383;
    const auto f=std::uint8_t(s.fog>>56);
    unsigned carry=0;
    bool started=false;
    while(n) {
        const unsigned k=std::min(32u,n); n-=k;
        for(unsigned j=0;j<k;j++) {
            Word xyz;
            read(st,rgba,xyz);
            V& p=mesh[carry+j];
            p.x=xyz.v[0]&65535; p.y=xyz.v[1]&65535; p.z=xyz.v[2]; p.f=f;
            p.r=std::uint8_t(rgba.v[0]); p.g=std::uint8_t(rgba.v[1]);
            p.b=std::uint8_t(rgba.v[2]); p.a=std::uint8_t(rgba.v[3]);
            p.u=u; p.v=v;
            std::memcpy(&p.q,&st.v[2],4);
            std::memcpy(&p.s,&st.v[0],4);
            std::memcpy(&p.t,&st.v[1],4);
            if(xyz.v[3]&0x8000) {++stats.adc;continue;}
            if(carry+j<2)continue;
            ++stats.shapes;
            auto* tri=&p-2;
            // Keep the first draw so the reference flushes pending uploads.
            if(started && (box.misses(tri)
#ifdef PS2_MOBILE_INTEGER_COVERAGE
                           || (PS2_MOBILE_INTEGER_COVERAGE && box.no_samples(tri))
#endif
                           )) {++stats.rejected;continue;}
            draw(tri); started=true;
        }
        auto end=mesh+carry+k;
        // The last vertex remains in slot 2 as in kick(), including for ADC.
        if(!n){s.queue[0]=end[-2];s.queue[1]=s.queue[2]=end[-1];break;}
        mesh[0]=end[-2];mesh[1]=end[-1];carry=2;
    }
    s.count=2;
    std::memcpy(&s.q,&st.v[2],4);
    std::memcpy(&s.st,st.v,8);
    s.rgbaq=color(rgba)|(u64(st.v[2])<<32);
    return stats;
}
template<class V,class S,class Draw>
inline Stats execute(S& s,const std::uint8_t* src,u32 n,Draw draw) {
    return execute_from<V>(s,n,[&](Word& st,Word& rgba,Word& xyz){
        std::memcpy(&st,src,16); std::memcpy(&rgba,src+16,16); std::memcpy(&xyz,src+32,16);
        src+=48;
    },draw);
}
}
