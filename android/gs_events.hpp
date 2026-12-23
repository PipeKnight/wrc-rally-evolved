// Private ARM64 probe. Side effects on the guest timeline join the same
// ordered stream as GIF messages, including when a VU worker forwards them.
#pragma once
#include "gs/queue.hpp"
#include "ps2/system.hpp"
#include <atomic>
#include <cstdint>
#include <string>

namespace gs_probe {
using I=std::uint32_t;
using U=std::uint64_t;
using Byte=std::uint8_t;
enum : I { Read=32, Write, Signal, Finish, FifoRequest, FifoResponse, GifStatus };
struct Event { U tick,value; };
inline std::atomic<bool> recording{false};
inline bool replaying=false;
inline int replay_core=-1;
inline I cbp0=~0u,cbp1=~0u;
inline void event(I kind,I address,U value){
    if(!recording) return;
    Event e{ps2::now(),value};
    ps2::gs::queue::post(static_cast<ps2::gs::queue::Type>(kind),address,
                         ps2::frames_run(),&e,sizeof e);
}
void configure(const std::string&,I,I);
void boundary(I);
void packet(const ps2::gs::queue::Header&,const Byte*);
void picture(I);
bool complete();
bool replay(const std::string&,bool,int);
}
