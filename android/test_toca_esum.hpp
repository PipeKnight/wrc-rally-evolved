// Standalone ESUM arithmetic and packet tests. The builder supplies the
// pinned single-kick reference harness and both registration functions.
#include "toca_esum.hpp"

static void sums(){
    U seed=0x3547ad93u;
    auto word=[&](){ seed=seed*1664525u+1013904223u; return seed; };
    auto test=[](U x,U y,U z,U w){
        ps2::Vu0Regs r{};
        auto& v=r.vf[2];
        v.w[0]=x; v.w[1]=y; v.w[2]=z; v.w[3]=w;
        check(toca_esum::plus(x,y)==ps2::fp::add(x,y),"one-guard-bit add");
        ps2::vuops::efu(r,0x76,2,3);
        check(toca_esum::sum(v)==r.p,"P result");
    };
    for(U a=0;a<256;++a) for(U b=0;b<256;++b) for(U j=0;j<16;++j){
        const U m[]={0,1,0x7fffff,word()&0x7fffff};
        const U x=(a<<23)|m[j>>2]|((j&1)<<31);
        const U y=(b<<23)|m[(j>>2)^(j&3)]|((j&2)<<30);
        test(x,y,0,word());
        test(x,y,word(),word());
    }
    for(U z:{0u,1u,0x80000000u,0x807fffffu})
        for(U w:{0u,0x80000000u,0x7fffffffu,0xffffffffu}){
            test(0x80000000u,0x80000000u,z,w);
            test(0x80800001u,0x00800000u,z,w);
            test(0xffffffffu,0x7fffffffu,z,w);
        }
}

int main(){
    register_mobile_vu();
    arm=1;
    register_leaf_vu();
    check(table[0].size()==ESUM_PROGRAMS && table[1].size()==ESUM_PROGRAMS && table[0].count(ESUM_KEY),"table");
    for(auto [k,f]:table[0]) check((f!=table[1].at(k))==(k==ESUM_KEY),"unrelated program");
    sums();
    U h[8];
    check(std::fread(h,sizeof h,1,stdin)==1 && h[0]==0x31435556 && h[1]==sizeof(Case) &&
          h[2]==2048 && h[3]==46 && h[4]==5500 && h[5]==6200 && !h[7],"header");
    U count=0,variants=0;
    for(U i=0;i<h[2]+h[3];++i){
        Case c;
        check(std::fread(&c,sizeof c,1,stdin)==1,"truncated case");
        if(c.key!=ESUM_KEY) continue;
        check(c.entry==0x2410u && (c.top==166 || c.top==171) && c.itop==0 && c.efu==1 &&
              c.field>=h[4] && c.field<h[5] && c.size==sizeof c.r && c.r.vf[0].w[3]==ps2::fp::kOne,"case header");
        compare(c);
        ++count;
        for(U n:{0u,1u,2u,3u,4u,5u,12u,127u,0xffffu}){
            Case v=c;
            v.r.status=(n&1)?0u:0xfffu;
            v.r.clip=0x5a5a5au;
            v.r.p=0x81818181u;
            v.r.q=0x80808080u;
            U args[]={n&1?1021u:1022u,1022u,n&2?1023u:1020u,n};
            std::memcpy(v.mem.data()+16*v.top,args,sizeof args);
            compare(v);
            ++variants;
        }
        for(U bits:{0u,1u,0x80000000u,0x807fffffu,0x00800000u,0x7f7fffffu,0x7f800000u,0xffffffffu}){
            Case v=c;
            v.r.status=variants&1?0u:0xfffu;
            v.r.vf[27].w[count&3]=bits;
            v.r.vf[0].w[2]=bits;
            compare(v);
            ++variants;
        }
        Case v=c;
        v.r.vf[0].w[3]=0x40000000u;
        compare(v);
        v=c;
        v.entry+=8;
        compare(v);
        v=c;
        v.efu=0;
        compare(v);
    }
    check(count==334 && variants==17*count && std::getc(stdin)==EOF,"coverage");
    std::printf("esum sums=2097200 cases=%u variants=%u fallback=%u\n",count,variants,3*count);
    toca_leaf_report(true);
}
