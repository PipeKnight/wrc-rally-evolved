#include "mobile_decode.hpp"
#include <cassert>
#include <random>
#include <vector>
#include <array>
using U=std::uint32_t;
struct Assignment { U setup,offset; };
int main(){
    std::mt19937 rnd(0x52983);
    mobile_decode::Index index;
    for(U count:{512,16,128,3,111,2500,0,1,16,8,2,8192,31}){
        index.reset(count);
        std::vector<Assignment> assigned;
        constexpr U stride=32;
        std::vector<U> all(count*stride);
        for(U i=0;i<count;++i){
            U* w=all.data()+i*stride;
            for(U k=0;k<stride;++k)w[k]=rnd();
            if(i%4==3){
                const U* old=all.data()+(rnd()%i)*stride;
                for(int k:{12,13,14,15,16,17,20,22})w[k]=old[k];
                w[0]=(w[0]&~32768u)|(old[0]&32768u);
                if(i%8==7)w[0]^=32768;
            }
            U expected=~0u;
            for(const auto& d:assigned){
                const U* o=all.data()+d.setup*stride;
                bool same=(o[0]&32768)==(w[0]&32768);
                for(int k:{12,13,14,15,16,17,20,22}) same=same && (o[k]==w[k]);
                if(same){expected=d.setup;break;}
            }
            U slot=0;
            auto got=index.find(all.data(),stride,w,assigned,slot);
            assert(got==expected);
            if(got!=~0u){w[24]=all[got*stride+24];continue;}
            if((rnd()&7u)==0)continue;
            w[24]=rnd();
            assigned.push_back({i,w[24]});
            index.insert(slot,i);
        }
    }
}
