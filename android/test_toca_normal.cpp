// The build supplies the same VUC1 table and kick comparison as the
// reciprocal experiment, but checks a different set of vector operations.
#include "vu_case.hpp"
#include "mask.hpp"

using namespace ps2::vuops;
static void same(v4u x,v4u y){
    check(!std::memcmp(&x,&y,sizeof x),"different lane bits");
}

// Keep the stock path separate from the candidate even in the exhaustive
// sweep. The generic reference uses a floating-point magnitude comparison.
[[gnu::noinline]] static v4u reference(v4u x){ return vfix_generic(x); }
[[gnu::noinline]] static v4u candidate(v4u x){ return toca_normal::clean(x); }

static void vectors(){
    constexpr U edge[]={0,1,0x400000,0x7fffff,0x800000,0x800001,0x80800000,0x80000000,
                        0x80000001,0x807fffff,0x3f7fffff,0x3f800000,0xbf800000,0x3f800001,
                        0x7f7fffff,0x7f800000,0x7f800001,0x7fffffff,0xff7fffff,0xff800000,
                        0xff800001,0xffffffff,0x00800002,0x7f000000};
    auto arithmetic=[](v4u a,v4u b,v4u c){
        for(auto raw:{a,b,c}) same(candidate(raw),reference(raw));
        a=reference(a); b=reference(b); c=reference(c);
        same(toca_normal::plus(a,b),vaddn(a,b));
        same(toca_normal::minus(a,b),vsubn(a,b));
        same(toca_normal::product(a,b),vmuln(a,b));
        same(toca_normal::madd(c,a,b),vmaddn(c,a,b));
        same(toca_normal::msub(c,a,b),vmsubn(c,a,b));
    };
    for(auto x:edge) for(auto y:edge) for(auto z:edge)
        arithmetic(v4u{x,y,z,x^0x80000000u},v4u{y,z,x,y},v4u{z,x,y,z});
    U seed=0x5ca1e;
    auto next=[&](){seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;return seed;};
    for(U i=0;i<262144;++i){
        v4u x={next(),next(),next(),next()};
        v4u y={next(),next(),next(),next()};
        v4u z={next(),next(),next(),next()};
        arithmetic(x,y,z);
    }
#ifdef TOCA_NORMAL_SWEEP
    for(Key i=0;i<(Key{1}<<32);i+=4){
        const v4u x={U(i),U(i+1),U(i+2),U(i+3)};
        same(candidate(x),reference(x));
    }
    std::puts("normal sweep=4294967296");
#endif
}

int main(){
    vectors();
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
    std::map<Key,U> seen;
    for(U i=0;i<h[2]+h[3];++i){
        Case c;
        check(std::fread(&c,sizeof c,1,stdin)==1,"truncated case");
        if(!selected.contains(c.key)) continue;
        const auto t=selected.at(c.key);
        check(c.entry==t.pc && c.top<1024 && c.size==sizeof c.r && c.r.vf[0].w[3]==ps2::fp::kOne &&
              c.field>=h[4] && c.field<h[5] && c.efu==t.efu,"case header");
        ++count;
        ++seen[c.key];
        compare(c);
        for(U status:{0u,0x30u,0xc0u,0xfffu}){
            Case v=c;
            v.r.status=status;
            v.r.clip=0x5a5a5au;
            v.r.q=(status&0xc0u)?0x80000000u:0xffffffffu;
            compare(v);
        }
        c.r.vf[0].w[3]=0x40000000u;
        compare(c);
    }
    for(auto t:targets) check(seen[t.key]==t.count,"missing program cases");
    check(std::getc(stdin)==EOF && trace.multiple,"incomplete corpus");
    std::printf("normal vectors=275968 cases=%u variants=%u kicks=%llu multiple=%llu\n",
                count,5*count,trace.kicks,trace.multiple);
    toca_leaf_report(true);
}
