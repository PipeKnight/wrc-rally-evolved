// Diagnostic only. Follow the VU and render queue markers, never the main
// thread's current frame. The two workers own separate journals until join.
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <time.h>
#include <vector>

namespace wrc_trace {
using I=std::uint32_t;
using U=std::uint64_t;
using Byte=std::uint8_t;
using Bytes=std::vector<Byte>;
template<int N> using Rows=std::vector<std::array<U,N>>;
inline bool window(I f){return f-14320u<8 || f-14460u<8;}
inline U now(){
    timespec t{};
    clock_gettime(CLOCK_MONOTONIC,&t);
    return U(t.tv_sec)*1000000000+t.tv_nsec;
}
inline void copy(Bytes& dst,const void* p,I bytes){
    auto b=static_cast<const Byte*>(p);
    dst.insert(dst.end(),b,b+bytes);
}

// Each dispatch records the actual source qwords still present at entry.
// Never infer ownership from adjacency alone: a deferred MSCAL can run after
// the next UNPACK, and the previous routine may have changed the same slot.
struct Vu {
    I field=0,group=0,pending=0,kick=0;
    I scheduled=0,checked=0;
    bool bad=false;
    Rows<11> sources;
    Rows<6> starts;
    Rows<15> programs;
    Rows<7> kicks;
    Rows<5> inputs;
    Bytes raw,sent,leaf;
    std::array<I,1024> owner{};
    std::array<Byte,16384> expanded{};
    void marker(I f){
        if(pending || kick) bad=true;
        if(window(f) && !window(field)) owner.fill(0);
        field=f;
    }
    void launch(I pc,I top,I itop,I deferred){
        scheduled=0;
        if(!window(field)) return;
        starts.push_back({field,pc,top,itop,deferred,sources.size()});
        scheduled=starts.size();
    }
    void begin(I pc,I top,I itop){
        if(!window(field)) return;
        if(group || pending) bad=true;
        group=programs.size()+1;
        if(!scheduled || (starts[scheduled-1][1]&16383u)!=(pc&16383u) || starts[scheduled-1][2]!=top ||
           starts[scheduled-1][3]!=itop) bad=true;
    }
    void enter(I pc,U key,I generation,I route,I top,I itop,I base,I dest,const Byte* mem){
        if(!window(field)) return;
        if(!group || !key || !generation) bad=true;
        I n=0,match=0;
        const auto before=inputs.size();
        if(key==0x1235F1D42799E4F2ull && base<1024){
            std::uint16_t size;
            std::memcpy(&size,mem+base*16,2);
            n=I(size)-32768u;
            if(n>=2 && n<=64 && base+1+2*n<=1024){
                copy(leaf,mem+base*16,(1+2*n)*16);
                for(I i=base;i<base+1+2*n;){
                    const I from=i,id=owner[i];
                    const bool equal=id && !std::memcmp(expanded.data()+i*16,mem+i*16,16);
                    do {++i;} while(i<base+1+2*n && owner[i]==id &&
                        bool(id && !std::memcmp(expanded.data()+i*16,mem+i*16,16))==equal);
                    inputs.push_back({programs.size()+1,id,from,i-from,equal});
                    if(equal) match+=i-from;
                }
            }
        }
        programs.push_back({field,group,scheduled,pc,key,generation,route,top,itop,base,dest,n,match,before,now()});
    }
    void issue(I address){
        if(!window(field)) return;
        if(!group || programs.empty() || pending || kick) bad=true;
        kicks.push_back({field,programs.size(),address,now(),0,0,0});
        pending=kicks.size();
    }
    void deliver(I first,I count,bool ended){
        if(!window(field)) return;
        if(!pending || kick || !ended || !count){bad=true;return;}
        kick=pending;
        pending=0;
        auto& row=kicks[kick-1];
        if(first!=(row[2]&1023u)) bad=true;
        row[4]=programs.size();
        row[5]=count;
        row[6]=now();
    }
    void send(const Byte* data,I count){
        if(!window(field)) return;
        if(!kick || kicks[kick-1][5]!=count){bad=true;return;}
        copy(sent,data,count*16);
        kick=0;
    }
    void end(){
        if(!window(field)) return;
        if(pending || kick || !group || programs.size()<group) bad=true;
        group=0;
    }
};
inline Vu vu;

struct Unpack {
    I dest,num,wl,cl;
    Byte* mem;
    Unpack(bool active,I cmd,const void* data,I words,I addr,I count,I w,I c,I mode,I mask,Byte* p):
            dest(addr),num(count),wl(w),cl(c),mem(active && window(vu.field)?p:nullptr){
        if(!mem) return;
        vu.sources.push_back({vu.field,cmd,dest,num,wl,cl,mode,mask,vu.raw.size(),words,now()});
        if(words) copy(vu.raw,data,words*4);
    }
    ~Unpack(){
        if(!mem) return;
        const auto& row=vu.sources.back();
        for(I i=0,cycle=0;i<num;++i){
            I addr=dest++&1023u;
            // A masked or filled vector can also depend on an earlier source.
            // Report such provenance as unknown rather than assume a hit.
            const bool mixed=((row[1]>>28)&1) && ((row[7]>>(8*std::min(cycle,3u)))&255u);
            vu.owner[addr]=mixed || cycle>=cl || row[6]!=0 ? 0 : I(vu.sources.size());
            std::memcpy(vu.expanded.data()+16*addr,mem+16*addr,16);
            if(++cycle>=wl){
                if(cl>=wl) dest+=cl-wl;
                cycle=0;
            }
        }
    }
};

struct Render {
    I field=0,path=0,packet=0,tag=0;
    bool bad=false;
    Rows<5> received;
    Rows<4> tags;
    Rows<19> draws;
    Rows<10> batches;
    Rows<7> submissions;
    Bytes payload;
    void marker(I f){
        field=f;
        path=0;
    }
    void message(I p,const Byte* data,I count){
        path=p;
        if(!window(field) || p!=1) return;
        received.push_back({field,count,payload.size(),tags.size(),now()});
        packet=received.size();
        tag=0;
        copy(payload,data,count*16);
    }
    void gif(U a,U b){
        if(!window(field) || path!=1) return;
        tags.push_back({field,packet,a,b});
        tag=tags.size();
    }
    template<class S> void draw(const S& s,I index,I setup){
        if(!window(field) || path!=1) return;
        if(!tag) {bad=true;return;}
        auto batch=batches.size()+1;
        if(!draws.empty()){
            auto& prev=draws.back();
            if(prev[1]==tag && prev[2]==batch && prev[3]+prev[4]==index && prev[5]==setup){
                ++prev[4];
                return;
            }
        }
        U attr=s.prmodecont&1?s.prim:s.prmode;
        const auto& c=s.ctx[(attr>>9)&1];
        draws.push_back({field,tag,batch,index,1,setup,s.prim,s.prmode,s.prmodecont,c.test,
                         c.alpha,c.frame,c.zbuf,c.tex0,c.tex1,c.clamp,s.pabe,s.scanmsk,c.fba});
    }
    template<class L> void lists(U serial,I command,const L& data){
        if(!window(field)) return;
        for(auto it=batches.rbegin();it!=batches.rend() && (*it)[1]==serial;++it){
            auto& b=*it;
            if(b[2]!=command) continue;
            if(b[8]) bad=true;
            b[6]=data.tiles;b[7]=data.total;b[8]=data.words;b[9]=data.strips;
            return;
        }
        bad=true;
    }
    void submit(U serial,I commands,I raster,I words,I shapes,U begin){
        if(window(field)) submissions.push_back({field,serial,commands,raster,words,shapes,now()-begin});
    }
};
inline Render render;

inline bool finish(const std::string& folder){
    bool ok=!vu.bad && !render.bad && !vu.pending && !vu.kick && !vu.group && !vu.kicks.empty() &&
        vu.kicks.size()==render.received.size() && vu.sent==render.payload && !render.draws.empty();
    if(ok) for(size_t i=0;i<vu.kicks.size();++i){
        auto& p=vu.kicks[i];auto& r=render.received[i];
        if(p[0]!=r[0] || p[5]!=r[1] || !p[6] || p[6]>r[4]) ok=false;
    }
    std::ofstream out(folder+"/wrc-lineage.bin",std::ios::binary);
    auto write=[&](const auto& data){
        U h[]={data.size(),sizeof(data[0])};
        out.write(reinterpret_cast<const char*>(h),sizeof h);
        if(!data.empty()) out.write(reinterpret_cast<const char*>(data.data()),h[0]*h[1]);
    };
    const I header[]={0x31435257,1,14320,14460,8,12,vu.checked,0};
    out.write(reinterpret_cast<const char*>(header),sizeof header);
    write(vu.sources);write(vu.starts);write(vu.programs);write(vu.inputs);write(vu.kicks);
    write(render.received);write(render.tags);write(render.draws);write(render.batches);
    write(render.submissions);write(vu.raw);write(vu.leaf);
    out.close();
    std::ofstream gif(folder+"/wrc-path1.bin",std::ios::binary);
    gif.write(reinterpret_cast<const char*>(render.payload.data()),render.payload.size());
    gif.close();
    ok=ok && out && gif;
    std::fprintf(stderr,"[wrc-trace] sources=%zu starts=%zu programs=%zu inputs=%zu kicks=%zu received=%zu "
        "tags=%zu draws=%zu batches=%zu submits=%zu vif_bytes=%zu leaf_bytes=%zu gif_bytes=%zu checked=%u vu_error=%d gs_error=%d invalid=%d\n",
        vu.sources.size(),vu.starts.size(),vu.programs.size(),vu.inputs.size(),vu.kicks.size(),render.received.size(),
        render.tags.size(),render.draws.size(),render.batches.size(),render.submissions.size(),
        vu.raw.size(),vu.leaf.size(),render.payload.size(),vu.checked,vu.bad,render.bad,!ok);
    return ok;
}
}
