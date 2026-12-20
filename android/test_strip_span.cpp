// Compile against each pinned engine's own Vertex, Context and State types.
#include "gs/gs.hpp"
#include "strip_span.hpp"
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
        unsigned n=3+trial%141;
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
        seen+=ix/3;culled+=stats.rejected;
    }
    assert(seen && culled);
}
