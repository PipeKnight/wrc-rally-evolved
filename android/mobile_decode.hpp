#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <vector>

// One render worker. Setup IDs are valid for one batch only. Never cache texels,
// palette data, a pointer into g_batch, or a previous batch's slot.
namespace mobile_decode {
struct Index {
    using U=std::uint32_t;
    static constexpr int keys[]={12,13,14,15,16,17,20,22};
    static constexpr U empty=~U(0);
    std::vector<U> slots;
    static U bucket(const U* w) {
        U x=w[0]&32768u;
        for(int i:keys) x=(x^w[i])*16777619u;
        x^=x>>16; x*=0x85ebca6bu;
        return x^(x>>13);
    }
    static bool equal(const U* a,const U* b) {
        if((a[0]^b[0])&32768u)return false;
        for(int i:keys)if(a[i]!=b[i])return false;
        return true;
    }
    void reset(std::size_t n) {
        std::size_t cap=0;
        if(n>=16 && n<=(1u<<20)) {
            cap=32;
            while(cap<n*2)cap*=2;
        }
        slots.assign(cap,empty);
    }
    // Return the setup index or empty. Only a successful assignment enters
    // the table, so failed/uncacheable decodes may be tried again.
    template<class Assignments>
    U find(const U* setup,U stride,const U* w,const Assignments& assigned,U& slot) const {
        if(slots.empty()) {
            for(const auto& d:assigned) if(equal(setup+d.setup*stride,w))return d.setup;
            return empty;
        }
        const U mask=U(slots.size()-1);
        slot=bucket(w)&mask;
        for(;;slot=(slot+1)&mask) {
            U i=slots[slot];
            if(i==empty || equal(setup+i*stride,w))return i;
        }
    }
    void insert(U slot,U setup) { if(!slots.empty())slots[slot]=setup; }
};
}