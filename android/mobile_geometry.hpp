#pragma once
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>

// Single producer, single device thread, immutable append-only slots. A slot
// identifies position and connectivity only. It never authorizes VU skipping.
// No reuse of retired slots. A full table falls back to the original path.
namespace mobile_geometry {
using u32=std::uint32_t;
using u16=std::uint16_t;
using u64=std::uint64_t;
struct Position { std::int16_t x,y,z,w; };
struct Mesh {
    Position pos[64];
    u16 indices[3*62];
    u16 vertices,count;
};
static_assert(sizeof(Position)==8 && sizeof(Mesh)==888 && offsetof(Mesh,indices)==512);
inline bool decode(const u32* pairs,unsigned words,const std::uint8_t* strip,unsigned n,Mesh& dst) {
    if(n<3 || n>64 || words!=4*n || !pairs || !strip)return false;
    dst={};
    dst.vertices=n;
    for(unsigned j=0;j<n;++j) {
        auto& p=dst.pos[j];
        std::memcpy(&p,pairs+4*j,6);
        p.w=1;
        u32 flags;
        std::memcpy(&flags,strip+j*48+44,4);
        // Keep the kick order used by GS. ADC still advances history.
        // No face culling. Last vertex carries the flat-shading attributes.
        if(j>=2 && !(flags&0x8000)){
            dst.indices[dst.count++]=j-2;
            dst.indices[dst.count++]=j-1;
            dst.indices[dst.count++]=j;
        }
    }
    return dst.count!=0;
}
inline u64 signature(const Mesh& m) {
    u64 h=1469598103934665603ull;
    for(unsigned i=0;i<m.vertices;++i){
        u64 v;std::memcpy(&v,&m.pos[i],8);
        h=(h^v)*1099511628211ull;
    }
    for(unsigned i=2;i<m.count;i+=3)h=(h^m.indices[i])*1099511628211ull;
    return h^(h>>32);
}
template<unsigned N> struct Store {
    static_assert(N>0 && (N&(N-1))==0);
    Mesh slots[N]{};
    u32 links[2*N]{};
    u32 inserted=0,hits=0,residentHits=0,misses=0;
    u64 vertexRequests=0,vertexHits=0,indices=0;
    std::atomic<u32> ready{0},resident{0};
    std::atomic<bool> done{false};
    int intern(const Mesh& m,u64 hash){
        if(done.load(std::memory_order_relaxed))return -1;
        vertexRequests+=m.vertices;
        auto k=u32(hash)&(2*N-1);
        while(links[k]){
            unsigned id=links[k]-1;
            if(!std::memcmp(&slots[id],&m,sizeof m)) {
                ++hits;vertexHits+=m.vertices;
                residentHits+=id<resident.load(std::memory_order_acquire);
                return int(id);
            }
            k=(k+1)&(2*N-1);
        }
        if(inserted==N){++misses;return -1;}
        slots[inserted]=m;
        links[k]=++inserted;
        indices+=m.count;
        ready.store(inserted,std::memory_order_release);
        return int(inserted-1);
    }
    void sample(const u32* pairs,unsigned words,const std::uint8_t* strip,unsigned n) {
        Mesh m;
        if(decode(pairs,words,strip,n,m))intern(m,signature(m));
    }
    void finish(){
        std::fprintf(stderr,"[object-cache] unique=%u hits=%u uploadedHits=%u refused=%u vertices=%llu repeated=%llu indices=%llu\n",
            inserted,hits,residentHits,misses,(unsigned long long)vertexRequests,
            (unsigned long long)vertexHits,(unsigned long long)indices);
        done.store(true,std::memory_order_release);
    }
};
inline constexpr unsigned capacity=2048;
inline Store<capacity> objects;
}
