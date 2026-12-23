// The replay uses the staged cache and queue_upload selection, with only
// buffer writes, arena allocation and submit replaced by checked byte stores.
#include "wrc_upload.hpp"
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <random>
#include <unordered_map>
#include <vector>

using Byte=std::uint8_t;
using Bytes=std::vector<Byte>;
using I=std::uint32_t;
using U=std::uint64_t;
using WGPUBuffer=void*;
int g_queue;
Bytes device,arena;
std::unordered_map<U,Bytes> identities;
struct Read { I offset; Bytes bytes; };
std::vector<Read> pending;
namespace post {void drain(){}}
namespace wt {
void write(int,WGPUBuffer,U offset,const void* from,U size){
    assert(offset+size<=device.size());
    for(const auto& r:pending)
        assert(offset+size<=r.offset || offset>=r.offset+((r.bytes.size()+3)/4+1)*4);
    std::memcpy(device.data()+offset,from,size);
}
}
#include "cache.inc"

bool g_tex_overrides_enabled=false,g_tex_dump_enabled=false;
struct {I done=0;} im;
void emit_all(){}
void submit(void*){
    for(const auto& r:pending)
        assert(!std::memcmp(device.data()+r.offset,r.bytes.data(),r.bytes.size()));
    pending.clear();
    ++g_serial;
    ++wrc_upload::row().submits;
}
I arena_append(const void* data,std::size_t n){
    arena.assign(static_cast<const Byte*>(data),static_cast<const Byte*>(data)+n);
    return 0;
}
static void check_ring(){
    assert(g_cache_ring.size()==g_cache_index.size() && g_cache_head<=kCacheWords);
    U uid=0;
    std::vector<bool> used(kCacheWords);
    for(const auto& e:g_cache_ring){
        assert(e.uid>uid && e.uid<=g_cache_uids && e.used<=g_serial);
        uid=e.uid;
        const auto [first,last]=g_cache_index.equal_range(e.key);
        assert(std::count_if(first,last,[&](auto& p){return p.second==&e;})==1);
        assert(e.offset+e.words<=kCacheWords && e.words==(e.bytes+3)/4+1);
        for(I i=e.offset;i<e.offset+e.words;++i){
            assert(!used[i]);
            used[i]=true;
        }
        const auto& expected=identities.at(uid);
        assert(e.bytes==expected.size());
        assert(!std::memcmp(g_cache_copy.data()+e.offset,expected.data(),e.bytes));
        assert(!std::memcmp(device.data()+e.offset*4,expected.data(),e.bytes));
        for(I i=e.bytes;i<e.words*4;++i)assert(!device[e.offset*4+i]);
    }
}
static U put(const Bytes& data){
    const Byte* bytes=data.data();
    const auto n=data.size();
    arena.clear();
    const auto prev=g_cache_uids;
#include "upload.inc"
    if(!source){
        assert(arena==data && prev==g_cache_uids);
        check_ring();
        return 0;
    }
    assert(source==0x80000000u && arena.empty() && g_cache_uid);
    if(g_cache_uids>prev){
        assert(g_cache_uid==prev+1 && identities.emplace(g_cache_uid,data).second);
    }
    assert(identities.at(g_cache_uid)==data);
    assert(!std::memcmp(device.data()+4*offset,bytes,n));
    pending.push_back({offset*4,data});
    check_ring();
    return g_cache_uid;
}
int main(int argc,char** argv){
    assert(argc==2);
    wrc_upload::fixed=std::atoi(argv[1]);
    wrc_upload::begin(14300);
    g_cache_copy.resize(kCacheWords);
    device.resize(kCacheWords*4,0xcd);
    auto& stats=wrc_upload::row();
    Bytes a(1024,0x33),b=a;
    b[9]^=1; // 16-byte hash stride. The full byte comparison must still miss.
    assert(content_key(a.data(),a.size())==content_key(b.data(),b.size()));
    assert(!put(a));
    const U first=put(a);
    assert(first && put(a)==first);
    const U second=put(b);
    assert(second && second!=first && put(b)==second);
    assert(stats.blocked==!wrc_upload::fixed && stats.disjoint==stats.blocked);
    assert((put(a)==first)==bool(wrc_upload::fixed));
    assert(!put(Bytes(255,1)) && !put(Bytes(255,1)));
    assert(!put(Bytes(2045,2)) && !put(Bytes(2045,2)));
    submit(nullptr);
    // Four 512-word entries fit exactly. Touch the first in the new
    // serial before reuse of its offsets. A real hazard must still flush.
    for(I i=0;i<4;++i){
        Bytes x(2044,Byte(i+8));
        assert(!put(x) && put(x));
    }
    assert(g_cache_head<=kCacheWords);
    submit(nullptr);
    const auto before=stats.blocked;
    const auto& old=g_cache_ring.front();
    const Bytes front=identities.at(old.uid);
    assert(put(front)==old.uid);
    for(I i=0;i<4;++i){
        Bytes x(2044,Byte(i+16));
        assert(!put(x) && put(x));
    }
    assert(stats.blocked>before);
    std::mt19937 rng(53247);
    std::vector<Bytes> input;
    for(I i=0;i<127;++i){
        Bytes v(256+rng()%1790);
        for(auto& c:v)c=Byte(rng());
        input.push_back(v);
    }
    for(I i=0;i<30000;++i){
        if(rng()%13==0)submit(nullptr);
        if(!g_cache_ring.empty() && rng()%4==0){
            const auto& e=g_cache_ring[rng()%g_cache_ring.size()];
            assert(put(identities.at(e.uid))==e.uid);
        }else put(input[rng()%input.size()]);
    }
    submit(nullptr);
    assert(stats.evictions && stats.wraps && stats.hits && stats.retry_miss && stats.forced);
    assert(stats.inserts==identities.size() && stats.disjoint<stats.blocked);
    assert(wrc_upload::report());
}
