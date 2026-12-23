#pragma once
#include "native_strip.hpp"
namespace native_strip {
// The adapter supplies the live registers and tag layout. The calculator
// owns the entire strip, including the final speculative read. There is
// exactly one kick, before the final XYZ word becomes visible.
template<class Kick>
inline bool execute(Vu0Regs& r,u8* mem,u32& hop,Kick kick){
    const unsigned base=r.vi[15], dest=r.vi[2], tag=dest+4;
    if(base>1023 || tag>1023 || r.vf[0].w[3]!=0x3f800000u ||
       (r.status&0xc0u)!=0xc0u)return false;
    u16 header;std::memcpy(&header,mem+16*base,2);
    unsigned n=unsigned(header)-32768u;
    if(n<2 || n>64 || base+5+2*n>1024 || tag+1+3*n>1024 ||
       !(base+5+2*n<=dest || tag+1+3*n<=base) ||
       !(tag+1+3*n<=772 || dest>774))return false;
    if(!local)local.reset(new(std::nothrow) MeshCache{});
    if(!local)return false;
    const auto* mesh=local->get(mem+(base+1)*16,n);
    const auto* next=mem+(base+1+2*n)*16;
    v4u a,b;
    std::memcpy(&a,next,16);std::memcpy(&b,next+16,16);
    const Pair drain{vitof(a,12),vitof(b,12),0u-(a[3]&1u)};
    std::memcpy(mem+(dest+1)*16,mem+772*16,48);
    r.vf[15].w[0]=0xffff0000u|header;
    std::memcpy(mem+tag*16,&r.vf[15],16);
    r.vf[26].w[3]=vaddd(vsplat(0u),vsplat(vshadow(r.vf[21])[0]))[0];
    FlagPipeV fl;fl.start(r);
    auto* out=mem+(tag+1)*16;
    const auto m0=vshadow(r.vf[1]),m1=vshadow(r.vf[2]),m2=vshadow(r.vf[3]),m3=vshadow(r.vf[4]);
    const auto l0=vshadow(r.vf[7]),l1=vshadow(r.vf[8]),l2=vshadow(r.vf[9]);
    const auto ambient=(v4u)((v4f)vshadow(r.vf[10])+(v4f)vsplat(0u)),color=vshadow(r.vf[11]);
    u32 last_q=0;
    ++stats.eligible;stats.vertices+=n;
    for(unsigned j=0;j<=n;++j) {
        const auto& p=j==n?drain:mesh[j];
        v4u clip=vmuld(m0,vsplat(p.a[0]));
        clip=vmaddd(clip,m1,vsplat(p.a[1]));
        const auto acc=vmaddd(clip,m2,vsplat(p.a[2]));
        clip=vaddd(acc,m3);
        auto dot=vmuld(l0,vsplat(p.a[3]));
        dot=vmaddd(dot,l1,vsplat(p.b[2]));
        dot=vmaddd(dot,l2,vsplat(p.b[3]));
        const auto diffuse=vmax(dot,vsplat(0u));
        auto rgba=vmaddd(ambient,color,vsplat(diffuse[0]));
        rgba[3]=r.vf[26].w[3];
        if(j==n) {
            // The final multiply uses n, while the paired load has
            // already prefetched n+1 and latched its unmasked flag.
            std::memcpy(&a,next+32,16);std::memcpy(&b,next+48,16);
            vstore(r.vf[31],vitof(a,12));vstore(r.vf[30],vitof(b,12));
            std::memcpy(&r.vf[29],mem+774*16,16);
            r.vf[29].w[0]=p.b[0];r.vf[29].w[1]=p.b[1];r.vf[29].w[2]=0x3f800000u;
            r.vf[28].w[0]=diffuse[0];
            vstore(r.vf[27],clip);vstore(r.vf[26],rgba);
            auto tail=ambient;tail[3]=acc[3];vstore(r.acc,tail);
            vu::div(r,r.vf[0].w[3],clip[3]);
            fl.push_last<14u,false>(rgba);
            break;
        }
        last_q=fp::div(r.vf[0].w[3],clip[3]).value;
        const auto q=vqd(last_q);
        auto st=vmuld(v4u{p.b[0],p.b[1],0x3f800000u,0},q);
        st[3]=r.vf[25].w[3];
        auto xyz=vftoi(vmuld(clip,q),4);
        xyz[3]=p.adc;
        std::memcpy(out+48*j,&st,16);std::memcpy(out+48*j+16,&rgba,16);
        if(j+1<n)std::memcpy(out+48*j+32,&xyz,16);
        else {vstore(r.vf[25],st);vstore(r.vf[24],xyz);}
    }
    // At request the drain DIV is still pending and the final XYZ store
    // has not advanced VI11. Materialize those values only for the shadow.
    if constexpr(requires{kick(dest,last_q,tag+3*n,drain.adc,a[3],base+5+2*n);})
        kick(dest,last_q,tag+3*n,drain.adc,a[3],base+5+2*n);
    else kick(dest);
    std::memcpy(out+48*(n-1)+32,&r.vf[24],16);
    r.vi[2]=u16(849-dest);r.vi[3]=1;r.vi[4]=0;r.vi[11]=tag+1+3*n;
    r.vi[13]=u16(drain.adc);r.vi[14]=u16(a[3]);
    r.vi[15]=base+5+2*n;
    fl.finish(r);
    hop=(r.vi[7]*8u)&16383;
    return true;
}
}
