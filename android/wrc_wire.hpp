// Private SS1 PATH1 codec. The immutable object table is published by the
// existing SPSC queue. No pointer into VU RAM crosses the queue boundary.
#pragma once
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <initializer_list>
#include <time.h>

namespace wrc_wire {
using I=std::uint32_t;
using U=std::uint64_t;
using B=std::uint8_t;
constexpr I kMeshRun=0x10001,capacity=2048;
struct Object {
    I generation,count;
    B source[16+64*32];  // complete strip, including normals, UVs and index flags
    struct Vertex {float u,v; I adc;} vertices[64];
};
struct Point {I q,rgba,xy,z;};
struct alignas(16) Run {
    I sequence,slot,generation,st_w;
    B prefix[80];
    Point points[64];
};
static_assert(sizeof(Run)==1120 && sizeof(Point)==16);
inline Object objects[capacity]{};
// 0 original; 1 shadow; 2 compact; 3 injected fallbacks; 4/5 CPU profiles.
inline I mode=0,oracle=0;
struct Span {
    U requested=0,candidates=0,original=0,wire=0,posted=0,checked=0,dual=0;
};
inline Span spans[3];
struct Profile {
    U ns=0,calls=0;
    void add(U elapsed){ns+=elapsed;++calls;}
};
inline Profile prep[3],render[3];
struct Producer {
    I epoch=1,field=0;
    bool chain=false;
    const B* pending=nullptr;
    const Object* object=nullptr;
    U slots=0,full=0,issued=0,delivered=0,candidates=0,original=0,wire=0,checked=0;
    U incompatible=0,injected=0,posted=0,errors=0,prep_ns=0,prep_calls=0,memo=0;
};
struct Consumer {
    U decoded=0,bytes=0,errors=0,render_ns=0,render_calls=0,direct=0,expanded=0,oracle=0;
    I field=0;
};
inline Producer tx;
alignas(64) inline Consumer rx;
inline bool profile(){return mode>=4;}
inline bool enabled(){return mode && mode!=4;}
inline bool window(I f){return f-14320u<8 || f-14460u<8 || f-14800u<8;}
inline I index(I f){return f<14460 ? 0 : f<14800 ? 1 : 2;}
inline Span& span(){return spans[index(tx.field)];}
inline U cpu(){
    timespec t{};
    clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t);
    return U(t.tv_sec)*1000000000+t.tv_nsec;
}
template<class T> inline T get(const B* p){
    T v;
    std::memcpy(&v,p,sizeof v);
    return v;
}
inline const Object* reserve(const B* src,I n){
    if(n<2 || n>64 || get<std::uint16_t>(src)!=32768+n) return nullptr;
    I hash=n;
    for(auto i:{0u,n/2,n-1}) hash=(hash^get<I>(src+16+i*32))*0x9e3779b1u;
    for(I i=0;i<16;++i){
        Object& o=objects[((hash>>21)+i)&(capacity-1)];
        if(o.count){
            if(o.generation==tx.epoch && o.count==n && !std::memcmp(src,o.source,16+32*n))return &o;
            continue;
        }
        std::memcpy(o.source,src,16+32*n);
        for(I j=0;j<n;++j){
            auto a=src+16+j*32;
            o.vertices[j]={get<std::int32_t>(a+16)/4096.f,get<std::int32_t>(a+20)/4096.f,
                           0u-(get<I>(a+12)&1u)};
        }
        o.count=n;
        o.generation=tx.epoch;
        ++tx.slots;
        return &o;
    }
    ++tx.full;
    return nullptr;
}
// The mesh cache has just matched all n*32 bytes and clears the association
// on every replacement. The 16-byte source header is not part of that key.
inline const Object* associate(const Object*& memo,const B* src,I n){
    if(memo && memo->generation==tx.epoch && memo->count==n && !std::memcmp(src,memo->source,16)){
        ++tx.memo;
        return memo;
    }
    return memo=reserve(src,n);
}
inline void reset(){
    // Keep outstanding objects immutable until process teardown. The GPU
    // receives copies of normal setup/primitive records, never slot IDs.
    ++tx.epoch;
    tx.chain=false;
    tx.object=nullptr;
}
inline bool layout(const B* p,I n){
    return n>=2 && n<=64 && get<U>(p)==0x1000000030000003ull && get<U>(p+8)==0x3000000e &&
           (get<U>(p+16)>>20&63)==20 && get<U>(p+24)==0x30000006 && !get<U>(p+32) &&
           get<U>(p+40)==0x4b00004030000008ull && get<U>(p+48)==0x44 &&
           get<U>(p+56)==0x4b00004030000042ull && get<U>(p+64)==(0x302e4000ffff8000ull|n) &&
           get<U>(p+72)==0x30000512;
}
inline void issue(const Object* o,const B* dest){
    // Called after vkick_last delivers the previous request, before the
    // final XYZ store. Read output only when GIF actually receives it.
    if(tx.pending) ++tx.errors;
    tx.pending=dest;
    tx.object=o;
    ++tx.issued;
    if(window(tx.field))++span().requested;
}
inline bool encode(Run& run,const Object& o,const B* p,I sequence){
    run.sequence=sequence;
    run.slot=I(&o-objects);
    run.generation=o.generation;
    run.st_w=get<I>(p+92);
    std::memcpy(run.prefix,p,80);
    I diff=0;
    for(I j=0;j<o.count;++j){
        const auto& v=o.vertices[j];
        const B* a=p+80+j*48;
        const I q=get<I>(a+8),x=get<I>(a+32),y=get<I>(a+36);
        const auto f=std::bit_cast<float>(q);
        // Only normal Q in a range where the product of a nonzero signed
        // fixed-point coordinate and Q cannot underflow or overflow.
        if((q>>23&255u)-32u>176u) return false;
        diff|=get<I>(a)^std::bit_cast<I>(v.u*f);
        diff|=get<I>(a+4)^std::bit_cast<I>(v.v*f);
        diff|=get<I>(a+12)^run.st_w;
        diff|=get<I>(a+44)^v.adc;
        diff|=(x|y)>>16;
        I color=0;
        for(I c=0;c<4;++c){
            I lane=get<I>(a+16+c*4);
            diff|=(lane&~255u)^0x4b000000u;
            color|=(lane&255u)<<(8*c);
        }
        run.points[j]={q,color,x|(y<<16),get<I>(a+40)};
    }
    return !diff;
}
inline bool decode(const Run& r,I count,I seq,B* out){
    if(r.sequence!=seq || r.slot>=capacity || !r.generation || !layout(r.prefix,count))return false;
    const Object& o=objects[r.slot];
    if(o.generation!=r.generation || o.count!=count)return false;
    std::memcpy(out,r.prefix,80);
    for(I i=0;i<count;++i){
        const auto& v=o.vertices[i];
        const auto& p=r.points[i];
        auto q=std::bit_cast<float>(p.q);
        I point[12]={std::bit_cast<I>(v.u*q),std::bit_cast<I>(v.v*q),p.q,r.st_w,
                     0,0,0,0,p.xy&65535u,p.xy>>16,p.z,v.adc};
        for(I c=0;c<4;++c)point[4+c]=0x4b000000u|((p.rgba>>(8*c))&255u);
        std::memcpy(out+80+48*i,point,sizeof point);
    }
    return true;
}
template<class Post> inline bool deliver(const B* data,I qwc,Post post){
    if(!tx.pending) return false;
    const auto* dest=tx.pending;
    const auto* o=tx.object;
    tx.pending=nullptr;
    tx.object=nullptr;
    ++tx.delivered;
    if(dest!=data || qwc<11 || qwc>197 || (qwc-5)%3){++tx.errors;return false;}
    const I n=(qwc-5)/3,raw=16+qwc*16;
    if(!layout(data,n))return false;
    ++tx.candidates;
    tx.original+=raw;
    tx.wire+=raw;
    auto* s=window(tx.field)?&span():nullptr;
    if(s){
        ++s->candidates;
        s->original+=raw;
        s->wire+=raw;
    }
    if(!o || o->generation!=tx.epoch || o->count!=n)return false;
    Run run;
    if(!encode(run,*o,data,I(tx.posted+1))){++tx.incompatible;return false;}
    if(mode==1 || mode==3){
        alignas(16) B check[80+64*48];
        if(!decode(run,n,run.sequence,check) || std::memcmp(data,check,qwc*16)){
            ++tx.errors;return false;
        }
        ++tx.checked;
        if(s)++s->checked;
        if(mode==1)return false;
        if((tx.candidates%5)==0){++tx.injected;return false;}
    }
    const I bytes=96+n*16;
    post(&run,bytes);
    tx.wire-=raw-16-bytes;
    ++tx.posted;
    if(s){
        ++s->posted;
        s->wire-=raw-16-bytes;
    }
    return true;
}
// Valid only until pop(). Never alias a byte queue as a live Run or assume
// its alignment. The prefix still goes through the actual GIF parser.
struct View {
    const B* prefix;
    const Object* object;
    I st_w;
    template<class W> inline void vertex(I i,W& st,W& rgba,W& xyz) const {
        const auto p=get<Point>(prefix+80+sizeof(Point)*i);
        const auto& v=object->vertices[i];
        const auto q=std::bit_cast<float>(p.q);
        st={{std::bit_cast<I>(v.u*q),std::bit_cast<I>(v.v*q),p.q,st_w}};
        for(I c=0;c<4;++c)rgba.v[c]=0x4b000000u|((p.rgba>>(8*c))&255u);
        xyz={{p.xy&65535u,p.xy>>16,p.z,v.adc}};
    }
};
inline bool accept(const B* data,I bytes,I count,View& view){
    if(count<11 || count>197 || (count-5)%3 || bytes!=96+16*((count-5)/3)) return false;
    const I n=(count-5)/3,slot=get<I>(data+4),generation=get<I>(data+8);
    if(get<I>(data)!=I(rx.decoded+1) || slot>=capacity || !generation || !layout(data+16,n))return false;
    const auto& o=objects[slot];
    if(o.generation!=generation || o.count!=n)return false;
    view={data+16,&o,get<I>(data+12)};
    ++rx.decoded;
    rx.bytes+=16+bytes;
    return true;
}
inline bool expand(const B* data,I bytes,const View& view,B* out){
    if(data+16!=view.prefix || bytes!=96+sizeof(Point)*view.object->count || bytes>sizeof(Run))return false;
    Run r;
    std::memcpy(&r,data,bytes);
    return decode(r,view.object->count,I(rx.decoded),out);
}
inline bool report(){
    const bool live=mode==2 || mode==3 || mode==5;
    for(unsigned i=0;i<3;++i){
        if(prep[i].calls || render[i].calls){
            std::fprintf(stderr,"[ss1-cpu] first=%u prep_ns=%llu prep_calls=%llu render_ns=%llu render_calls=%llu\n",
                i==0?14320u:i==1?14460u:14800u,(unsigned long long)prep[i].ns,(unsigned long long)prep[i].calls,
                (unsigned long long)render[i].ns,(unsigned long long)render[i].calls);
        }
        const auto& s=spans[i];
        if(!s.requested && !s.dual)continue;
        if((mode==1 && s.dual!=s.requested) || (mode!=1 && s.dual))++tx.errors;
        std::fprintf(stderr,"[ss1-span] first=%u requested=%llu candidates=%llu original=%llu wire=%llu "
            "posted=%llu checked=%llu dual=%llu\n",i==0?14320u:i==1?14460u:14800u,
            (unsigned long long)s.requested,(unsigned long long)s.candidates,(unsigned long long)s.original,
            (unsigned long long)s.wire,(unsigned long long)s.posted,(unsigned long long)s.checked,
            (unsigned long long)s.dual);
    }
    std::fprintf(stderr,"[ss1-direct] memo=%llu direct=%llu expanded=%llu oracle=%llu\n",
                 (unsigned long long)tx.memo,(unsigned long long)rx.direct,
                 (unsigned long long)rx.expanded,(unsigned long long)rx.oracle);
    const bool ok=mode<=5 && !tx.errors && !rx.errors && !tx.pending && tx.issued==tx.delivered &&
        rx.decoded==rx.direct+rx.expanded && rx.oracle<=rx.decoded && tx.memo<=tx.issued &&
        tx.posted==rx.decoded && bool(tx.posted)==live && bool(tx.checked)==(mode==1 || mode==3) &&
        bool(tx.injected)==(mode==3) && bool(tx.prep_calls)==profile() && bool(rx.render_calls)==profile();
    std::fprintf(stderr,"[ss1-wire] mode=%u slots=%llu full=%llu issued=%llu delivered=%llu candidates=%llu "
        "original=%llu wire=%llu checked=%llu incompatible=%llu injected=%llu posted=%llu decoded=%llu "
        "received=%llu prep_ns=%llu prep_calls=%llu render_ns=%llu render_calls=%llu invalid=%d\n",
        mode,(unsigned long long)tx.slots,(unsigned long long)tx.full,(unsigned long long)tx.issued,
        (unsigned long long)tx.delivered,(unsigned long long)tx.candidates,(unsigned long long)tx.original,
        (unsigned long long)tx.wire,(unsigned long long)tx.checked,(unsigned long long)tx.incompatible,
        (unsigned long long)tx.injected,(unsigned long long)tx.posted,(unsigned long long)rx.decoded,
        (unsigned long long)rx.bytes,(unsigned long long)tx.prep_ns,(unsigned long long)tx.prep_calls,
        (unsigned long long)rx.render_ns,(unsigned long long)rx.render_calls,!ok);
    return ok;
}
}
