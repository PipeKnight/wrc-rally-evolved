// Compare all four steps, including the two partial sums which can
// contribute sticky flags even if the final vertex looks identical.
#define TOCA_MATRIX_COUNT
#include "toca_matrix.hpp"
#include <array>
#include <cstdio>
#include <cstdlib>

namespace {
using namespace ps2::vuops;
using U=std::uint32_t;
using Inputs=std::array<v4u,5>;

void check(const Inputs& values){
    bool bounded=true;
    ps2::Reg128 regs[5];
    for(unsigned j=0;j<5;++j){
        vstore(regs[j],values[j]);
        for(unsigned lane=0;lane<(j==4?3u:4u);++lane){
            const auto abs=values[j][lane]&0x7fffffffu;
            const auto exponent=abs>>23;
            if(abs && (exponent<76 || exponent>=178)) bounded=false;
        }
    }
    const auto v=vshadow(regs[4]);
    const auto x=vmuld(vshadow(regs[0]),vsplat(v[0]));
    const auto xy=vmaddd(x,vshadow(regs[1]),vsplat(v[1]));
    const auto xyz=vmaddd(xy,vshadow(regs[2]),vsplat(v[2]));
    const auto out=vaddd(xyz,(v4u)((v4f)vshadow(regs[3])*(v4f)vsplat(0x3f800000u)));
    const auto before=toca_matrix::fast;
    const auto result=toca_matrix::Matrix(values[0],values[1],values[2],values[3]).apply(values[4]);
    if(toca_matrix::fast-before!=unsigned(bounded) ||
       __builtin_reduce_or((x^result.x)|(xy^result.xy)|(xyz^result.xyz)|(out^result.position))){
        std::fprintf(stderr,"position or range mismatch after %llu transforms\n",
                     (unsigned long long)(toca_matrix::fast+toca_matrix::slow));
        std::abort();
    }
}
}

int main(){
    VuDaz daz;
    constexpr U lo=76u<<23,hi=(178u<<23)-1,sign=0x80000000u;
    const Inputs edge={vsplat(lo+1),vsplat(lo|sign),vsplat(0),vsplat(sign),v4u{lo,lo,hi,0x7fffffffu}};
    check(edge);
    for(U e=0;e<256;++e) for(U s:{0u,sign}) for(U m:{0u,1u,0x400000u,0x7fffffu})
        for(unsigned j=0;j<20;++j){
            auto a=edge;
            a[j/4][j%4]=s|(e<<23)|m;
            check(a);
        }
    U seed=0x345ebf12u;
    for(int n=0;n<200000;++n){
        Inputs a;
        for(auto& col:a) for(int j=0;j<4;++j){
            seed=1664525u*seed+1013904223u;
            col[j]=n%2 ? seed : (seed&0x807fffffu)|((76u+(seed>>16)%102)<<23);
        }
        check(a);
    }
    if(toca_matrix::fast<100000 || toca_matrix::slow<90000) return 1;
    std::printf("position fast=%llu original=%llu\n",(unsigned long long)toca_matrix::fast,
                (unsigned long long)toca_matrix::slow);
}
