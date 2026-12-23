// Exercise the address filtering without installing a signal handler.
#include "toca_origins.hpp"
#include <cassert>
#include <initializer_list>

int main(){
    using namespace toca_origins;
    assert(before.take() && after.take());
    const Address fn=reinterpret_cast<Address>(&library);
    assert(before.find(fn) && after.find(fn));
    assert(!std::strcmp(library(fn),"-"));
    assert(!std::strcmp(known("private-text",exports),"-"));
    Outside x;
    for(auto lr:{0x1100,0x1101,0x1104,0x1200,0x1204}){
        x.capture(0x2200,lr,0x1000,0x100,0x200);
        assert(x.link.load()==(lr==0x1104?0x100u:lr==0x1200?0x1fcu:0u));
    }
    before.n=after.n=1;
    before.data[0]={100,108,"libc.so"};
    after.data[0]=before.data[0];
    assert(!std::strcmp(library(104),"libc.so") && !std::strcmp(library(108),"-"));
    after.data[0].end=109;
    assert(!std::strcmp(library(104),"-"));
    after.data[0]=before.data[0];
    after.n=2;
    after.data[1]=after.data[0];
    assert(!std::strcmp(library(104),"-"));
    x.capture(0x2200,0x1104,0x1000,0x100,0x200);
    assert(emit(x,1,77));
}
