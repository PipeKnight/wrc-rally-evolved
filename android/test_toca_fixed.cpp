// Compare all four lanes before the generated write mask. No host FP
// rounding is involved in the independent integer reference.
#include "vu_case.hpp"
#include "toca_fixed.hpp"

static U integer(U x,unsigned fraction){
    const unsigned exponent=(x>>23)&255;
    if(exponent+fraction<127) return 0;
    const unsigned shift=exponent+fraction-127;
    if(shift>=31) return x>>31?0x80000000u:0x7fffffffu;
    const U significand=(x&0x7fffff)|0x800000;
    const U magnitude=shift>=23?significand<<(shift-23):significand>>(23-shift);
    return x>>31?0u-magnitude:magnitude;
}

using namespace ps2::vuops;
template<unsigned F>
[[gnu::noinline]] static v4u output(v4u x){ return toca_fixed::convert<F>(x); }
template<unsigned F>
[[gnu::noinline]] static v4u reference(v4u x){ return vftoi_generic(x,F); }
template<unsigned F>
static void check_vector(v4u x){
    const auto value=output<F>(x);
    const auto ref=reference<F>(x);
    check(!std::memcmp(&value,&ref,16),"stock conversion");
    for(unsigned i=0;i<4;++i) check(value[i]==integer(x[i],F),"integer conversion");
}

static void vectors(){
    constexpr U mantissas[]={0,1,2,7,0x100,0x1fffff,0x3fffff,0x400000,0x400001,0x7ffffd,0x7ffffe,0x7fffff};
    for(U e=0;e<256;++e) for(U m:mantissas){
        const U x=(e<<23)|m;
        const v4u v={x,x|0x80000000u,~x,~x&0x7fffffffu};
        check_vector<0>(v);
        check_vector<4>(v);
    }
    U seed=0x4510ff0u;
    for(U i=0;i<65536;++i){
        v4u x;
        for(unsigned j=0;j<4;++j) x[j]=(seed=seed*1664525u+1013904223u);
        check_vector<0>(x);
        check_vector<4>(x);
    }
#ifdef TOCA_FIXED_SWEEP
    for(Key i=0;i<(Key{1}<<32);i+=4){
        const v4u x={U(i),U(i+1),U(i+2),U(i+3)};
        const auto a=output<0>(x),b=output<4>(x);
        const auto c=reference<0>(x),d=reference<4>(x);
        check(!std::memcmp(&a,&c,16) && !std::memcmp(&b,&d,16),"exhaustive conversion");
    }
    std::puts("fixed sweep=4294967296 fractions=0,4");
#endif
    std::puts("fixed lanes=274432 fractions=0,4");
}

// The build supplies the same VUC1 loop, raw status variants, timed EFU,
// dispatch coverage, multi-kick and exit checks as the cleanup differential.
#include "vu_main.hpp"
