// Check the real rings, including worker routing outside the serial interval.
#include "gs/queue.hpp"
#include "toca_role.hpp"
#include <array>
#include <cassert>
#include <csignal>
#include <cstdlib>
#include <cstring>
#include <thread>

using namespace ps2::gs::queue;

int main(int argc,char** argv){
    assert(argc==2);
    int test=std::atoi(argv[1]);
    if(test) std::signal(SIGABRT,[](int){ std::_Exit(77); });
    render().start(4096);
    if(test==1) vu().start(4096);
    if(test==2) role()=Role::Render;
    for(bool enabled:{true,false}){
        serial_role::begin(enabled);
        if(test==3) vu().start(4096);
        if(test==4) serial_role::begin(true);
        assert(&outbox()==&render() && !vu_active());
        std::array<unsigned,4> buf{39,11,45,17};
        auto send=[&](unsigned path){ post(kGif,path,1,buf.data(),16); };
        send(1);
        if(test==5) serial_role::finish();
        send(2);
        send(3);
        send(1|256);
        post(kGif,1,1,nullptr,0);
        post(kVblank,0,0,nullptr,0);
        std::thread consumer([&]{
            role()=Role::Render;
            assert(&outbox()==&render());
            Header h{};
            const std::uint8_t* payload;
            for(unsigned id=0;id<6;id++){
                assert(render().peek(h,payload));
                assert(h.type==(id==5?kVblank:kGif));
                if(id<4) assert(h.bytes==16 && h.arg0==(id==3?257:id+1) && !std::memcmp(buf.data(),payload,16));
                else assert(h.bytes==0);
                render().pop(h);
            }
        });
        consumer.join();
        assert(role()==Role::Emulation && serial_role::gifs==3u*enabled);
        serial_role::finish();
        assert(!serial_role::enabled);
    }
    vu().start(4096);
    assert(vu_active() && &outbox()==&vu());
    std::thread worker([]{
        role()=Role::Vu;
        assert(&outbox()==&render());
    });
    worker.join();
    assert(role()==Role::Emulation && &outbox()==&vu());
}
