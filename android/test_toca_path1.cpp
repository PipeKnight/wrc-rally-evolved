// Use the original private Path, scan(), fence list and the candidate in one TU.
#include "gif.cpp"
#include <array>
#include <cassert>
#include <tuple>

namespace ps2::gs {
using Event=std::pair<std::uint32_t,std::uint64_t>;
std::vector<Event> transfers;
void frame_set(int,std::uint64_t){ std::abort(); }
void signal(std::uint32_t,std::uint64_t){ std::abort(); }
void note_transfer(std::uint32_t reg,std::uint64_t value){ transfers.emplace_back(reg,value); }
queue::Role& queue::role(){ static Role role=Role::Emulation; return role; }
}

namespace ps2::gif {
using U=std::uint64_t;
using Packet=std::vector<std::array<U,2>>;

static void tag(Packet& p,U n,U desc=0x512,U nr=3,U flg=0){
    p.push_back({(nr<<60)|(flg<<58)|(1ull<<46)|0x8000|n,desc});
}
static void draw(Packet& p,U n){
    tag(p,n);
    for(unsigned i=0;i<3*n;++i) p.push_back({i,0x60}); // not an A+D address
}
static void ad(Packet& p,std::initializer_list<U> addresses){
    tag(p,addresses.size(),14,1);
    for(auto a:addresses) p.push_back({p.size()*1234,a});
}
static auto state(const Path& p){
    return std::tuple(p.active,p.nloop,p.loop,p.nreg,p.reg,p.flg,p.regs,p.eop,p.address_data);
}
static auto events(){
    std::vector<std::tuple<unsigned,unsigned,U>> list;
    for(auto& f:g_path1) list.emplace_back(f.reg,f.fence,f.value);
    assert(g_path1_count==list.size());
    g_path1.clear();
    g_path1_count=0;
    auto transfers=gs::transfers;
    gs::transfers.clear();
    return std::pair(list,transfers);
}
static void compare(const Packet& packet,unsigned split,bool fast){
    Path a{},b{};
    a.eop=b.eop=true;
    const auto old=toca_path1::accepted;
    for(unsigned start=0,end=split,part=0;part<2;++part,start=end,end=packet.size()){
        const auto n=end-start;
        // The extra byte at the front deliberately misaligns the header.
        std::vector<std::uint8_t> v(1+16*n);
        auto* src=v.data()+1;
        if(n) std::memcpy(src,packet.data()+start,n*16);
        g_path1_fences=10+part;
        scan(a,src,n,true,1);
        auto expected=events();
        scan_one(b,src,n);
        assert(events()==expected && state(a)==state(b));
    }
    if(split==0) assert(toca_path1::accepted==old+fast);
}
static void splits(const Packet& p,bool fast){
    for(unsigned i=0;i<=p.size();++i) compare(p,i,fast);
}
void test(){
    Packet fixed;
    ad(fixed,{6,7,8,0x34,0x42});
    draw(fixed,4);
    ad(fixed,{0x4b});
    draw(fixed,0);
    draw(fixed,7);
    splits(fixed,false);
    toca_path1::enabled=true;
    splits(fixed,true);
    for(bool replay:{false,true}) for(bool worker:{false,true}){
        gs_probe::replaying=replay;
        gs::queue::role()=worker?gs::queue::Role::Vu:gs::queue::Role::Emulation;
        splits(fixed,!replay);
        auto side=fixed;
        ad(side,{7,0x4c,0x50,0x51,0x52,0x53,0x60,0x61,0x62,0x4d,0x7f});
        draw(side,2);
        splits(side,false);
        for(unsigned addr=0;addr<256;++addr){
            auto p=fixed;
            ad(p,{8,addr,7});
            compare(p,0,!replay && addr<0x4c);
        }
    }
    gs_probe::replaying=false;
    gs::queue::role()=gs::queue::Role::Emulation;
    for(auto shape:std::array<std::array<U,3>,7>{{
            {0,0x512,1},{0,0x512,2},{0,0x512,3},{0,0xe,0},
            {2,0xe,1},{3,0xe12,0},{3,0xeeee512,0}}}){
        Packet p=fixed;
        tag(p,2,shape[1],shape[0],shape[2]);
        p.resize(p.size()+2*(shape[0]?shape[0]:16),{0x519,0x61});
        splits(p,false);
    }
    for(bool packed_ad:{true,false}){
        Packet p;
        tag(p,32767,packed_ad?14:0x512,packed_ad?1:3);
        compare(p,0,false);
        p.resize(1+(packed_ad?1:3)*32767,{9,6});
        compare(p,0,true);
        p.pop_back();
        compare(p,0,false);
    }
    Packet empty;
    splits(empty,false);
}
}
int main(){ ps2::gif::test(); }
