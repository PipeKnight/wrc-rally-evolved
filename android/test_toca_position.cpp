// Use the original corpus, tables and ordered kick image check. Mutate
// only matrix input columns, never the address or loop control registers.
#include "vu_case.hpp"
#include "toca_matrix.hpp"

using namespace ps2::vuops;
using Column=std::array<v4u,5>;

static bool fits(U x){
    const U mag=x&0x7fffffffu;
    return !mag || ((mag>>23)>=76 && (mag>>23)<178);
}

// The programs pass shadowed columns, unlike the raw input matrix test.
// In particular non-DAZ shadowing has already flushed tiny operands.
static void check_steps(Column raw){
    ps2::Reg128 r[5];
    for(unsigned j=0;j<5;++j) vstore(r[j],raw[j]);
    const auto a=vshadow(r[0]),b=vshadow(r[1]),c=vshadow(r[2]),d=vshadow(r[3]),v=vshadow(r[4]);
    const toca_matrix::Matrix m(a,b,c,d);
    bool bounded=true;
    for(auto x:{a,b,c,d}) for(unsigned i=0;i<4;++i) bounded&=fits(x[i]);
    for(unsigned i=0;i<3;++i) bounded&=fits(v[i]);
    auto invalid=toca_matrix::outside(v);
    invalid[3]=0;
    check((__builtin_reduce_or(m.bad|invalid)==0)==bounded,"wrong matrix guard");
    const auto x=vmuld(a,vsplat(v[0]));
    const auto xy=vmaddd(x,b,vsplat(v[1]));
    const auto xyz=vmaddd(xy,c,vsplat(v[2]));
    const auto final=vaddd(xyz,(v4u)((v4f)d*(v4f)vsplat(0x3f800000u)));
    const auto out=m.apply(v);
    check(!__builtin_reduce_or((x^out.x)|(xy^out.xy)|(xyz^out.xyz)|(final^out.position)),
          "changed partial sum or position");
}

static void arithmetic(){
    VuDaz daz;
    constexpr U low=76u<<23,high=(178u<<23)-1,sign=0x80000000u;
    const Column edge={vsplat(low+1),vsplat(low|sign),vsplat(0),vsplat(sign),v4u{low,low,high,~0u}};
    for(U e=0;e<256;++e) for(U s:{0u,sign}) for(U m:{0u,1u,0x400000u,0x7fffffu})
        for(unsigned j=0;j<20;++j){
            auto a=edge;
            a[j/4][j%4]=s|(e<<23)|m;
            check_steps(a);
        }
    U seed=0x5ca1e;
    for(unsigned n=0;n<200000;++n){
        Column a;
        for(auto& col:a) for(unsigned j=0;j<4;++j){
            seed=1664525u*seed+1013904223u;
            col[j]=n%2 ? seed : (seed&0x807fffffu)|((76u+(seed>>16)%102)<<23);
        }
        check_steps(a);
    }
}

int main(){
    arithmetic();
    register_mobile_vu();
    arm=1;
    register_leaf_vu();
    std::map<Key,Target> selected;
    for(auto t:targets)
        check(selected.emplace(t.key,t).second && tables[0].at(t.key).unit==1,"selected key");
    for(auto [k,p]:tables[0]){
        auto q=tables[1].at(k);
        check(p.unit==q.unit && (p.function!=q.function)==selected.contains(k),"wrong dispatch");
    }
    U h[8];
    check(std::fread(h,sizeof h,1,stdin)==1 && h[0]==0x31435556 && h[1]==sizeof(Case) &&
          h[2]==2048 && h[3]==(dtm?30:46) && h[4]==(dtm?8700:5500) &&
          h[5]==(dtm?9700:6200) && h[6]==(dtm?4716088:3754796) && !h[7],"header");
    U count=0;
    Key kicks=0,multiple=0;
    std::map<Key,U> seen;
    for(U i=0;i<h[2]+h[3];++i){
        Case c;
        check(std::fread(&c,sizeof c,1,stdin)==1,"truncated case");
        if(!selected.contains(c.key)) continue;
        const auto t=selected.at(c.key);
        check(c.entry==t.pc && c.top<1024 && c.size==sizeof c.r && c.r.vf[0].w[3]==ps2::fp::kOne &&
              c.field>=h[4] && c.field<h[5] && c.efu==t.efu,"case header");
        ++count;
        const U slot=seen[c.key]++;
        const Key prior=trace.kicks,prior_multi=trace.multiple;
        compare(c);
        for(U status:{0u,0x30u,0xc0u,0xfffu}){
            Case v=c;
            v.r.status=status;
            v.r.clip=0x5a5a5au;
            v.r.q=(status&0xc0u)?0x80000000u:0xffffffffu;
            compare(v);
        }
        Case nonunit=c;
        nonunit.r.vf[0].w[3]=0x40000000u;
        compare(nonunit);
        kicks+=trace.kicks-prior;
        multiple+=trace.multiple-prior_multi;
        U n=0;
        for(U bits:{0x80000000u,1u,0xa5ffffffu,0x26000000u,0x58ffffffu,0xd9000000u,0x7f800000u,0xffffffffu}){
            Case v=c;
            v.r.vf[high_column(c.key)-((slot+n)&3)].w[(slot/4+n)&3]=bits;
            v.r.status=n&1 ? 0u : 0xfffu;
            compare(v);
            ++n;
        }
    }
    for(auto t:targets) check(seen[t.key]==t.count,"missing program cases");
    check(std::getc(stdin)==EOF && kicks==(dtm?10860:10463) && multiple==(dtm?60:81),"base corpus");
    std::printf("position steps=240960 cases=%u variants=%u kicks=%llu multiple=%llu\n",
                count,13*count,trace.kicks,trace.multiple);
    toca_leaf_report(true);
}
