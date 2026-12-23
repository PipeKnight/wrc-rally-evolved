// Stream pairs of actual VU input and deferred GIF bytes, without storing a
// second corpus. Include the real 16-byte queue header on both sides.
#include "wrc_wire.hpp"
#include "gs/gs.hpp"
#include "gs/queue.hpp"
#include "ps2/state.hpp"
#include "wire_mesh.hpp"
#define PS2_MOBILE_INTEGER_COVERAGE 1
#include "strip_span.hpp"
#include <cassert>
#include <cstdlib>

using namespace wrc_wire;
using ps2::gs::State;
using ps2::gs::Vertex;
static void same(const Vertex& a,const Vertex& b){
    assert(a.x==b.x && a.y==b.y && a.z==b.z && a.u==b.u && a.v==b.v && a.f==b.f &&
           a.r==b.r && a.g==b.g && a.b==b.b && a.a==b.a && !std::memcmp(&a.q,&b.q,4) &&
           !std::memcmp(&a.s,&b.s,4) && !std::memcmp(&a.t,&b.t,4));
}
static void compare(const View& view,const B* raw,I n){
    using namespace mobile_strip;
    State a{};
    a.prim=0x5c;
    a.fog=0x5a00000000000000ull;
    a.uv=0x03570468;
    a.ctx[0].xyoffset=0x700000007000ull;
    a.ctx[0].scissor=0x1fd000001ff0000ull;
    State b=a;
    Vertex emitted[3*64];
    I count=0,j=0,k=0;
    auto old=execute<Vertex>(a,raw+80,n,[&](const Vertex* p){
        for(I i=0;i<3;i++) emitted[count++]=p[i];
    });
    auto direct=execute_from<Vertex>(b,n,[&](Word& st,Word& rgba,Word& xyz){
        view.vertex(j,st,rgba,xyz);
        const auto* src=raw+80+48*j++;
        assert(!std::memcmp(&st,src,16) && !std::memcmp(&rgba,src+16,16) && !std::memcmp(&xyz,src+32,16));
    },[&](const Vertex* p){
        for(I i=0;i<3;i++){ assert(k<count); same(emitted[k++],p[i]); }
    });
    assert(k==count && j==n && old.shapes==direct.shapes && old.adc==direct.adc && old.rejected==direct.rejected &&
           a.count==b.count && a.st==b.st && a.rgbaq==b.rgbaq && !std::memcmp(&a.q,&b.q,4));
    for(I i=0;i<3;i++)same(a.queue[i],b.queue[i]);
}
static void read_exact(B* dst,unsigned n){
    if(std::fread(dst,1,n,stdin)!=n)std::abort();
}
static void transition(const ps2::gs::queue::Header& h,const B* payload){
    namespace gs=ps2::gs;
#include "wire_reset.hpp"
}
static void lifetime(const B* src,const B* gif,I n,I qwc){
    // Keep a posted packet outstanding across an epoch change. Interrupt
    // another request before the deferred kick and require exactly one
    // ordinary delivery. Saving alone must preserve the prepared object.
    namespace q=ps2::gs::queue;
    q::Ring ring;
    ring.start(16384);
    ps2::state::Writer save;
    ps2::state::Reader load(src,16+32*n);
    B out[80+64*48];
    for(auto kind:{q::kVuReset,q::kReset,q::kSoftReset,q::kGifReset,q::kState}){
        const auto* old=reserve(src,n);
        assert(old);
        tx.chain=true;
        const auto epoch=tx.epoch;
        issue(old,gif);
        auto ptr=reinterpret_cast<std::uintptr_t>(static_cast<ps2::state::Stream*>(&save));
        transition({q::kState,sizeof ptr,0,0},reinterpret_cast<const B*>(&ptr));
        assert(tx.epoch==epoch && tx.chain && tx.object==old);
        assert(deliver(gif,qwc,[&](const Run* run,I bytes){
            ring.post(q::kGif,kMeshRun,qwc,run,bytes);
        }));
        issue(old,gif);
        ptr=reinterpret_cast<std::uintptr_t>(static_cast<ps2::state::Stream*>(&load));
        transition({kind,kind==q::kState?I(sizeof ptr):0u,0,0},reinterpret_cast<const B*>(&ptr));
        assert(tx.epoch==epoch+1 && !tx.chain && !tx.object && tx.pending==gif);
        assert(!deliver(gif,qwc,[](const Run*,I){std::abort();}));
        assert(!tx.pending && tx.issued==tx.delivered && !tx.errors);
        const auto* fresh=associate(old,src,n);
        assert(fresh && fresh->generation==tx.epoch);
        q::Header h{};
        const B* p=nullptr;
        assert(ring.peek(h,p) && h.type==q::kGif && h.arg0==kMeshRun && h.arg1==qwc);
        View view{};
        assert(accept(p,h.bytes,qwc,view) && view.object!=fresh && view.object->generation==epoch);
        assert(expand(p,h.bytes,view,out) && !std::memcmp(out,gif,qwc*16));
        compare(view,gif,n);
        ++rx.direct;
        ring.pop(h);
        assert(ring.empty());
    }
    assert(rx.decoded==tx.posted && tx.issued==tx.delivered);
    std::puts("lifetime: 4 resets, 1 load, 5 saves, 5 queued decodes, 5 interrupted fallbacks");
}
int main(){
    mode=2;
    auto cache=std::make_unique<native_strip::MeshCache>();
    alignas(16) B src[16+64*32],gif[80+64*48],out[sizeof gif];
    bool tested=false;
    B saved_src[sizeof src],saved_gif[sizeof gif];
    I saved_n=0;
    U total=0,bytes=0,vertices=0;
    I field=0,first=0;
    const auto report_window=[&]{
        std::printf("first=%u calls=%llu queue=%llu vertices=%llu slots=%llu\n",
            first,(unsigned long long)total,(unsigned long long)bytes,(unsigned long long)vertices,(unsigned long long)tx.slots);
    };
    for(;;){
        I h[3];
        auto len=std::fread(h,1,sizeof h,stdin);
        if(!len && std::feof(stdin))break;
        assert(len==sizeof h);
        const auto [f,n,qwc]=h;
        assert(f>=field && window(f) && n>=2 && n<=64 && qwc==5+3*n);
        if(!field)first=f;
        if(f>=first+8){
            report_window();
            first=f;total=bytes=vertices=0;
        }
        tx.field=field=f;
        read_exact(src,16+32*n);
        read_exact(gif,16*qwc);
        auto lookup=[&]{
            cache->get(src+16,n);
            return associate(cache->current->wire,src,n);
        };
        const auto* o=lookup();
        assert(o && o==reserve(src,n));
        ++total;
        bytes+=16+qwc*16;
        // Model the missing final store at issue; the later delivery sees it.
        auto tail=gif+16*qwc-16;
        B last[16];
        std::memcpy(last,tail,16);
        std::memset(tail,0xcc,16);
        issue(o,gif);
        std::memcpy(tail,last,16);
        unsigned calls=0;
        const bool sent=deliver(gif,qwc,[&](const Run* r,I size){
            ++calls;
            B scratch[sizeof(Run)+1];
            std::memcpy(scratch+1,r,size);
            const auto* buf=scratch+1;
            View view{};
            assert(!accept(buf,size-16,qwc,view));
            assert(accept(buf,size,qwc,view) && expand(buf,size,view,out));
            assert(!std::memcmp(out,gif,qwc*16));
            assert(!accept(buf,size,qwc,view));  // repeated message
            if(n>=3){ compare(view,gif,n); ++rx.direct; }
            else ++rx.expanded;
            vertices+=n;
            if(tested)return;
            tested=true;
            saved_n=n;
            std::memcpy(saved_src,src,16+32*n);
            std::memcpy(saved_gif,gif,16*qwc);
            Run copy{};
            std::memcpy(&copy,r,size);
            ++copy.generation;
            assert(!decode(copy,n,r->sequence,out));
            copy.slot=capacity;
            assert(!decode(copy,n,r->sequence,out));
            // Every omitted bit is guarded at the actual delivery.
            for(I at:{0u,32u,64u,80u,84u,92u,97u,114u,118u,124u}){
                gif[at]^=1;
                assert(!layout(gif,n) || !encode(copy,*o,gif,1));
                gif[at]^=1;
            }
            auto raw=src[21];
            src[21]^=1;
            assert(o!=lookup());  // attribute-only mutation, same hash
            src[21]=raw;
            assert(o==lookup());
            src[8]^=1;
            assert(o!=lookup());  // cache hit but different source header
            src[8]^=1;
            assert(o==lookup());
            reset();
            assert(decode(*r,n,r->sequence,out) && !std::memcmp(out,gif,qwc*16));
            assert(o!=lookup());  // queued object survives a reset
            // A new epoch between reservation and deferred delivery must
            // transfer the original only. Exercise the real call boundary.
            const auto prior=tx;
            const auto saved=span();
            unsigned ordinary=0,compact=0;
            auto fallback=[&](const Object* obj){
                issue(obj,gif);
                if(!deliver(gif,qwc,[&](const Run*,I){++compact;}))++ordinary;
                assert(!tx.pending && !tx.object && tx.issued==tx.delivered);
            };
            fallback(o);
            fallback(nullptr);
            const auto* fresh=reserve(src,n);
            gif[16+2]^=16;  // unsupported texture format
            fallback(fresh);
            gif[16+2]^=16;
            gif[80]^=1;     // bad ST
            fallback(fresh);
            gif[80]^=1;
            assert(ordinary==4 && !compact && tx.incompatible==1 && !tx.errors);
            tx=prior;
            span()=saved;
        });
        assert(calls==unsigned(sent) && sent==layout(gif,n));
    }
    report_window();
    assert(tested && report() && !tx.incompatible && !tx.full && tx.memo && rx.direct);
    lifetime(saved_src,saved_gif,saved_n,5+3*saved_n);
    // Same hash, different data. Once all probes are occupied fall back
    // exactly once, without reusing a slot that may still be in the queue.
    for(I i=0;i<32;++i){
        src[21]=B(i);
        reserve(src,get<std::uint16_t>(src)-32768);
    }
    assert(tx.full);
    std::printf("rejected colliding inserts=%llu\n",(unsigned long long)tx.full);
    // Generate independent keys, not only colliding inserts. No object is
    // recycled, even if a command still refers to the oldest generation.
    const I n=get<std::uint16_t>(src)-32768;
    for(I i=0;tx.slots<capacity && i<100000;++i){
        std::memcpy(src+16,&i,sizeof i);
        reserve(src,n);
    }
    assert(tx.slots==capacity);
    reset();
    assert(!reserve(src,n));
    std::printf("full table=%u reset and fallback cases=4\n",capacity);
}
