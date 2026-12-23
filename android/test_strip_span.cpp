// Compile against each pinned engine's own Vertex, Context and State types.
#include "gs/gs.hpp"
#include "strip_span.hpp"
#include "ordered_strip.hpp"
#include <array>
#include <random>
#include <vector>
#include <cassert>
#include <cmath>

using namespace ps2::gs;
using namespace mobile_strip;
static bool same(float a,float b){return std::memcmp(&a,&b,4)==0;}
static bool equal(const Vertex& a,const Vertex& b){
    return a.x==b.x && a.y==b.y && a.z==b.z && a.r==b.r && a.g==b.g &&
        a.b==b.b && a.a==b.a && a.u==b.u && a.v==b.v && a.f==b.f &&
        same(a.q,b.q) && same(a.s,b.s) && same(a.t,b.t);
}
static bool visible(const Vertex* v,const Context& ctx) {
    for(int axis=0;axis<2;axis++){
        int ofs=(ctx.xyoffset>>(32*axis))&65535;
        auto at=[&](int i){return (int(axis?v[i].y:v[i].x)-ofs)/16.f;};
        int lo=(ctx.scissor>>(32*axis))&2047;
        int hi=(ctx.scissor>>(32*axis+16))&2047;
        int a=std::ceil(std::min({at(0),at(1),at(2)}));
        int b=std::ceil(std::max({at(0),at(1),at(2)}))-1;
        if(std::max(lo,a)>std::min(hi,b))return false;
    }
    return true;
}
int main(){
    std::mt19937 rnd(0x561228);
    {
        struct Read { u64 lo,hi; };
        std::vector<Read> reads={{0,12288*256},{12672*256,4194304}};
        std::array<u32,56> p{};
        std::array<u32,80> s{};
        const u32 fmt[]={3145728,2,0,86,~0u,3211264,2,16384,614,65535};
        for(u32 j=0;j<2;++j){
            auto* t=s.data()+40*j;
            t[0]=j?0x4b0b:0x6b43; t[1]=12288; t[2]=2; t[4]=j?0xff000000u:0;
            t[5]=12544; t[6]=58; t[7]=0xe044206; t[14]=19+j; t[15]=0x404;
            t[18]=15<<16; t[19]=(8<<16)|7; t[23]=65535;
            std::copy_n(fmt,10,t+30);
            p[28*j]=j; p[28*j+3]=0x7f007f;
        }
        auto valid=[&]{return ordered_strip::inset_triangles(p.data(),2,s.data(),2,reads);};
        assert(valid());
        for(u32 k:{0,1,2,3,4,5,6,7,14,15,16,18,19,23,30,31,32,33,34,35,36,37,38,39}){
            const u32 prior=s[40+k];
            s[40+k]=k==18?16:k==19?16|8<<16:~prior;
            assert(!valid()); s[40+k]=prior;
        }
        for(u32 k=28;k<32;++k){
            auto prior=p[k]; p[k]=128; assert(!valid()); p[k]=prior;
        }
        ++reads[0].hi; assert(!valid()); --reads[0].hi;
        --reads[1].lo; assert(!valid()); ++reads[1].lo;
        ++reads[1].hi; assert(!valid()); --reads[1].hi;
        s[0]=0x6b03; s[7]=0x344206; assert(valid());
        s[7]=0x344106; assert(!valid());
        s[0]=0x6b0b; s[7]=0x44206; assert(valid());
        reads.clear(); assert(!valid());
    }
    // Enumerate the GS blend equations rather than testing only the
    // examples from the trace. CROSS-LOD wrapping is checked separately.
    unsigned materials=0;
    for(u32 flags:{0x6b43u,0x6b6bu,0x6b03u,0x4b2bu}){
        for(u32 psm:{19u,20u}) for(u32 wrap=0;wrap<16;++wrap){
            std::array<u32,40> s{};
            s[0]=flags;
            s[6]=49;
            s[14]=psm;
            const bool blend=flags&32,writeDepth=!(flags&8);
            const u32 function=writeDepth && !(flags&64) ? 3 : 0;
            for(u32 mask:{0u,0xff000000u,0x3c000000u,0x80000001u}) for(u32 eq=0;eq<256;++eq){
                s[4]=mask;
                s[7]=(wrap<<24)|(function<<20)|(eq<<12)|(2<<8)|6;
                const bool standard=(eq&15)==4;
                const bool flexible=blend && (flags&64);
                const bool valid=(eq>>4)==4 && (standard || (flexible && ((eq&15)==6 || (eq&15)==8)))
                    && (flexible ? !(mask&0xffffffu) : mask==(function ? 0u : 0xff000000u));
                assert(ordered_strip::accepts_indexed(s.data())==valid);
                if(!valid) continue;
                ++materials;
                assert(!ordered_strip::accepts_level_zero(s.data(),0,true));
                for(auto [index,bits]:{std::pair{0,4u}, {0,16u}, {0,128u}, {6,1u},
                                       {7,16u},{7,256u},{7,1u<<28},{14,8u},{16,2u}}){
                    auto other=s;
                    other[index]^=bits;
                    assert(!ordered_strip::accepts_indexed(other.data()));
                }
            }
        }
    }
    assert(materials==384);
    // Two full page sweeps up to the exact VRAM boundary. Reject gaps,
    // reorderings and state changes anywhere, including in the masked pass.
    for(u32 pitch:{1u,3u,8u,16u,32u}){
        const u32 n=2*pitch,height=256,tiles=pitch*height;
        std::vector<u32> p(n*28),s(n*40);
        const auto valid=[&]{return ordered_strip::page_sweep(p.data(),n,s.data(),n,tiles);};
        for(u32 i=0;i<n;++i){
            auto* r=p.data()+i*28;
            auto* t=s.data()+i*40;
            r[0]=i; r[1]=1; r[2]=i%pitch*64; r[3]=((height-1)<<16)|(r[2]+63);
            r[13]=rnd(); r[24]=rnd();
            t[0]=0x6a00; t[2]=pitch; t[4]=i<pitch?~0u:0u;
            t[5]=16384-tiles; t[6]=0x31; t[7]=0x5044100;
            t[10]=r[2]|((r[2]+63)<<16); t[11]=(height-1)<<16;
        }
        assert(valid());
        assert(!ordered_strip::page_sweep(p.data(),n,s.data(),n-1,tiles));
        assert(!ordered_strip::page_sweep(p.data(),n,s.data(),n,tiles-1));
        for(u32 i=0;i<n;++i){
            for(u32 j:{0,1,2,3}){
                p[i*28+j]^=1;
                assert(!valid());
                p[i*28+j]^=1;
            }
            for(u32 j:{0,1,2,3,4,5,6,7,10,11}){
                s[i*40+j]^=1;
                assert(!valid());
                s[i*40+j]^=1;
            }
        }
        for(u32 z:{tiles-32,16384-tiles+32,16384-tiles-1}){
            for(u32 i=0;i<n;++i) s[i*40+5]=z;
            assert(!valid());
        }
    }
    // The texture's nominal extent wraps. Any change to the proof of its
    // actual four-tap footprint, the output ranges or the GS equations must
    // keep the original raster, even in the final column of the second pass.
    for(u32 n:{16u,32u}) for(u32 fb:{0u,3584u}){
        std::vector<u32> p(n*28),s(n/16*40);
        auto valid=[&]{return ordered_strip::world_columns(p.data(),n,s.data(),n/16,3584,3584*(n/16));};
        for(u32 j=0;j<n/16;++j){
            auto* t=s.data()+j*40;
            t[0]=j?0x6a28:0x6a3a; t[1]=fb; t[2]=8; t[5]=7168; t[6]=49;
            t[7]=j?0x5029200:0x5011200; t[9]=145; t[10]=511<<16; t[11]=447<<16;
            t[12]=12544; t[13]=8; t[15]=0x909; t[23]=0xffffff; t[24]=~0u;
        }
        auto bits=[](u32 x){return std::bit_cast<u32>(float(x));};
        for(u32 j=0;j<n;++j){
            auto* r=p.data()+j*28;
            u32 x=j%16*32;
            r[0]=j/16; r[1]=1; r[2]=x; r[3]=(447<<16)+x+31;
            r[4]=bits(x); r[6]=bits(32); r[7]=bits(448);
            r[13]=j<16?0x80808080:rnd(); r[15]=bits(x*8); r[18]=bits(x*8+256);
            r[19]=bits(3584); r[24]=j<16?0x7fff:0xffffff;
        }
        assert(valid());
        assert(!ordered_strip::world_columns(p.data(),n,s.data(),n/16,3583,3584*(n/16)));
        assert(!ordered_strip::world_columns(p.data(),n,s.data(),n/16,3584,3584*(n/16)-1));
        assert(!ordered_strip::world_columns(p.data(),n,s.data(),n/16+1,3584,3584*(n/16)));
        for(u32 j=0;j<n;++j){
            for(u32 w:{0,1,2,3,4,5,6,7,13,15,16,18,19,24}){
                if(j>=16 && w>=4 && w!=24) continue;
                p[j*28+w]^=1;
                assert(!valid());
                p[j*28+w]^=1;
            }
        }
        for(u32 j=0;j<n/16;++j){
            for(u32 w:{0,1,2,3,4,5,6,7,9,10,11,12,13,14,15,23,24}){
                if(j && w>=12 && w<=15) continue;
                s[j*40+w]^=w==9?256:1;
                assert(!valid());
                s[j*40+w]^=w==9?256:1;
            }
        }
    }
    // Both DTM depth halves and every shifted blend rectangle must have
    // exclusive word ownership. A near match must fall back as a whole.
    for(bool dt:{false,true}) for(u32 n:{20u,24u,28u,dt?64u:32u}){
        const bool depth=n>=32;
        const u32 zb=dt?8192:7168,ns=n==64?2:1,h=depth?(dt?512:896):(dt?640:448);
        const u32 tiles=n*h/8,y0=depth?0:(dt?320:384);
        for(u32 page=0;page<=(depth?0u:8-n/4);++page) for(u32 base:{0u,zb/2}){
            std::vector<u32> p(n*28),s(ns*40);
            auto valid=[&]{return ordered_strip::high_lanes(p.data(),n,s.data(),ns,tiles,tiles);};
            for(u32 j=0;j<ns;++j){
                auto* t=s.data()+j*40;
                t[0]=depth?0x2a32:0x2a3a; t[1]=base+(depth?0:256); t[2]=8; t[3]=2; t[4]=0x3fff;
                t[5]=zb; t[6]=49; t[7]=depth?(base?0x144100:0x148100):0x188200;
                t[10]=511<<16; t[11]=(dt?1023:895)<<16; t[12]=depth?zb+(dt && !j?2048:0):12544;
                t[13]=8; t[14]=depth?50:2; t[15]=0xa09; t[20]=depth?0x8000:dt?0x802d:0x802e;
                t[23]=0xffffff; t[24]=~0u;
            }
            auto bits=[](u32 x){return std::bit_cast<u32>(float(x));};
            for(u32 j=0;j<n;++j){
                auto* r=p.data()+j*28;
                const u32 x=page*64+8+(j%32)*16,y=n==64 && j<32?512:y0;
                r[0]=j/32; r[1]=1; r[2]=x+(y<<16); r[3]=x+7+((y+h-1)<<16);
                r[4]=bits(x); r[5]=bits(y); r[6]=bits(8); r[7]=bits(h);
                r[15]=bits((x-8)*16+8); r[16]=bits(y0*16+8);
                r[18]=bits(x*16+8); r[19]=bits((y0+h)*16+8); r[24]=depth?0:~0u;
            }
            assert(valid());
            assert(!ordered_strip::high_lanes(p.data(),n,s.data(),ns,tiles-1,tiles));
            assert(!ordered_strip::high_lanes(p.data(),n,s.data(),ns,tiles,tiles+1));
            assert(!ordered_strip::high_lanes(p.data(),n,s.data(),ns-1,tiles,tiles));
            for(u32 j=0;j<n;++j) for(u32 w:{0,1,2,3,4,5,6,7,15,16,18,19,24}){
                p[28*j+w]^=1;
                assert(!valid());
                p[28*j+w]^=1;
            }
            for(u32 j=0;j<ns;++j) for(u32 w:{0,1,2,3,4,5,6,7,10,11,12,13,14,15,20,23,24}){
                s[40*j+w]^=1;
                assert(!valid());
                s[40*j+w]^=1;
            }
        }
    }
    // Both feedback formats require a complete decode, with no possible
    // access to raw mip levels. Probe the last admissible buffer offset.
    for(u32 fmt:{0u,0x1bu}) for(u32 mask:{0u,0xff000000u,1u}){
        std::array<u32,40> s{};
        s[0]=fmt?0x2a3a:0x3a3a; s[4]=mask; s[6]=49; s[7]=fmt?0x101300:0x89200;
        s[14]=fmt; s[15]=0x909; s[24]=(12u<<20)-(1u<<18);
        const auto ok=[](const auto& t,u32 mip=0){
            return ordered_strip::feedback_source(t.data(),mip,12u<<20);
        };
        assert(ok(s)==(!mask || (fmt && mask==0xff000000u)));
        assert(!ok(s,0x80000010u) && !ok(s,0x8fe00094u));
        for(u32 i:{0u,3u,6u,7u,14u,15u,24u}){
            auto bad=s;
            ++bad[i];
            assert(!ok(bad));
        }
        for(u32 address:{~0u,1u<<28,12u<<20}){
            s[24]=address;
            assert(!ok(s));
        }
    }
    // The full-screen alias is permitted only with exact coverage and a
    // complete level-zero decode. Probe every column and both page pairs.
    for(u32 h:{448u,512u}) for(u32 fb:{0u,8*h}){
        std::array<u32,80> s{};
        std::array<u32,16> mip{};
        std::array<u32,65*28> p{};
        s[0]=0x2a3a; s[1]=s[12]=fb; s[2]=s[13]=8; s[4]=h==448?0xff000000u:0;
        s[5]=h*16; s[6]=49; s[7]=0x101300; s[10]=511<<16; s[11]=(h-1)<<16;
        s[14]=27; s[15]=0x909; s[23]=0xffffff; s[24]=(12u<<20)-512*512;
        std::copy_n(s.data(),40,s.data()+40);
        s[54]=19; mip[8]=0x80000010;
        const auto bits=[](u32 x){return std::bit_cast<u32>(float(x));};
        for(u32 j=0;j<16;++j){
            u32* r=p.data()+28*j;
            u32 x=j*32;
            r[1]=1; r[2]=x; r[3]=((h-1)<<16)+x+31; r[4]=bits(x);
            r[6]=bits(32); r[7]=bits(h); r[15]=bits(x*16+8); r[16]=bits(8);
            r[18]=bits(x*16+520); r[19]=bits(h*16+8); r[24]=65535;
        }
        for(u32 j=16;j<65;++j) p[j*28]=1;
        const auto valid=[&]{return ordered_strip::overlay_prefix(p.data(),65,s.data(),2,mip.data(),12u<<20);};
        assert(valid());
        assert(!ordered_strip::overlay_prefix(p.data(),64,s.data(),2,mip.data(),12u<<20));
        assert(!ordered_strip::overlay_prefix(p.data(),65,s.data(),2,nullptr,12u<<20));
        for(u32 j=0;j<16;++j) for(u32 w:{0,1,2,3,4,5,6,7,15,16,18,19,24}){
            p[28*j+w]^=1;
            assert(!valid());
            p[28*j+w]^=1;
        }
        for(u32 w:{0,1,2,3,4,5,6,7,10,11,12,13,14,15,16,23,24,41,42,43,45,46,54,56}){
            s[w]^=1;
            assert(!valid());
            s[w]^=1;
        }
        for(auto* word:{&p[64*28],&p[64*28+1],&p[64*28+3],&mip[0],&s[24]}){
            const auto prior=*word;
            *word=~0u;
            assert(!valid());
            *word=prior;
        }
        p[16*28]=0;
        assert(!valid());
    }
    // Same setup set, different order or shape kind: the sprite prefix
    // must not cross a triangle or inadvertently shade a raw CT32 source.
    {
        std::array<u32,80> s{};
        std::array<u32,16> mip{};
        std::array<u32,28*4> p{};
        s[0]=0x3a3a; s[6]=49; s[7]=0x89200; s[15]=0x909; s[24]=0;
        s[40]=0x6b4b; s[46]=49; s[47]=0x5044216; s[54]=19;
        const auto count=[&]{return ordered_strip::modulate_prefix(p.data(),4,s.data(),2,mip.data(),12u<<20);};
        for(unsigned bits=0;bits<256;++bits){
            for(unsigned i=0;i<4;++i){
                p[28*i]=(bits>>i)&1;
                p[28*i+1]=(bits>>(4+i))&1;
            }
            assert(count()==(bits==0x1e?1u:bits==0x3c?2u:bits==0x78?3u:0u));
        }
        p.fill(0);
        p[1]=p[29]=p[56]=p[84]=1;
        assert(count()==2);
        for(auto* word:{&p[1],&p[56],&s[0],&s[47],&mip[0],&mip[8]}){
            *word^=4;
            assert(!count());
            *word^=4;
        }
        s[24]=~0u;
        assert(!count());
        s[24]=0;
        s[47]=0x5044206;
        for(u32 flags:{0x6b43u,0x6b4bu}){
            s[40]=flags;
            assert(!count());
            assert(ordered_strip::modulate_prefix(p.data(),4,s.data(),2,mip.data(),12u<<20,true)==2);
            assert(!ordered_strip::tour_triangles(p.data(),4,s.data(),2,mip.data()));
            std::array<u32,28*129> triangles{};
            const auto plain=[&]{return ordered_strip::tour_triangles(triangles.data(),129,s.data()+40,1,mip.data()+8);};
            assert(plain());
            for(u32 i=0;i<129;++i){
                for(u32 word:{28*i,28*i+1}){
                    triangles[word]=1;
                    assert(!plain());
                    triangles[word]=0;
                }
            }
            for(auto* word:{&s[44],&s[47],&s[54],&mip[8]}){
                *word^=8;
                assert(!plain());
                *word^=8;
            }
        }
    }
    // Sprite16 is legal only for Z-masked, point-sampled, raw DECAL
    // sprites. In particular a bilinear or decoded setup must fall back.
    for(u32 fmt:{2u,0x32u,0xau,0x3au}) for(u32 flags:{0x2a32u,0x2a3au})
        for(u32 eq=0;eq<256;++eq) for(u32 z=0;z<4;++z){
            std::array<u32,40> s{};
            s[0]=flags; s[3]=2; s[4]=0x3fff; s[6]=49; s[7]=(1<<20)|(eq<<12)|(z<<8);
            s[14]=fmt; s[15]=0xa09; s[24]=~0u;
            const bool wanted=(fmt==2 || fmt==0x32) && (flags&8 ? eq==0x88 && z==2 :
                                                      (eq==0x44 || eq==0x48) && z==1);
            assert(ordered_strip::accepts_sprite16(s.data())==wanted);
            if(!wanted) continue;
            for(int bit=0;bit<16;++bit){
                auto bad=s;
                bad[0]^=1u<<bit;
                assert(!ordered_strip::accepts_sprite16(bad.data()));
            }
            for(int index:{3,4,6,7,24}){
                auto bad=s;
                bad[index]^=1u;
                assert(!ordered_strip::accepts_sprite16(bad.data()));
            }
        }
    // Enumerate KEEP, FB_ONLY and disabled ATE independently of the blend
    // switch. A setup can match both predicates; base has priority in a batch.
    for(u32 psm:{1u,19u,20u}) for(u32 mix=0;mix<2;++mix) for(u32 ate=0;ate<2;++ate)
        for(u32 fail=0;fail<4;++fail) for(u32 wrap=0;wrap<16;++wrap)
            for(u32 mip:{0u,0x80000010u,0x8fe00096u}){
                std::array<u32,40> s{};
                s[0]=0x6b03u|(mix<<3)|(ate<<6);
                s[6]=49;
                s[7]=(wrap<<24)|0x44206|(fail<<4);
                s[14]=psm;
                const bool fb=mix && fail==1 && mip!=0x8fe00096;
                const bool keep=ate && !fail && psm!=1 && !mip;
                assert(ordered_strip::accepts_level_zero(s.data(),mip,true,true)==(wrap==5 && (fb || keep)));
                assert(ordered_strip::accepts_level_zero(s.data(),mip,true)==(wrap==5 && fb));
                assert(ordered_strip::accepts_indexed(s.data(),true)==(psm!=1 && !fail && !(mix && ate)));
            }
    for(u32 flags=0;flags<65536;++flags){
        std::array<u32,40> s{};
        s[0]=flags;
        s[6]=49;
        s[7]=0xa1200;
        // Only ZTE and COLCLAMP required. IIP, TCC and MMAG don't change the
        // untextured equation; the blend case additionally requires ZMSK.
        const bool ok=(flags&0x9fd6u)==0xa00 && (!(flags&8) || (flags&32));
        assert(ordered_strip::accepts_solid(s.data())==ok);
    }
    for(u32 eq=0;eq<256;++eq) for(u32 z=0;z<4;++z) for(u32 mask=0;mask<4;++mask){
        std::array<u32,40> s{};
        s[0]=0x4a29;
        s[6]=49;
        s[7]=(z<<8)|(eq<<12)|(mask<<28);
        assert(ordered_strip::accepts_solid(s.data())==
               ((eq==0xa1 || eq==0x29) && (z==1 || z==2) && !mask));
        s[6]=48;
        assert(!ordered_strip::accepts_solid(s.data()));
    }
    // Reconstruct each slot from the planned chunk predecessor alone.
    // Exercise wrapped rings, partial-only runs and the full-load boundary.
    for(unsigned trial=0;trial<600;++trial){
        const unsigned n=1+rnd()%126,slots=128;
        std::vector<u32> rows(n*12);
        unsigned slot=rnd()%slots;
        for(unsigned i=0;i<n;++i){
            auto r=rows.data()+i*12;
            r[0]=slot;
            r[1]=slot=(slot+1)%slots;
            r[2]=rnd()%16384;
            r[6]=(trial%3 && rnd()%4==0);
            r[10]=(r[6]?256u:16u)<<16;
        }
        assert(ordered_strip::plan_prefix(rows.data(),n,slots));
        for(unsigned width:{1u,8u}){
            u32 serial[512],chunk[512];
            for(unsigned k=0;k<512;++k) serial[k]=0xff000000u+k;
            for(unsigned i=0;i<n;++i){
                auto r=rows.data()+i*12;
                for(unsigned k=0;k<512;++k){
                    if(i%width==0) chunk[k]=k>=256 || r[11]==~0u ? 0xff000000u+k : r[11]*256+k;
                    if(k<(r[10]>>16)) serial[k]=r[2]*256+k;
                    if(k<16 || (r[6] && k<256)) chunk[k]=r[2]*256+k;
                    assert(serial[k]==chunk[k]);
                }
            }
        }
        for(unsigned j:{0,1,2,3,4,6,10}){
            auto bad=rows;
            bad[12*(rnd()%n)+j]^=j==2?16384u:1u;
            assert(!ordered_strip::plan_prefix(bad.data(),n,slots));
        }
    }
    for(u32 format=0;format<64;++format){
        std::array<u32,40> first{};
        for(auto& k:first) k=rnd();
        first[14]=format;
        auto second=first;
        ++second[22];
        assert(ordered_strip::same_direct(first.data(),second.data())==(format<=1));
        for(int k:{0,12,13,14,15,16,17,20}){
            auto other=second;
            other[k]^=k?1u:32768u;
            assert(!ordered_strip::same_direct(first.data(),other.data()));
        }
    }
    // Test the footprint against the actual wrap operation, including
    // negative coordinates and regions extending past the nominal image.
    assert(!ordered_strip::bounded_axis(3,6,(128u<<16)|63u));
    assert(!ordered_strip::bounded_axis(2,7,(80u<<16)|88u));
    assert(ordered_strip::bounded_axis(3,8,(128u<<16)|63u));
    for(unsigned t=0;t<20000;++t){
        unsigned lo=rnd()%1024,hi=rnd()%1024,shift=rnd()%11;
        if(!ordered_strip::bounded_axis(3,shift,(hi<<16)|lo)) continue;
        for(unsigned n=0;n<=6;++n){
            const unsigned last=std::max(((1u<<shift)-1)>>n,hi>>n);
            for(int x=-1024;x<1024;x+=13)
                assert(((unsigned(x)&(lo>>n))|(hi>>n))<=last);
        }
    }
    // Independent floating point oracle for one-pixel and thin triangles.
    unsigned empty=0,kept=0;
    for(unsigned t=0;t<100000;++t){
        State s{};
        s.ctx[0].scissor=0x0007000000070000ull;
        s.ctx[0].xyoffset=(u64(30000+rnd()%16)<<32)|(30000+rnd()%16);
        Clip box(s);
        Vertex v[3]{};
        for(auto& p:v){p.x=29998+rnd()%96;p.y=29998+rnd()%96;}
        if(!visible(v,s.ctx[0]))continue;
        if(!box.no_samples(v)){++kept;continue;}
        ++empty;
        for(int y=0;y<8;y++)for(int x=0;x<8;x++){
            float a[3],b[3];
            for(int i=0;i<3;i++){
                a[i]=(int(v[i].x)-box.ox)/16.f-x;
                b[i]=(int(v[i].y)-box.oy)/16.f-y;
            }
            if(std::max({a[0],a[1],a[2]})<=0 || std::max({b[0],b[1],b[2]})<=0 ||
               std::min({a[0],a[1],a[2]})>0 || std::min({b[0],b[1],b[2]})>0)continue;
            bool pos=false,neg=false;
            for(int i=0;i<3;i++){
                int j=(i+1)%3;
                float d=a[i]*b[j]-b[i]*a[j];
                pos|=d>0; neg|=d<0;
            }
            assert(pos && neg);
        }
    }
    assert(empty && kept);
    assert(accepts(9,0xdead512,3,0,0x5c,0));
    assert(!accepts(10,0x512,3,0,4,0));
    assert(!accepts(9,0x412,3,0,4,0));
    assert(!accepts(9,0x512,3,1,4,0));
    assert(!accepts(9,0x512,3,0,4,1));
    assert(!accepts(9,0x512,3,0,3,0));
    unsigned seen=0, culled=0;
    for(int trial=0;trial<12000;trial++){
        State s{};
        auto rand64=[&](){u64 hi=rnd(); return (hi<<32)|rnd();};
        s.uv=rand64();s.fog=rand64();s.prim=(rnd()&~7u)|4u;
        s.prmode=rnd();s.prmodecont=rnd()&1;
        for(auto& c:s.ctx){c.scissor=rand64();c.xyoffset=rand64();}
        auto& ctx=s.ctx[s.prmodecont?(s.prim>>9)&1:(s.prmode>>9)&1];
        if(trial%3==0){ctx.scissor=0x07ff000007ff0000ull;ctx.xyoffset=0;}
        unsigned n=3+trial%254;
        if(trial==0)n=32767;
        std::vector<Word> words(n*3);
        for(auto& word:words)for(auto& x:word.v)x=rnd();
        std::vector<Vertex> input(n), expected;
        unsigned active=0, adc=0;
        for(unsigned j=0;j<n;++j){
            auto& w=words[3*j];auto& r=words[3*j+1];auto& p=words[3*j+2];
            if(trial%5==1)p.v[0]=j%16+1;
            if(trial%7==2)p.v[3]|=32768;
            Vertex& v=input[j];
            v.x=p.v[0]&65535;v.y=p.v[1]&65535;v.z=p.v[2];v.f=s.fog>>56;
            v.r=r.v[0];v.g=r.v[1];v.b=r.v[2];v.a=r.v[3];
            v.u=s.uv&16383;v.v=(s.uv>>16)&16383;
            std::memcpy(&v.s,w.v,4);std::memcpy(&v.t,w.v+1,4);std::memcpy(&v.q,w.v+2,4);
            if(p.v[3]&32768){++adc;continue;}
            if(j<2)continue;
            if(!active || visible(&v-2,ctx))expected.insert(expected.end(),&v-2,&v+1);
            ++active;
        }
        unsigned ix=0;
        auto indexed=s;
        auto stats=execute<Vertex>(s,(const std::uint8_t*)words.data(),n,[&](const Vertex* v){
            for(int i=0;i<3;i++){assert(ix<expected.size());assert(equal(expected[ix],v[i]));++ix;}
        });
        assert(stats.shapes==active && stats.adc==adc && stats.vertices==n);
        assert(ix==expected.size() && ix/3+stats.rejected==active);
        const auto& tail=input.back();
        assert(s.count==2 && equal(s.queue[0],input[n-2]) && equal(s.queue[1],tail) && equal(s.queue[2],tail));
        assert(same(s.q,tail.q) && !std::memcmp(&s.st,words[3*n-3].v,8));
        assert(unsigned(s.rgbaq)==(unsigned(tail.r)|unsigned(tail.g)<<8|unsigned(tail.b)<<16|unsigned(tail.a)<<24));
        assert(s.rgbaq>>32==words[3*n-3].v[2]);
        if(n<=256){
            unsigned cursor=0,calls=0;
            ordered_strip::totals={};
            ordered_strip::issue<Vertex>(indexed,(const std::uint8_t*)words.data(),n,
                    [&](const Vertex* mesh,const std::uint8_t* indices,unsigned count){
                ++calls;
                for(unsigned j=0;j<count;++j){
                    assert(!j || indices[j]>indices[j-1]);
                    assert(indices[j]+2<n);
                    for(int i=0;i<3;i++){
                        assert(cursor<expected.size());
                        assert(equal(mesh[indices[j]+i],expected[cursor++]));
                    }
                }
            });
            assert(cursor==expected.size() && calls==unsigned(active!=0));
            const auto& t=ordered_strip::totals;
            assert(t.adc==adc && t.kicks==active && t.culled==stats.rejected);
            assert(indexed.count==2 && indexed.st==s.st && indexed.rgbaq==s.rgbaq && same(indexed.q,s.q));
            for(int i=0;i<3;++i)assert(equal(indexed.queue[i],s.queue[i]));
        }
        seen+=ix/3;culled+=stats.rejected;
    }
    assert(seen && culled);
}
