// Compare the runtime entry points and the generated EE shortcuts with
// observable slow reads/writes. A duplicated MMIO access is a failure.
#include "toca_ram.hpp"
#include <array>
#include <cassert>

namespace ps2 {
alignas(64) std::uint8_t g_ram[kRamSize+64],g_spr[kScratchpadSize];
bool g_watch_on;
std::uint32_t g_watch_base,g_watch_end;
struct Events {
    unsigned reads,writes,watched,addr,width,value;
    std::array<unsigned char,16> io;
    bool operator==(const Events&) const = default;
};
static Events events;
void watch_hit(std::uint32_t a,std::uint32_t v,const char* via){
    assert(!std::strcmp(via,"store"));
    ++events.watched;
    events.addr=a;
    events.value=v;
}
template<class T> void slow_write(std::uint32_t a,const T& v){
    ++events.writes;
    events.width=sizeof v;
    events.addr=a;
    std::memcpy(events.io.data(),&v,sizeof v);
}
template<class T> T slow_read(std::uint32_t a){
    ++events.reads;
    events.width=sizeof(T);
    events.addr=a;
    return load<T>(events.io.data());
}
#define SCALAR(bits) \
    std::uint##bits##_t slow_ld##bits(std::uint32_t a){return slow_read<std::uint##bits##_t>(a);} \
    void slow_st##bits(std::uint32_t a,std::uint##bits##_t v){slow_write(a,v);}
SCALAR(8)
SCALAR(16)
SCALAR(32)
SCALAR(64)
#undef SCALAR
void slow_ld128(std::uint32_t a,Reg128& v){v=slow_read<Reg128>(a);}
void slow_st128(std::uint32_t a,const Reg128& v){slow_write(a,v);}
// Actual runtime watch, scratchpad and st*_other definitions.
#include "store_paths.hpp"
}

template<class T,auto Read,auto Write>
static auto trial(unsigned a,bool watch){
    using namespace ps2;
    events={};
    g_watch_on=watch;
    g_watch_base=0;
    g_watch_end=kRamSize;
    g_store_ram_end=watch ? 0 : kRamSize;
    auto* p=fast<unsigned char>(a);
    if(p) std::memset(p,0x65,sizeof(T));
    auto* before=p && p!=g_ram && p!=g_spr ? p-1 : nullptr;
    auto* after=p && p+sizeof(T)!=g_spr+kScratchpadSize ? p+sizeof(T) : nullptr;
    if(before) *before=0x75;
    if(after) *after=0x81;
    Reg128 src{};
    for(unsigned i=0;i<16;++i) src.b[i]=static_cast<unsigned char>(i*31+23);
    T value=load<T>(&src),got;
    Write(a,value);
    if constexpr(sizeof(T)==16) Read(a,got); else got=Read(a);
    assert(!std::memcmp(&got,&value,sizeof got));
    if(before) assert(*before==0x75);
    if(after) assert(*after==0x81);
    assert(events.watched==unsigned(watch && a<kRamSize));
    assert(events.reads==unsigned(!p) && events.writes==unsigned(!p));
    if(!p) assert(events.addr==a && events.width==sizeof(T));
    if(p) assert(!std::memcmp(p,&value,sizeof value));
    return events;
}

template<class T,auto Read,auto Write,auto FastRead,auto FastWrite>
static void check(){
    using namespace ps2;
    for(bool watched:{false,true}){
        for(unsigned a:{0u,1u,0x10007u,kRamSize-16,kRamSize-1,kRamSize,0x10000000u,
                        0x11008000u,kScratchpadBase,kScratchpadBase+9,kScratchpadBase+kScratchpadSize-16,
                        kScratchpadBase+kScratchpadSize,0x80000010u,0xa0000000u,0xffffffffu}){
            const auto baseline=trial<T,Read,Write>(a,watched);
            const auto candidate=trial<T,FastRead,FastWrite>(a,watched);
            assert(candidate==baseline);
        }
    }
}

int main(){
#define CHECK(type,bits) check<type,ps2::ld##bits,ps2::st##bits,toca_ram::ld##bits,toca_ram::st##bits>()
    CHECK(std::uint8_t,8);
    CHECK(std::uint16_t,16);
    CHECK(std::uint32_t,32);
    CHECK(std::uint64_t,64);
    CHECK(ps2::Reg128,128);
#undef CHECK
}
