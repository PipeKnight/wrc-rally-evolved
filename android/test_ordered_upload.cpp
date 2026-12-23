// Build against each private backend with -ffunction-sections -fdata-sections
// and -Wl,--gc-sections. Use its CPU GS address tables, not a second bit spread.
#include "gs/gs.cpp"
#include "ordered_upload.hpp"
#include <array>
#include <cassert>

using Run=ordered_strip::UploadRun;
using U=Run::U;
using Record=std::array<U,16>;

static void rectangles(U format){
    using namespace ps2::gs;
    const U ph=format?64:32;
    const U bytes=format?2:4;
    for(U bw:{1u,2u,7u,32u,63u}){
        std::array<U,2048> maximum{};
        unsigned halves=0;
        for(U y=0;y<2048;++y){
            U last=0;
            for(U x=0;x<std::min(2048u,bw*64);++x){
                const U address=page_address(0,bw,x,y,64,ph)+
                    (format?g_off16[y%ph][x%64]:g_off32[y%ph][x%64]);
                assert(address%bytes==0);
                halves|=1u<<((address/2)&1u);
                last=std::max(last,(address+bytes+255)/256);
                // Maximum of all bytes touched by [0,x] x [0,y], before wrap.
                const U extent=maximum[x]=std::max(maximum[x],last);
                Record record{0,bw,format,0,0,x+1,0,(x+1)*(y+1),17,0,bytes*8};
                auto s=Run::span(record.data());
                assert(!s.lo && s.hi==(extent<=16384?extent:0));
                if(extent>16384) continue;
                record[0]=16384-extent;
                record[10]|=0x80000000u;
                s=Run::span(record.data());
                assert(s.lo==record[0] && s.hi==16384);
                ++record[0];
                assert(!Run::span(record.data()).hi);
            }
        }
        assert(halves==(format?3u:1u));
    }
}

int main(){
    ps2::gs::build_tables();
    rectangles(0);
    rectangles(2);
    const Record r{0,1,0,0,0,16,0,256,123,0,32};
    for(auto [word,value]:std::initializer_list<std::pair<U,U>>{
            {0,16381},{1,0},{1,64},{2,1},{2,10},{2,48},{3,8},{4,8},{5,0},{5,65},
            {6,1},{7,0},{7,255},{7,16*2049},{9,4},{10,16}}){
        Record bad=r;
        bad[word]=value;
        assert(!Run::span(bad.data()).hi);
    }
    Run run;
    std::array<U,17*16> batch{};
    for(U i=0;i<17;++i){
        std::copy(r.begin(),r.end(),batch.begin()+16*i);
        batch[16*i]=4*i;
    }
    auto add=[&](U i,U n=1,bool adjacent=true){return run.append(batch.data()+16*i,n,adjacent);};
    assert(!add(0,12) && add(12,4) && run.used==16);
    assert(!add(16) && run.used==1);
    assert(!add(0,17) && run.used==0);
    assert(!add(0,4) && add(4,4));
    // The second record of a new dispatch conflicts with the first old one.
    // Keep the entire new dispatch together as the next potential prefix.
    batch[16*9]=3;
    assert(!add(8,2) && run.used==2);
    assert(!add(0) && add(2));
    assert(!add(3,1,false) && run.used==1);
    batch[16*5+9]=4;
    assert(!add(4,2) && !run.used && !add(6));
    assert(!add(0,0) && !run.used);
    std::puts("CT32/CT16 CPU block bounds, VRAM end, wrap and command barriers passed");
}
