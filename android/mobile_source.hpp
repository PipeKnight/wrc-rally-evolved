#pragma once
#include <array>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cmath>
#include <unordered_map>
#include <vector>
#include "mobile_layout.hpp"
#include "mobile_geometry.hpp"
#include "mobile_camera.hpp"
#include "mobile_project.hpp"

// Shadow only, one VU producer. Identify the largest unpacked source block
// between VU calls, never use it by itself as a render cache key. Discard
// ambiguous matches, interrupted submissions and wrapped packets.
namespace mobile_source {
using u32=std::uint32_t;
using u64=std::uint64_t;
struct Input {
    std::vector<u32> words;
    u32 cmd=0,mode=0,wl=0,cl=0,top=0,itop=0,entry=0;
    u64 program=0;
    u32 primitive=0;
    bool operator==(const Input&)const=default;
};
struct Vertex {
    u32 x,y,z,adc,rgba;
    float s,t;
    bool valid;
};
struct Candidate {
    Input source;
    std::vector<Vertex> vertices;
    bool duplicate=false;
};
using Table=std::unordered_map<u64,Candidate>;
struct Totals {
    unsigned packets=0, matched=0, count=0, topology=0, colors=0, uv=0, positions=0, vert=0, valid=0,opaque=0;
};
struct Cache {
    std::unordered_map<u64,unsigned> entries;
    mobile_camera::Probe camera;
    mobile_project::Stream prediction;
    mobile_project::Audit projection;
    mobile_layout::Probe probe;
    Table prev,cur;
    struct Layout {
        u32 packets=0,vertices=0,repeated=0,with_uv=0,with_color=0;
        u32 words=0,count=0,wl=0,cl=0,mode=0;
    };
    std::unordered_map<u64,Layout> layouts;
    Input pending,current;
    unsigned field=0,packets=0;
    bool active=false;
    Totals total;
    // All tables are dropped at the end of the short measurement window.
    static constexpr unsigned first=SOURCE_FIRST, last=first+20;
    void advance(unsigned f) {
        if(field==f)return;
        if(field>=first && field<last && f>=last) {
            auto& t=total;
            std::fprintf(stderr,"[source] packets=%u matched=%u count=%u topology=%u colors=%u uv=%u positions=%u vertices=%u valid=%u opaque=%u\n",t.packets,t.matched,t.count,t.topology,t.colors,t.uv,t.positions,t.vert,t.valid,t.opaque);
            for (const auto& [key,v]:layouts) {
                if (v.packets<25) continue;
                std::fprintf(stderr,"[layout] entry=%x op=%x words=%u vertices=%u wl=%u cl=%u mode=%u total=%u packets=%u repeat=%u sameUV=%u sameColor=%u\n",
                    u32(key>>32),u32(key&255),v.words,v.count,v.wl,v.cl,v.mode,v.vertices,
                    v.packets,v.repeated,v.with_uv,v.with_color);
            }
            for(const auto& [key,count]:entries)if(count>=250)
                std::fprintf(stderr,"[vu-path] key=%016llX calls=%u\n",(unsigned long long)key,count);
            projection.report();camera.finish();mobile_geometry::objects.finish();
            probe.finish();layouts.clear();prev.clear();cur.clear();
        }
        if(f>=first && f<last){probe.advance();prev.swap(cur);cur.clear();}
        field=f; active=f>=first && f<last;
        pending.words.clear();current.words.clear();
    }
    void input(unsigned f,u32 cmd,const u32* data,unsigned n,u32 mode,u32 wl,u32 cl) {
        advance(f);
        if(!active || n<32 || n>1024 || n<=pending.words.size())return;
        pending.words.assign(data,data+n);
        pending.cmd=cmd;pending.mode=mode;pending.wl=wl;pending.cl=cl;
    }
    void begin(unsigned f,u32 pc,u32 top,u32 itop,u64 program,const void* regs,const void* mem) {
        advance(f);
        if(!active)return;
        std::swap(pending,current); pending.words.clear();
        current.entry=pc;current.top=top;current.itop=itop;current.program=program;
        camera.start(regs,mem,(current.cmd>>24)==0x6d && current.words.size()>=48,top);
#ifdef SOURCE_MATRIX_OFFSET
        prediction.count=0;
        if((current.cmd>>24)==0x6d && !(current.cmd&0x4000) && current.mode==0 && current.wl==1 && current.cl==1)
            prediction.predict(current.words.data(),current.words.size(),static_cast<const std::uint8_t*>(mem),(top+SOURCE_MATRIX_OFFSET)&1023);
#endif
        packets=0;
    }
    static Vertex unpack(const std::uint8_t* bytes){
        u32 v[12];std::memcpy(v,bytes,48);
        Vertex out{v[8]&65535,v[9]&65535,v[10],(v[11]>>15)&1,
            (v[4]&255)|((v[5]&255)<<8)|((v[6]&255)<<16)|(v[7]<<24),0,0,false};
        float a[3];std::memcpy(a,v,12);
        if(std::isfinite(a[2]) && a[2]!=0.f){
            out.s=a[0]/a[2];out.t=a[1]/a[2];
            out.valid=std::isfinite(out.s)&&std::isfinite(out.t);
        }
        return out;
    }
    void packet(u64 tag,const void* regs,const std::uint8_t* data,u32 n){
        if(!active || !current.program || current.words.empty() || (tag>>58)!=12 ||
           !(tag&(1ull<<46)) || ((tag>>47)&7)!=4 || n<3 || n>341)return;
        u64 desc;std::memcpy(&desc,regs,8);
        if((desc&4095)!=0x512 || packets++!=0)return;
        if((current.cmd>>24)==0x6d && current.mode==0 && current.wl==1 && current.cl==1) {
            probe.sample(current.words,data,n);
            camera.sample(current.words.data(),current.words.size(),data,n);
#ifdef SOURCE_MATRIX_OFFSET
            if(n>=12 && n<=64 && current.words.size()==4*n && !(current.cmd&0x4000))
                projection.compare(prediction,data,n);
#endif
            if(n>=12 && !(current.cmd&0x4000))
                mobile_geometry::objects.sample(current.words.data(),current.words.size(),data,n);
        }
        if(field>first)++total.packets;
        if(cur.size()>=8192)return;
        u64 key=1469598103934665603ull;
        for(u32 w:current.words)key=(key^w)*1099511628211ull;
        current.primitive=static_cast<u32>(tag>>46);
        const u64 type=(u64(current.entry)<<32)|(u64(current.words.size())<<20)|
            (u64(n)<<8)|(current.cmd>>24);
        auto& stats=layouts[type];
        stats.words=current.words.size();stats.count=n;stats.wl=current.wl;
        stats.cl=current.cl;stats.mode=current.mode;
        if(field>first){++stats.packets;stats.vertices+=n;}
        key^=current.program^current.cmd^(u64(current.primitive)<<32);
        auto [it,ok]=cur.try_emplace(key);
        auto& dst=it->second;
        if(!ok){dst.duplicate=true;return;}
        dst.source=current;
        auto& vs=dst.vertices;vs.reserve(n);
        for(unsigned j=0;j<n;++j)vs.push_back(unpack(data+48*j));
        auto old=prev.find(key);
        if(old==prev.end() || old->second.duplicate || old->second.source!=current)return;
        ++total.matched;
        auto& ref=old->second.vertices;
        if(ref.size()!=n)return;
        ++total.count;
        bool topo=true,col=true,uv=true,xyz=true;
        for(unsigned j=0;j<n;j++){
            auto& a=vs[j];auto& b=ref[j];
            topo &= a.adc==b.adc;
            col &= a.rgba==b.rgba;
            xyz &= a.x==b.x && a.y==b.y && a.z==b.z;
            const bool match=a.valid && b.valid && std::abs(a.s-b.s)<1e-5f && std::abs(a.t-b.t)<1e-5f;
            uv &= match;
            ++total.vert;total.valid+=match;
        }
        total.topology+=topo;total.uv+=uv;total.colors+=col;total.positions+=xyz;
        total.opaque+=topo && uv && !(tag&(1ull<<53));
        ++stats.repeated;stats.with_uv+=topo&&uv;stats.with_color+=topo&&col;
    }
};
inline Cache cache;
}
