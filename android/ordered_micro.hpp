// Included in the private GS translation unit. Check the real shader and the
// real PACKED decoder in a fresh process without reading a game or a capture.
#pragma once
#include <bit>
namespace ps2::gs::gpu { bool micro_batch(unsigned,unsigned); }
namespace ordered_strip {
namespace gs=ps2::gs;
namespace gpu=ps2::gs::gpu;

bool micro(){
    std::fprintf(stderr,"[ordered-suite] version=22\n");
    // Exercise asynchronous placement even without the live render ring.
    setenv("PS2_TILE_THREAD","2",1);
    setenv("PS2_GS","gpu",1);
    setenv("PS2_GPU_BACKEND","vulkan",1);
    setenv("PS2_SCALE","1",1);
    setenv("PS2_GPU_SUBMIT_THREAD","0",1);
    setenv("PS2_PILOT_NATIVE32","1",1);
    gs::reset();
    if(gpu::mode()!=gpu::Mode::primary || gpu::has_surface() || gs::queue::active()) return false;
    constexpr u32 bg=0x5a402010,red=0x402030b0,blue=0x40b03020;
    constexpr u32 z32=0x80000000,z24=0xa5800000;
    constexpr u32 ge=0x50000,gt=0x70000;
    std::vector<u32> memory(1<<20,0x5691ca27),palette(512,0x13572468),actual,clut;
    std::fill_n(memory.begin(),2048,bg);
    std::fill_n(memory.begin()+2048,2048,z32);
    std::fill_n(memory.begin()+4096,2048,z24);
    memory[6144]=red;
    memory[6145]=blue;
    gpu::write_state(memory,1,palette);
    gs::write(0x1a,1);
    gs::write(0x18,0x010000000100ull);
    gs::write(0x46,1);
    gs::write(0x42,0x44);
    int cases=0;
    auto verify=[&](int pass){
        u32 scale=0;
        gpu::read_state(actual,scale,clut);
        if(scale!=1 || actual.size()!=memory.size() || clut!=palette) return false;
#ifdef TOCA_RGB_CHECK
        // Only the unquantized Columns differential writes this CT32
        // page. Integer, ordering and alpha/depth fixtures stay exact.
        if(pass==59){
            constexpr unsigned first=3584*64,bytes=first*4;
            ordered_rgb::Delta delta;
            const auto bad=delta.plane(reinterpret_cast<const std::uint8_t*>(&memory[first]),
                                       reinterpret_cast<const std::uint8_t*>(&actual[first]),bytes);
            if(bad!=bytes || std::memcmp(memory.data(),actual.data(),bytes) ||
               std::memcmp(memory.data()+2*first,actual.data()+2*first,memory.size()*4-2*bytes)) return false;
            std::fprintf(stderr,"[column-rgb-v2] pixels=%u outside=%u max=%u\n",
                         delta.pixels,delta.outside,delta.maximum);
            return true;
        }
#endif
        for(unsigned j=0;j<memory.size();++j){
            if(actual[j]==memory[j]) continue;
            std::fprintf(stderr,"[micro-error] pass=%d word=%u expected=%08x actual=%08x\n",pass,j,memory[j],actual[j]);
            return false;
        }
        return true;
    };
    auto blend=[](u32 dst,u32 src){
        // All channels in this fixture are even; GS coefficient 64/128.
        return (src&0xff000000u)+(((src&0xfefefeu)+(dst&0xfefefeu))>>1);
    };
    auto test=[&](u32 z,u32 a,u32 b,u32 test,u32 expected,u32 depth,u32 mask=0,
                  bool narrow=false,bool zmask=false,bool mix=false,int edge=2,int split=0){
        const u32 x=cases%8,y=cases/8;
        const u32 word=(x&1)|((y&1)<<1)|((x&6)<<1)|((y&6)<<3);
        ++cases;
        memory[word]=expected;
        memory[(narrow?4096:2048)+(word^1536)]=depth;
        gs::write(0x40,u64(x)*0x10001ull+(u64(y)*0x1000100000000ull));
        gs::write(0x47,test);
        gs::write(0x4c,0x10000ull|(u64(mask)<<32));
        gs::write(0x4e,(narrow?0x01000002ull:1ull)|(u64(zmask)<<32));
        const auto prim=4|(mix?64:0);
        gs::write(0x00,prim);
        Word w[12]{};
        auto vertex=[&](int i,int dx,int dy,u32 c){
            w[i*3].v[2]=0x3f800000;
            for(int j=0;j<4;++j) w[i*3+1].v[j]=(c>>(j*8))&255;
            w[i*3+2]={{256+x*16+dx,256+y*16+dy,z,i<2?32768u:0u}};
        };
        auto send=[&](int n){
            gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),3*n,0x512,3,0);
        };
        vertex(0,-32,-32,a);
        vertex(1,edge==2?64:32+edge,-32,a);
        vertex(2,edge==2?-32:-32+edge,edge==2?64:32,a);
        if(!b){send(3);return;}
        if(split){
            send(3);
            if(split==2) gpu::probe_submit();
            gs::write(0x00,prim);
            vertex(2,-32,64,b);
            send(3);
        }else{
            vertex(3,edge==2?-32:32,edge==2?-32:32,b);
            send(4);
        }
    };
    for(unsigned alpha:{104u,105u,106u}){
        const u32 src=(red&0xffffff)|(alpha<<24);
        for(unsigned atst:{5u,6u}){
            const bool pass=atst==5?alpha>=105:alpha>105;
            test(z32+1,src,0,ge|1|(atst<<1)|(105<<4),pass?src:bg,pass?z32+1:z32);
        }
    }
    for(u32 z:{z32-1,z32,z32+1}){
        test(z,blue,0,ge,z>=z32?blue:bg,std::max(z32,z));
        test(z,red,0,gt,z>z32?red:bg,std::max(z32,z));
    }
    for(int split=0;split<3;++split){
        for(bool reverse:{false,true}){
            const u32 a=reverse?blue:red,b=reverse?red:blue;
            test(z32+1,a,b,ge,b,z32+1,0,false,false,false,2,split);
            test(z32+1,a,b,gt,a,z32+1,0,false,false,false,2,split);
            test(z32+1,a,b,ge,blend(blend(bg,a),b),z32+1,0,false,false,true,2,split);
        }
    }
    for(int shift:{-1,0,1})
        test(z32+1,red,blue,ge,blend(bg,shift>0?red:blue),z32+1,0,false,false,true,shift);
    for(u32 mask:{0x0000ff00u,0xff000000u,0xf00ff00fu,0xffffffffu})
        test(z32+1,red,0,ge,(red&~mask)|(bg&mask),z32+1,mask);
    test(z32+1,red,0,ge,red,z32,0,false,true);
    if(!verify(1)) return false;
    test(0x800001,red,0,gt,red,z24+1,0,true);
    test(0x800000,blue,0,gt,bg,z24,0,true);
    test(0x800000,blue,0,ge,blue,z24,0,true);
    test(0x800001,blue,0,ge,blue,z24,0,true,true);
    if(!verify(2)) return false;
    // Switch back to Z32. The prior color/Z24 target and guard words must
    // survive both the new submission and a separate consumer download.
    test(z32+1,red,0,gt,red,z32+1);
    if(!verify(3)) return false;
    std::fill(actual.begin(),actual.end(),0);
    gpu::download(reinterpret_cast<std::uint8_t*>(actual.data()));
    if(actual!=memory) return false;
    std::fprintf(stderr,"[micro] cases=%d comparisons=4 words=%zu invalid=0\n",cases,memory.size());
    // CT24 at page 3, 2x2. At (1,.5), MMAG blends the top row, MMIN
    // chooses the second texel. Both use TEXA 64 and MODULATE by 128.
    gs::write(0x06,96ull|(1ull<<14)|(1ull<<20)|(1ull<<26)|(1ull<<30)|(1ull<<34));
    gs::write(0x14,0x20);
    gs::write(0x08,5);
    gs::write(0x3b,64);
    gs::write(0x4c,0x10000);
    gs::write(0x4e,0x01000002);
    auto add=[](u32 dst,u32 src){ return src+((dst&0xfefefeu)>>1); };
    const auto prior=specialized_prims;
    for(unsigned j=0;j<4;++j){
        const u32 x=j,y=6;
        const u32 word=(x&1)|((x&6)<<1)|((y&6)<<3);
        const bool point=j&1, additive=j>=2;
        const u32 tex=point?blue:0x40683068;
        memory[word]=additive?add(bg,tex):blend(bg,tex);
        // AFAIL=FB_ONLY for alpha == 64, write Z for alpha > 63.
        if(j) memory[4096+(word^1536)]=z24+1;
        gs::write(0x40,u64(x)*0x10001ull+(u64(y)*0x1000100000000ull));
        gs::write(0x47,additive?0x5800c:0x5900d|((64-j)<<4));
        gs::write(0x42,additive?9:0x44);
        gs::write(0,4|8|16|64);
        Word w[9]{};
        for(unsigned k=0;k<3;++k){
            w[3*k]={{point?0x3e800000u:0x3f000000u,point?0x3e000000u:0x3e800000u,
                     point?0x3f000000u:0x3f800000u,0}};
            w[3*k+1]={{128,128,128,128}};
            w[3*k+2]={{256+16*x+(k==1?64:-32),256+16*y+(k==2?64:-32),0x800001,k<2?32768u:0u}};
        }
        gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),9,0x512,3,0);
    }
    if(!verify(4) || (base_shader() && specialized_prims-prior!=4)) return false;
    std::fprintf(stderr,"[material-test] cases=4 comparisons=1 words=%zu specialized=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(specialized_prims-prior));
    // Load two different 256-entry palettes while repeatedly sampling a
    // direct texture. The indexed draws must see their own CLUT; the CT24
    // draws must see their own TEXA even when the CLUT slot can be ignored.
    std::fill_n(memory.begin()+8192,2048,red);
    std::fill_n(memory.begin()+12288,2048,blue);
    gpu::write_state(memory,1,palette);
    gs::write(0x14,0);
    gs::write(0x47,ge);
    const auto reused=direct_reuses;
    for(unsigned i=0;i<6;++i){
        const bool indexed=i%3==0;
        const u32 x=i,y=7;
        const u32 word=(x&1)|2u|((x&6)<<1)|((y&6)<<3);
        const u64 tex0=indexed ? 160ull|(2ull<<14)|(19ull<<20)|((i?192ull:128ull)<<37)|(1ull<<61)
                               : 96ull|(1ull<<14)|(1ull<<20);
        const u32 ta=i%3==2 ? 80 : 64;
        gs::write(0x06,tex0|(1ull<<26)|(1ull<<30)|(1ull<<34));
        gs::write(0x3b,ta);
        gs::write(0x40,u64(x)*0x10001ull+(u64(y)*0x1000100000000ull));
        memory[word]=indexed ? (i?blue:red) : ((red&0xffffffu)|(ta<<24));
        memory[4096+(word^1536)]=z24+1;
        for(int j=0;j<16;++j){
            gs::write(0,4|8|16);
            Word w[9]{};
            for(unsigned k=0;k<3;++k){
                w[3*k]={{0,0,0x3f800000u,0}};
                w[3*k+1]={{128,128,128,128}};
                w[3*k+2]={{256+16*x+(k==1?64:-32),256+16*y+(k==2?64:-32),0x800001,k<2?32768u:0u}};
            }
            gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),9,0x512,3,0);
        }
    }
    std::fill_n(palette.begin(),256,blue);
    if(!verify(5) || direct_reuses-reused!=(reuse()?2u:0u)) return false;
    std::fprintf(stderr,"[decode-test] samples=96 slots=2 cross_slot=%llu invalid=0\n",
                 (unsigned long long)(direct_reuses-reused));
    if(ring_trial() && ring.loads){
        // The three draws address the same physical CLUT slot in different
        // generations. The first draw must finish reading red before blue
        // overwrites it. A second full ring must force a real submission.
        const auto loads=ring.loads,cuts=ring.cuts,deferred=ring.deferred;
        for(u32 i=0;i<4097;++i){
            const u32 bp=i>=2048 && i<4096 ? 192 : 128;
            const u64 tex0=160ull|(2ull<<14)|(19ull<<20)|(1ull<<26)|(1ull<<30)|
                           (1ull<<34)|(u64(bp)<<37)|(1ull<<61);
            gs::write(6,tex0);
            if(i%2048) continue;
            const u32 x=i/2048,y=6,word=(x&1)|((x&6)<<1)|((y&6)<<3);
            gs::write(0x40,u64(x)*0x10001ull+(u64(y)*0x1000100000000ull));
            gs::write(0,4|8|16);
            Word w[9]{};
            for(u32 k=0;k<3;++k){
                w[3*k]={{0,0,0x3f800000u,0}};
                w[3*k+1]={{128,128,128,128}};
                w[3*k+2]={{256+16*x+(k==1?64:-32),256+16*y+(k==2?64:-32),0x800002,k<2?32768u:0u}};
            }
            gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),9,0x512,3,0);
            memory[word]=bp==128 ? red : blue;
            memory[4096+(word^1536)]=z24+2;
        }
        std::fill_n(palette.begin(),256,red);
        if(!verify(15) || ring.loads-loads!=4097 || ring.cuts-cuts!=2 ||
                ring.pending || ring.deferred-deferred!=u32(defer_ring())) return false;
        std::fprintf(stderr,"[ring-test] loads=4097 draws=3 cuts=2 deferred=%u invalid=0\n",
                     ring.deferred-deferred);
    }
    // Distinct values across wrapped VRAM and both halves of the CLUT.
    // Compute the expected state by applying each GS write in sequence.
    for(u32 j=0;j<memory.size();++j) memory[j]=0x9e3779b9u*j;
    for(u32 j=0;j<palette.size();++j) palette[j]=j^0x91ce76adu;
    gpu::write_state(memory,1,palette);
    auto load=[&](u32 bp,bool full,u32 csa=0){
        gs::write(6,(u64(full?19:20)<<20)|(u64(bp)<<37)|(u64(csa)<<56)|(1ull<<61));
        for(u32 k=0;k<(full?256u:16u);++k){
            const auto idx=full ? (k&~24u)|((k&8)<<1)|((k&16)>>1) : k;
            const auto x=idx%(full?16:8),y=idx/(full?16:8);
            const auto word=(x&1)|((y&1)<<1)|((x&6)<<1)|((y&6)<<3)|((x&8)<<3)|((y&8)<<4);
            palette[(full?0:16*csa)+k]=memory[(64*bp+word)&0xfffff];
        }
    };
    const auto fast=prefix_loads,slow=prefix_fallback;
    for(u32 i=0;i<17;++i) load(73+i,false);
    if(!verify(6)) return false;
    for(u32 i=0;i<19;++i) load(i==7?16383:106+i,i==0 || i==7);
    if(!verify(7)) return false;
    for(u32 i=0;i<2051;++i) load(153+i,i%17==0);
    if(!verify(8)) return false;
    load(18,false,6);
    load(19,false,7);
    load(20,false);
    load(21,false,15);
    if(!verify(9) || (palette_width() && (prefix_loads-fast<2087 || prefix_fallback==slow ||
            prefix_loads-fast+prefix_fallback-slow!=2091))) return false;
    std::fprintf(stderr,"[clut-test] loads=2091 comparisons=4 words=%zu invalid=0\n",memory.size());
    if(mode==Taps || mode==TapsPalette || columns() || mode==TapsLanes || mode==TapsInset || mode==TapsOverlay){
        // The last full load wraps VRAM. After two ring cuts, entries
        // 16..255 must still contain its colors, not the initial palette.
        const auto start=ring.loads,cuts=ring.cuts;
        const auto before=prefix_loads,groups=prefix_groups,fallback=prefix_fallback;
        for(u32 j=0;j<4101;++j)
            load(j==2045 ? 16383 : 3100+j,j==0 || j==2045);
        const auto expect=mode==TapsPalette ? 4101u : 0u;
        if(!verify(33) || ring.loads-start!=4101 || ring.cuts-cuts!=2 || ring.deferred ||
           prefix_loads-before!=expect || prefix_groups-groups!=expect || prefix_fallback!=fallback) return false;
        std::fprintf(stderr,"[inherit-test] loads=4101 cuts=2 partial=4099 comparisons=1 words=%zu groups=%u invalid=0\n",
                     memory.size(),expect);
    }
    // Sample all in-page offsets, including page crossings and the repeat
    // seam. One sprite after write_state cannot reuse a decoded texture.
    // The CPU GS supplies the independent table-based address reference.
    constexpr u32 bp=64*32+3,bw=6,side=256;
    for(u32 j=0;j<palette.size();++j) palette[j]=0x9e3779b9u*(j+17);
    for(u32 psm:{19u,20u}){
        const u32 csa=psm==20 ? 11 : 0;
        std::memcpy(gs::memory(),memory.data(),memory.size()*4);
        gpu::write_state(memory,1,palette);
        const auto selected=batches.selected;
        gs::write(0x4c,4ull<<16);
        gs::write(0x4e,32ull|(1ull<<32));
        gs::write(0x40,(255ull<<16)|(255ull<<48));
        gs::write(0x47,0x30000);
        gs::write(0x08,0);
        gs::write(0x14,0x20);
        gs::write(0x06,bp|(u64(bw)<<14)|(u64(psm)<<20)|(8ull<<26)|(8ull<<30)|
                  (1ull<<34)|(1ull<<35)|(u64(csa)<<56));
        gs::write(0,6|16|256);
        for(u64 edge:{0ull,4096ull}){
            gs::write(3,(edge+12)|((edge+20)<<16));
            gs::write(5,(edge+256)|((edge+256)<<16));
        }
        auto tex=[&](u32 x,u32 y){
            return palette[16*csa+gs::read_pixel(psm,bp,bw,x&255,y&255)];
        };
        for(u32 y=0;y<side;++y) for(u32 x=0;x<side;++x){
            const u32 a=tex(x,y),b=tex(x+1,y),c=tex(x,y+1),d=tex(x+1,y+1);
            u32 value=0;
            for(u32 bit=0;bit<32;bit+=8){
                auto channel=[&](u32 v){return (v>>bit)&255;};
                value|=((3*channel(a)+channel(b)+9*channel(c)+3*channel(d)+8)>>4)<<bit;
            }
            memory[gs::address32(0,4,x,y)/4]=value;
        }
        if(!verify(psm-9) || (lean() && batches.selected!=selected+1)) return false;
    }
    std::fprintf(stderr,"[taps-test] t8=65536 t4=65536 comparisons=2 words=%zu invalid=0\n",memory.size());
    // Two uniform indexed levels. K=0/1/0.5 selects red/blue/their midpoint.
    // Each batch ends before the next, including transitions to ordinary
    // raster for the two unsupported framebuffer/alpha combinations.
    std::fill_n(memory.begin(),2048,bg);
    std::fill_n(memory.begin()+4096,2048,z24);
    std::fill_n(memory.begin()+10240,2048,0);
    std::fill_n(memory.begin()+12288,2048,0x11111111u);
    palette[0]=red;
    palette[1]=palette[17]=blue;
    gpu::write_state(memory,1,palette);
    gs::write(0x34,192ull|(2ull<<14));
    gs::write(0x08,5);
    gs::write(0x3b,0x80000000u);
    const auto picked=indexed_prims;
    for(u32 j=0;j<10;++j){
        const u32 x=j,y=0;
        const bool mix=j>=4 && j<=7,highlight=j==3,keep=j==1,fb_only=j==8;
        const u32 mask=highlight || j==5 ? 0u : j==9 ? 0xff00u : 0xff000000u;
        const u32 eq=j==5?0x46:j==6?0x48:0x44;
        const u32 psm=j&1 ? 20u : 19u;
        const u32 k=j%3==0 ? 0 : j%3==1 ? 16 : 8;
        const u32 tex=k==16?blue:k==8?0x40683068u:red;
        const bool tcc=j!=7;
        gs::write(0x06,160ull|(2ull<<14)|(u64(psm)<<20)|(4ull<<26)|(4ull<<30)|
                  (u64(tcc)<<34)|(u64(highlight?3:0)<<35));
        gs::write(0x14,(k==8?0x165ull:0x125ull)|(u64(k)<<32));
        gs::write(0x47,0x5800c|(highlight || !tcc?0:1)|((keep || fb_only?64:63)<<4)|(fb_only?0x1000:0));
        gs::write(0x42,eq);
        gs::write(0x4c,0x10000ull|(u64(mask)<<32));
        gs::write(0x4e,0x01000002ull|(u64(mix)<<32));
        gs::write(0x40,u64(x)*0x10001ull);
        gs::write(0,4|8|16|(mix?64:0));
        Word w[9]{};
        for(unsigned i=0;i<3;++i){
            w[3*i]={{0x3e800000u,0x3e800000u,0x3f800000u,0}};
            w[3*i+1]={{128,128,128,128}};
            w[3*i+2]={{256+16*x+(i==1?64:-32),256+16*y+(i==2?64:-32),0x800001,i<2?32768u:0u}};
        }
        gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),9,0x512,3,0);
        gpu::probe_submit();
        if(keep) continue;
        u32 value=tex&0xff000000u;
        for(u32 bit=0;bit<24;bit+=8){
            const int dst=(bg>>bit)&255,src=(tex>>bit)&255;
            int c=src+(highlight?128:0);
            if(mix) c=dst+((((eq==0x46?0:src)-(eq==0x48?0:dst))*(tcc?64:128))>>7);
            value|=u32(std::clamp(c,0,255))<<bit;
        }
        const auto word=gs::address32(0,1,x,y)/4;
        memory[word]=(value&~mask)|(bg&mask);
        if(!mix && !fb_only) memory[4096+(word^1536)]=z24+1;
    }
    if(!verify(12) || indexed_prims-picked!=(indexed_mip()?8u:0u)) return false;
    std::fprintf(stderr,"[indexed-test] cases=10 comparisons=1 words=%zu specialized=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(indexed_prims-picked));
    // Adjacent MOBILE32 dispatches in one command buffer. A bool pipeline key
    // aliases selectors 1 and 2, even though each works in isolation.
    auto triangle=[](u32 x,u32 y,float s,float t,float q,u32 z,u32 color=0x80808080u){
        gs::write(0x40,u64(x)*0x10001ull+u64(y)*0x1000100000000ull);
        Word w[9]{};
        for(unsigned i=0;i<3;++i){
            w[3*i]={{std::bit_cast<u32>(s),std::bit_cast<u32>(t),std::bit_cast<u32>(q),0}};
            for(u32 j=0;j<4;++j) w[3*i+1].v[j]=(color>>(j*8))&255u;
            w[3*i+2]={{256+16*x+(i==1?96:-32),256+16*y+(i==2?96:-32),z,i<2?32768u:0u}};
        }
        gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),9,0x512,3,0);
    };
    const auto before=indexed_prims;
    gs::write(0x42,0x44);
    gs::write(0x4e,0x01000002);
    u32 count=0;
    for(u32 key:{0u,1u,2u,1u,2u,0u}){
        const u32 x=count,y=1;
        const u32 mask=key==1?0xff00u:key==2?0xff000000u:0u;
        gs::write(0x06,160ull|(2ull<<14)|(19ull<<20)|(4ull<<26)|(4ull<<30)|(1ull<<34));
        gs::write(0x14,key ? 0x125ull|(16ull<<32) : 0x20ull);
        gs::write(0x47,key?0x5800d:0x5900d);
        gs::write(0x4c,0x10000ull|(u64(mask)<<32));
        gs::write(0,4|8|16|(key?0:64));
        triangle(x,y,.25f,.25f,1.f,0x800001);
        if(!gpu::micro_batch(++count,key)) return false;
        const u32 word=gs::address32(0,1,x,y)/4;
        memory[word]=key ? (blue&~mask)|(bg&mask) : blend(bg,red);
        memory[4096+(word^1536)]=z24+1;
    }
    if(!verify(13) || indexed_prims-before!=(indexed_mip()?2u:0u)) return false;
    // A nonuniform, three-level texture. The independent CPU reference uses
    // table-based addressing and integer weights in sixteenths. TH reaches
    // zero before TW, so level 2 must rescale the normalized T separately.
    for(u32 j=10240;j<16384;++j) memory[j]=0x9e3779b9u*j+(j>>4);
    for(u32 j=0;j<palette.size();++j) palette[j]=0x71a1b593u*(j+3);
    std::memcpy(gs::memory(),memory.data(),memory.size()*4);
    gpu::write_state(memory,1,palette);
    gs::write(0x34,192ull|(2ull<<14)|(224ull<<20)|(2ull<<34));
    gs::write(0x4c,0xff00000000010000ull);
    const auto start=indexed_prims;
    u32 samples=0,passed=0;
    for(u32 fmt:{19u,20u}) for(u32 filter:{2u,3u,4u,5u}) for(u32 wrap=0;wrap<4;++wrap){
        const u32 csa=fmt==20 ? 7 : 0;
        const int mn=wrap==3?5:3,mx=wrap==3?8:12;
        gs::write(0x06,160ull|(2ull<<14)|(u64(fmt)<<20)|(4ull<<26)|(1ull<<30)|(1ull<<34)|(u64(csa)<<56));
        gs::write(0x08,wrap*5ull|(u64(mn)<<4)|(u64(mx)<<14)|(1ull<<34));
        for(int lod:{-1,0,1,7,8,9,15,16,17,23,24,25,31,32,33,96}){
            const u32 x=samples%64,y=2+samples/64;
            const bool dynamic=samples&1;
            const float q=dynamic ? -.5f : 1.f;
            const int k=dynamic ? lod-16 : lod;
            const int s=samples&2 ? 67 : -5,t=samples&4 ? -1 : 9;
            const u32 ref=samples&8 ? 128 : 0;
            gs::write(0x14,(dynamic?0ull:1ull)|0x28ull|(u64(filter)<<6)|(u64(k&4095)<<32));
            gs::write(0x47,0x5800d|(ref<<4));
            gs::write(0,4|8|16);
            triangle(x,y,q*s/64,q*t/8,q,0x800001);
            ++samples;
            const bool linear=lod<=0 || filter>=4;
            auto level=[&](int n){
                auto coord=[&](int v,int size,int a,int b){
                    if(wrap==0) return v&(size-1);
                    if(wrap==1) return std::clamp(v,0,size-1);
                    if(wrap==2) return std::clamp(v,a>>n,b>>n);
                    return (v&(a>>n))|(b>>n);
                };
                const int width=16>>n,height=std::max(1,2>>n);
                const int u=(4*s>>n)-(linear?8:0),v=t*height*2-(linear?8:0);
                auto texel=[&](int i,int j){
                    const int a=coord((u>>4)+i,width,mn,mx),b=coord((v>>4)+j,height,0,1);
                    return palette[16*csa+gs::read_pixel(fmt,160+32*n,2,a,b)];
                };
                if(!linear) return texel(0,0);
                u32 color=0;
                for(int bit=0;bit<32;bit+=8){
                    u32 sum=128;
                    for(int i=0;i<2;++i) for(int j=0;j<2;++j){
                        const int wx=i?(u&15):16-(u&15),wy=j?(v&15):16-(v&15);
                        sum+=wx*wy*((texel(i,j)>>bit)&255);
                    }
                    color|=(sum>>8)<<bit;
                }
                return color;
            };
            const int l=std::clamp(lod,0,32),n=(l+((filter&1)?0:8))/16;
            const int frac=(filter&1)?l%16:0;
            const u32 a=level(n),b=frac?level(n+1):a;
            u32 value=0;
            for(int bit=0;bit<32;bit+=8)
                value|=((((a>>bit)&255)*(16-frac)+((b>>bit)&255)*frac+8)>>4)<<bit;
            if((value>>24)<=ref) continue;
            ++passed;
            const u32 word=gs::address32(0,1,x,y)/4;
            memory[word]=(value&0xffffffu)|(bg&0xff000000u);
            memory[4096+(word^1536)]=z24+1;
        }
    }
    if(!verify(14) || !passed || passed==samples || indexed_prims-start!=(indexed_mip()?samples:0u)) return false;
    std::fprintf(stderr,"[lod-test] samples=%u passed=%u switches=%u comparisons=2 words=%zu specialized=%llu invalid=0\n",
                 samples,passed,count-1,memory.size(),(unsigned long long)(indexed_prims-before));
    // KEEP and FB_ONLY in a single batch. A failed KEEP does not even
    // blend. A failed FB_ONLY still commits RGBA, but never changes Z.
    std::fill_n(memory.begin()+10240,2048,0);
    std::fill_n(memory.begin()+12288,2048,0x11111111u);
    palette[0]=red;
    palette[1]=palette[17]=blue;  // 0x11 is T8 index 17 or two T4 indices of 1.
    gpu::write_state(memory,1,palette);
    const auto base_start=specialized_prims,mip_start=indexed_prims,solid_start=solid_prims;
    gs::write(0x08,5);
    gs::write(0x4c,0x10000ull);
    gs::write(0x14,0x60);
    for(u32 j=0;j<6;++j){
        const bool mix=j>=2,fail=j&1,fb=j>=4;
        gs::write(0x06,160ull|(2ull<<14)|(u64(j&1?19:20)<<20)|(4ull<<26)|(4ull<<30)|(1ull<<34));
        gs::write(0x47,0x5800d|((fail?64:63)<<4)|(fb?0x1000:0));
        gs::write(0,4|8|16|(mix?64:0));
        triangle(j,10,.25f,.25f,1.f,0x800001);
        const auto word=gs::address32(0,1,j,10)/4;
        if(!fail || fb) memory[word]=mix?blend(bg,red):red;
        if(!fail) memory[4096+(word^1536)]=z24+1;
    }
    if(!gpu::micro_batch(1,mixed_alpha()?0:1)) return false;
    for(u32 j=0;j<8;++j){
        const bool tcc=j%4!=3,mix=(j&2)!=0,ate=j%4==1;
        const u32 mask=j&4?0xff000000u:0;
        gs::write(0x06,160ull|(2ull<<14)|(19ull<<20)|(4ull<<26)|(4ull<<30)|(u64(tcc)<<34));
        gs::write(0x14,0x125ull|(16ull<<32));
        gs::write(0x47,0x5800c|(ate?1:0)|(63<<4));
        gs::write(0x4c,0x10000ull|(u64(mask)<<32));
        gs::write(0,4|8|16|(mix?64:0));
        triangle(j,11,.25f,.25f,1.f,0x800001);
        const auto word=gs::address32(0,1,j,11)/4;
        const u32 c=tcc?(mix?blend(bg,blue):blue):(blue&0xffffffu)|0x80000000u;
        memory[word]=(c&~mask)|(bg&mask);
        memory[4096+(word^1536)]=z24+1;
    }
    if(!gpu::micro_batch(2,mixed_alpha()?2:1)) return false;
    // The alpha coefficient comes from FIX, not the vertex. Include a
    // negative signed difference, saturation, Z equality and masked clears.
    gs::write(0x14,0x20);
    gs::write(0x4e,0x101000002ull);
    const u32 ink=0x73c00391u;
    for(u32 j=0;j<32;++j){
        const bool subtract=j&1,always=j&2;
        const u32 z=0x800000u-(j>>2&1),fix=(j>>3)*85u;
        const u32 mask=j&8?0x0ff00ff0u:0u;
        gs::write(0x47,always?0x30000:ge);
        gs::write(0x42,(subtract?0xa1ull:0x29ull)|(u64(fix)<<32));
        gs::write(0x4c,0x10000ull|(u64(mask)<<32));
        gs::write(0,4|64|(j&16?8:0));
        triangle(j,12,0,0,1,z,ink);
        if(!always && z<0x800000) continue;
        u32 value=ink&0xff000000u;
        for(u32 bit=0;bit<24;bit+=8){
            int a=(bg>>bit)&255,b=(ink>>bit)&255;
            int c=subtract?((a-b)*int(fix)>>7):((a*int(fix)>>7)+b);
            value|=u32(std::clamp(c,0,255))<<bit;
        }
        memory[gs::address32(0,1,j,12)/4]=(value&~mask)|(bg&mask);
    }
    gs::write(0x47,0x30000);
    gs::write(0x4e,0x01000002);
    for(u32 j=0;j<2;++j){
        gs::write(0x4c,j?0xffffffff00010000ull:0x10000ull);
        gs::write(0,4);
        triangle(j,13,0,0,1,0x12345678,ink);
        const auto word=gs::address32(0,1,j,13)/4;
        if(!j) memory[word]=ink;
        memory[4096+(word^1536)]=0xa5ffffffu;
    }
    if(!gpu::micro_batch(3,solid()?3:1)) return false;
    // Wrong equation for the solid fast path: both draws must use fallback.
    gs::write(0x4c,0x10000ull);
    gs::write(0x4e,0x101000002ull);
    gs::write(0x42,0x44);
    for(u32 j=0;j<2;++j){
        gs::write(0,4|(j?64:0));
        triangle(j,14,0,0,1,0x800001,red);
        memory[gs::address32(0,1,j,14)/4]=j?blend(bg,red):red;
    }
    if(!gpu::micro_batch(4,1) || !verify(15) ||
       specialized_prims-base_start!=(mixed_alpha()?6u:0u) ||
       indexed_prims-mip_start!=(mixed_alpha()?8u:0u) ||
       solid_prims-solid_start!=(solid()?34u:0u)) return false;
    std::fprintf(stderr,"[mixed-test] cases=50 comparisons=1 words=%zu base=%llu indexed=%llu solid=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(specialized_prims-base_start),
                 (unsigned long long)(indexed_prims-mip_start),(unsigned long long)(solid_prims-solid_start));
    // Both halves of every CT16 word, adjacent texels on a self-copy,
    // fractional UV, wrapping, Z equality/rejection and saturated blend.
    // The last two draws have an unsupported mask or equation.
    gs::write(0x40,(63ull<<16)|(63ull<<48));
    gs::write(0x14,0);
    gs::write(0x08,0);
    gs::write(0x4e,0x101000004ull);
    const auto sprite_start=sprite_prims;
    for(u32 j=0;j<6;++j){
        const bool self=j==1,abe=j==2 || j==3;
        const u32 fmt=j==0?0x32:2,src=self?0:64;
        const u32 lo=j==2?127:0,hi=j==3?255:128;
        for(u32 i=0;i<12288;++i) memory[i]=0x87ab391bu*(i+3*j)+i/347;
        std::memcpy(gs::memory(),memory.data(),memory.size()*4);
        for(u32 y=0;y<64;++y) for(u32 x=0;x<64;++x)
            gs::write_pixel(0x31,128,1,x,y,0x7fffff+(x+y)%3);
        std::memcpy(memory.data(),gs::memory(),memory.size()*4);
        gpu::write_state(memory,1,palette);
        gs::write(0x4c,0x2010000ull|(u64(j==4?0x3ffe:0x3fff)<<32));
        gs::write(0x47,abe?ge:0x30000);
        gs::write(0x42,abe?0x88:j==5?0x29:j?0x44:0x48);
        gs::write(0x3b,lo|(u64(hi)<<32));
        gs::write(0x06,src|(1ull<<14)|(u64(fmt)<<20)|(6ull<<26)|(6ull<<30)|(3ull<<34));
        gs::write(0,6|16|256|(abe?64:0));
        for(u64 edge:{0ull,1024ull}){
            gs::write(3,(edge+24)|((edge+12)<<16));
            gs::write(5,(edge+256)|((edge+256)<<16)|(0x800000ull<<32));
        }
        std::array<u32,4096> texels;
        for(u32 i=0;i<4096;++i) texels[i]=gs::read_pixel(fmt,src,1,(i+1)%64,i/64);
        for(u32 i=0;i<4096;++i){
            const u32 x=i%64,y=i/64;
            if(abe && gs::read_pixel(0x31,128,1,x,y)>0x800000) continue;
            const auto t=texels[i],alpha=t&32768?hi:lo;
            auto channel=[&](u32 shift){
                u32 c=((t>>shift)&31)<<3;
                if(abe) c=std::min(255u,c*alpha/128);
                return (c>>3)<<shift;
            };
            const u32 rgba=channel(0)|channel(5)|channel(10)|((alpha>>7)<<15);
            gs::write_pixel(2,0,1,x,y,(gs::read_pixel(2,0,1,x,y)&255)|(rgba&0xff00));
        }
        std::memcpy(memory.data(),gs::memory(),memory.size()*4);
        if(!verify(16+j) || sprite_prims-sprite_start!=(sprite16()?std::min(j+1,4u):0u)) return false;
    }
    std::fprintf(stderr,"[sprite16-test] samples=24576 comparisons=6 words=%zu specialized=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(sprite_prims-sprite_start));
    // Independently address the pixels through the CPU GS. The fourth
    // transfer touches the middle of the preceding three-command run.
    const auto joined=uploads.joined,wraps=uploads.wraps;
    u32 serial=0;
    auto image=[&](u32 bp,u32 fmt,u32 w,u32 h,u32 left=0,u32 declared=0){
        gs::write(0x50,(u64(bp)<<32)|(1ull<<48)|(u64(fmt)<<56));
        gs::write(0x51,u64(left)<<32);
        gs::write(0x52,w|(u64(declared?declared:h)<<32));
        gs::write(0x53,0);
        const u32 bytes=4-fmt;
        std::vector<std::uint8_t> pixels(w*h*bytes);
        ++serial;
        for(u32 i=0;i<w*h;++i){
            const u32 v=0x791acdb3u*(i+serial*317);
            std::memcpy(pixels.data()+i*bytes,&v,bytes);
            gs::write_pixel(fmt,bp,1,left+i%w,i/w,v);
        }
        gs::write_image(pixels.data(),pixels.size()/16);
    };
    image(1600,0,16,16);
    image(1604,2,16,8);
    image(1605,0,8,8);
    image(1604,0,8,2);
    image(1605,2,8,8);
    std::memcpy(memory.data(),gs::memory(),memory.size()*4);
    if(!verify(22) || uploads.joined-joined!=(join_uploads()?3u:0u)) return false;
    // Crossing the end of VRAM, a nonzero destination and CT24 all
    // retain the original dispatch even when the base pointers differ.
    image(16383,0,16,8);
    image(0,0,8,2);
    image(1,2,8,8,8);
    image(2,0,8,8);
    image(3,1,8,8);
    image(4,0,8,8);
    // Two complete rows of an eight-row transfer. Neither neighbor may
    // merge with it, even though its actual writes occupy a disjoint block.
    image(5,0,8,2,0,8);
    image(6,0,8,8);
    std::memcpy(memory.data(),gs::memory(),memory.size()*4);
    if(!verify(23) || uploads.wraps!=wraps+1 || uploads.joined-joined!=(join_uploads()?3u:0u)) return false;
    std::fprintf(stderr,"[upload-test] records=%u comparisons=2 words=%zu wraps=1 partial=1 joined=%llu invalid=0\n",
                 serial,memory.size(),(unsigned long long)(uploads.joined-joined));
    // Sample the depth allocation as CT32 or through its upper-byte indices.
    // A wide batch gets a decode. A single wide sprite and a masked variant
    // must keep the original raster, even with the same texture coordinates.
    const auto feedback_start=promoted.batches;
    for(u32 j=0;j<4;++j){
        const bool direct=j==1;
        const u32 fmt=direct?0:0x1b,mask=j==3?0xff00u:j==0?0xff000000u:0;
        for(u32 i=0;i<8192;++i){
            memory[i]=0x593a86b5u*(i+19);
            memory[i+8192]=0xb34e9817u*(i+j+3);
        }
        for(u32 i=0;i<256;++i) palette[i]=0x2d830f25u*(i+1);
        std::memcpy(gs::memory(),memory.data(),memory.size()*4);
        gpu::write_state(memory,1,palette);
        gs::write(0x40,(127ull<<16)|(63ull<<48));
        gs::write(0x4c,0x20000ull|(u64(mask)<<32));
        gs::write(0x4e,0x101000004ull);
        gs::write(0x47,direct?ge:gt);
        gs::write(0x42,direct?0x89:1);
        gs::write(0x4a,direct);
        gs::write(0x06,128ull|(2ull<<14)|(u64(fmt)<<20)|(7ull<<26)|(6ull<<30)|
                  (1ull<<34)|(u64(!direct)<<35));
        gs::write(1,0x80808080ull);
        const u32 step=j==2?128:1;
        for(u32 x=0;x<128;x+=step){
            gs::write(0,6|16|64|256);
            for(u64 edge:{0ull,1ull}){
                const u64 u=16*(x+edge*step),v=1024*edge;
                gs::write(3,(u+24)|((v+8)<<16));
                gs::write(5,(u+256)|((v+256)<<16)|(0x800000ull<<32));
            }
        }
        for(u32 y=0;y<64;++y) for(u32 x=0;x<128;++x){
            const auto z=gs::read_pixel(0x31,128,2,x,y);
            if(direct ? z>0x800000 : z>=0x800000) continue;
            const auto raw=gs::read_pixel(fmt,128,2,(x+1)%128,y);
            const auto tex=direct?raw:palette[raw],dst=gs::read_pixel(0,0,2,x,y);
            const int a=tex>>24;
            u32 value=(tex&0xff000000u)|(direct?0x80000000u:0);
            for(u32 bit=0;bit<24;bit+=8){
                const int cd=(dst>>bit)&255,cs=direct?0:(tex>>bit)&255;
                value|=u32(std::clamp((((cd-cs)*a)>>7)+cs,0,255))<<bit;
            }
            memory[gs::address32(0,2,x,y)/4]=(dst&mask)|(value&~mask);
        }
        if(!verify(24+j) || promoted.batches-feedback_start!=(feedback()?std::min(j+1,2u):0u)){
            std::fprintf(stderr,"[micro-error] feedback=%u promotions=%llu\n",j,
                         (unsigned long long)(promoted.batches-feedback_start));
            return false;
        }
    }
    std::fprintf(stderr,"[feedback-test] samples=32768 comparisons=4 words=%zu promoted=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(promoted.batches-feedback_start));
    // Sample a decoded depth alias first, then write the same pixels with
    // MODULATE triangles. KEEP instead of FB_ONLY vetoes the second batch.
    const auto prior_prefix=prefix_sprites;
    const auto prior_promotions=promoted.batches;
    for(u32 j=0;j<2;++j){
        for(u32 i=0;i<16384;++i) memory[i]=0x593a86b5u*(i+19+j);
        std::fill_n(memory.begin()+16384,2048,red);
        std::memcpy(gs::memory(),memory.data(),memory.size()*4);
        for(u32 x=0;x<128;++x) gs::write_pixel(0x31,128,2,x,0,0x7fffff+x%3);
        std::memcpy(memory.data(),gs::memory(),memory.size()*4);
        gpu::write_state(memory,1,palette);
        gs::write(0x40,(127ull<<16)|(63ull<<48));
        gs::write(0x4c,0x20000ull);
        gs::write(0x4e,0x101000004ull);
        gs::write(0x47,ge);
        gs::write(0x42,0x89);
        gs::write(0x4a,1);
        gs::write(0x14,0);
        gs::write(0x08,0);
        gs::write(0x06,128ull|(2ull<<14)|(7ull<<26)|(6ull<<30)|(1ull<<34));
        for(u32 x=0;x<128;++x){
            gs::write(0,6|16|64|256);
            for(u64 edge:{0ull,1ull}){
                const u64 u=16*(x+edge),v=1024*edge;
                gs::write(1,0x808080ull|((edge?x*2+1:77ull)<<24));
                gs::write(3,(u+24)|((v+24)<<16));
                gs::write(5,(u+256)|((v+256)<<16)|(0x800000ull<<32));
            }
        }
        for(u32 y=0;y<64;++y) for(u32 x=0;x<128;++x){
            if(gs::read_pixel(0x31,128,2,x,y)>0x800000) continue;
            const auto tex=gs::read_pixel(0,128,2,(x+1)%128,(y+1)%64);
            const auto dst=gs::read_pixel(0,0,2,x,y);
            const u32 a=std::min(255u,(tex>>24)*(2*x+1)/128);
            u32 value=(a|128u)<<24;
            for(int bit=0;bit<24;bit+=8)
                value|=std::min(255u,((dst>>bit)&255)*a/128)<<bit;
            memory[gs::address32(0,2,x,y)/4]=value;
        }
        gs::write(0x4e,0x01000004ull);
        gs::write(0x4a,0);
        gs::write(0x42,0x44);
        gs::write(0x47,(j?0x5800d:0x5900d)|(63<<4));
        gs::write(0x14,0x20);
        gs::write(0x08,5);
        gs::write(0x3b,64);
        gs::write(0x06,256ull|(1ull<<14)|(1ull<<20)|(1ull<<26)|(1ull<<30)|(1ull<<34));
        for(u32 x=0;x<128;++x){
            gs::write(0,4|8|16|64);
            triangle(x,0,.25f,.25f,1.f,0x800002);
            auto& dst=memory[gs::address32(0,2,x,0)/4];
            u32 value=red&0xff000000u;
            for(int bit=0;bit<24;bit+=8) value|=((((dst>>bit)&255)+((red>>bit)&255))/2)<<bit;
            dst=value;
            auto& depth=memory[(gs::address32(128,2,x,0)/4)^1536];
            depth=(depth&0xff000000u)|0x800002u;
        }
        if(!verify(28+j) || prefix_sprites-prior_prefix!=((prefix_modulate() || tour())?128u:0u) ||
           (feedback() && promoted.batches-prior_promotions!=j+1)){
            std::fprintf(stderr,"[micro-error] prefix=%u sprites=%llu\n",j,
                         (unsigned long long)(prefix_sprites-prior_prefix));
            return false;
        }
    }
    std::fprintf(stderr,"[prefix-test] samples=16640 comparisons=2 words=%zu sprites=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(prefix_sprites-prior_prefix));
    // The same material pipeline must also handle triangle-only draws.
    // Cross the 64-primitive threshold, then veto a whole eligible batch
    // with one masked pixel. Exercise passing and failing KEEP and FB_ONLY.
    const auto prior_tour=tour_prims;
    palette[0]=red;
    for(u32 j=0;j<3;++j){
        std::fill_n(memory.begin(),8192,bg);
        std::fill_n(memory.begin()+8192,8192,z24);
        std::fill_n(memory.begin()+16384,2048,0);
        gpu::write_state(memory,1,palette);
        gs::write(0x14,0x60);
        const u32 n=j==0?64:j==1?65:128;
        for(u32 x=0;x<n;++x){
            const bool fb=x&4,mix=fb || (x&1),fail=x&2;
            const u32 mask=j==2 && x==127?0xff000000u:0;
            gs::write(0x4c,0x20000ull|(u64(mask)<<32));
            gs::write(0x06,256ull|(2ull<<14)|(u64(x&8?19:20)<<20)|(4ull<<26)|(4ull<<30)|(1ull<<34));
            gs::write(0x47,0x5800d|((fail?64:63)<<4)|(fb?0x1000:0));
            gs::write(0,4|8|16|(mix?64:0));
            triangle(x,1,.25f,.25f,1.f,0x800001);
            const auto word=gs::address32(0,2,x,1)/4;
            if(!fail || fb) memory[word]=((mix?blend(bg,red):red)&~mask)|(bg&mask);
            if(!fail) memory[8192+(word^1536)]=z24+1;
        }
        if(!verify(30+j) || tour_prims-prior_tour!=(tour() && j?65u:0u)){
            std::fprintf(stderr,"[micro-error] tour=%u prims=%llu\n",j,
                         (unsigned long long)(tour_prims-prior_tour));
            return false;
        }
    }
    std::fprintf(stderr,"[tour-test] samples=257 comparisons=3 words=%zu selected=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(tour_prims-prior_tour));
    // Three columns, a partially used last dispatch row, distinct final
    // colors and depths, and Z24 ending at the last word of VRAM. A single
    // masked channel or one clipped scanline must keep the original shader.
    const auto prior_sweep=sweep_pages;
    for(u32 j=0;j<3;++j){
        for(u32 i=0;i<memory.size();++i) memory[i]=0x572a937du+i*0x1397b9u;
        gpu::write_state(memory,1,palette);
        gs::write(0x18,0x010000000100ull);
        gs::write(0x47,0x30000);
        gs::write(0x4e,0x01000000u+476);
        gs::write(0x14,0x20);
        gs::write(0x08,5);
        gs::write(0x42,0x44);
        for(u32 i=0;i<6;++i){
            const u32 x0=i%3*64,h=j==2 && i==4 ? 383 : 384;
            const u32 mask=i<3?~0u:j==1 && i==5?255u:0u;
            const u32 c=0x5c123456u+i*0x38213479u;
            const u32 z=i==3?0u:i==4?0x12345678u:0x340000u+i;
            gs::write(0x4c,0x30017ull|(u64(mask)<<32));
            gs::write(0x40,x0|(u64(x0+63)<<16)|(u64(h-1)<<48));
            gs::write(0,6);
            gs::write(1,red);
            gs::write(5,(256+x0*16)|(256ull<<16));
            gs::write(1,c);
            gs::write(5,(256+(x0+64)*16)|(u64(256+384*16)<<16)|(u64(z)<<32));
            for(u32 y=0;y<h;++y) for(u32 x=x0;x<x0+64;++x){
                auto& color=memory[gs::address32(23*32,3,x,y)/4];
                auto& depth=memory[(gs::address32(476*32,3,x,y)/4)^1536];
                color=(color&mask)|(c&~mask);
                depth=(depth&0xff000000u)|std::min(z,0xffffffu);
            }
        }
        if(!verify(34+j) || sweep_pages-prior_sweep!=(sweep()?36u:0u)){
            std::fprintf(stderr,"[micro-error] sweep=%u pages=%llu\n",j,
                         (unsigned long long)(sweep_pages-prior_sweep));
            return false;
        }
    }
    std::fprintf(stderr,"[sweep-test] samples=221184 comparisons=3 words=%zu pages=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(sweep_pages-prior_sweep));
    // Raw bilinear FST with both clamp edges, independent CT32 addressing,
    // signed destination-alpha blending, GEQUAL on both sides of equality
    // and an optional saturated overlay. Reject a mask or unequal filters.
    const auto before_columns=column_batches;
    std::vector<u32> fallback;
    for(u32 j=0;j<6;++j){
        const u32 fb=j==1 || j>=4?3584:0,mask=j==2?0xff00u:0;
        for(u32 i=0;i<memory.size();++i) memory[i]=(i*0x53920dbu+0x9f327849u)&(j<4 && i>=12544*64?0xfcfcfcfcu:~0u);
        for(u32 y=0;y<448;++y) for(u32 x=0;x<512;++x){
            const auto word=(gs::address32(7168,8,x,y)/4)^1536;
            memory[word]=(memory[word]&0xff000000u)|(j>=4?0u:0x7ffeu+(x+3*y)%4);
        }
        if(j>=4){
            // Unquantized channels expose half ties. At (98,29) interpolate
            // 122.5 towards 119.5, with no destination-alpha contribution.
            memory[gs::address32(fb,8,98,29)/4]=0;
            for(u32 i=0;i<4;++i)
                memory[gs::address32(12544,8,48+(i&1),14+(i>>1))/4]=123-(i&1)-3*(i>>1);
        }
        gpu::write_state(memory,1,palette);
        gs::write(0x4c,0x80000ull|(fb/32)|(u64(mask)<<32));
        gs::write(0x4e,0x1010000e0ull);
        gs::write(0x40,(511ull<<16)|(447ull<<48));
        gs::write(0x47,ge);
        gs::write(0x08,5);
        gs::write(0x14,j==3?0x20:0x60);
        gs::write(0x06,12544ull|(8ull<<14)|(9ull<<26)|(9ull<<30)|(1ull<<34));
        for(u32 layer=0;layer<=u32(j==1);++layer){
            gs::write(0x42,layer?(0x29ull|(145ull<<32)):0x11ull);
            gs::write(0,6|64|(layer?0:16|256));
            for(u32 col=0;col<16;++col){
                gs::write(1,layer?0x801f0201u+col*0x01000001u:0x80808080u);
                for(u32 edge:{0u,1u}){
                    const u32 x=(col+edge)*32,y=448*edge;
                    gs::write(3,(x*8)|(u64(y*8)<<16));
                    // The two depths pass against zero and never write Z.
                    // Only 0x7fff can select the specialized pipeline.
                    gs::write(5,(256+x*16)|(u64(256+y*16)<<16)|(u64(layer?~0u:j==4?0x7ffeu:0x7fffu)<<32));
                }
            }
        }
        if(j==4){
            u32 scale=0;
            gpu::read_state(fallback,scale,clut);
            if(scale!=1 || fallback.size()!=memory.size() || clut!=palette ||
               column_batches-before_columns!=(columns()?2u:0u)) return false;
            continue;
        }
        if(j==5){
            memory.swap(fallback);
            const auto red_tie=memory[gs::address32(fb,8,98,29)/4];
            if((red_tie!=122 && red_tie!=123) || !verify(59) ||
               column_batches-before_columns!=(columns()?3u:0u)) return false;
            std::fprintf(stderr,"[column-tie] pixels=229376 words=%zu red=%u invalid=0\n",memory.size(),red_tie);
            continue;
        }
        auto texel=[&](u32 x,u32 y){return memory[gs::address32(12544,8,x,y)/4];};
        for(u32 y=0;y<448;++y) for(u32 x=0;x<512;++x){
            auto& dst=memory[gs::address32(fb,8,x,y)/4];
            const u32 za=memory[(gs::address32(7168,8,x,y)/4)^1536]&0xffffffu;
            const u32 xa=x?(x-1)/2:0,ya=y?(y-1)/2:0;
            const u32 add=0x801f0201u+(x/32)*0x01000001u;
            u32 out=0;
            for(u32 shift:{0u,8u,16u,24u}){
                auto channel=[&](u32 c){return int((c>>shift)&255);};
                int v=channel(dst);
                if(za<=0x7fff){
                    const int t=(channel(texel(xa,ya))+channel(texel(x/2,ya))+
                                 channel(texel(xa,y/2))+channel(texel(x/2,y/2)))/4;
                    v=shift==24?t:std::clamp((((v-t)*int(dst>>24))>>7)+t,0,255);
                }
                if(j==1) v=shift==24?channel(add):std::min(((v*145)>>7)+channel(add),255);
                out|=u32(v)<<shift;
            }
            dst=(dst&mask)|(out&~mask);
        }
        if(!verify(37+j) || column_batches-before_columns!=(columns()?std::min(2u,j+1):0u)){
            std::fprintf(stderr,"[micro-error] columns=%u batches=%llu\n",j,
                         (unsigned long long)(column_batches-before_columns));
            return false;
        }
    }
    std::fprintf(stderr,"[columns-test] samples=917504 comparisons=4 words=%zu selected=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(column_batches-before_columns));
    // Independent GS address functions, both split and contiguous Z16,
    // two TEXA values, and the final source page at the VRAM boundary.
    // A one-texel shift and a changed TA1 must use the original pipeline.
    const auto prior_lanes=lane_batches;
    for(u32 j=0;j<6;++j){
        const bool dt=!(j&1),depth=j<2;
        const u32 zb=dt?8192:7168,fb=(j==0 || j==3?zb/2:0)+(depth?0:256);
        const u32 n=depth?(dt?64:32):(dt?28:20),h=depth?(dt?512:896):(dt?640:448);
        const u32 x0=depth?8:dt?72:136,y0=depth?0:dt?320:384;
        const u32 fmt=depth?50:2,lo=depth?0:dt?45:46,hi=j==5?127:128;
        for(u32 i=0;i<memory.size();++i) memory[i]=0x72cf137bu*(i+3*j)+i/347;
        std::memcpy(gs::memory(),memory.data(),memory.size()*4);
        gpu::write_state(memory,1,palette);
        gs::write(0x4c,0x3fff02080000ull|(fb/32));
        gs::write(0x4e,0x101000000ull|(zb/32));
        gs::write(0x40,(511ull<<16)|(u64(dt?1023:895)<<48));
        gs::write(0x47,depth?0x30000:ge);
        gs::write(0x08,0);
        gs::write(0x14,0);
        gs::write(0x42,depth?(dt?0x48:0x44):0x88);
        gs::write(0x3b,lo|(u64(hi)<<32));
        gs::write(0,6|16|256|(depth?0:64));
        gs::write(1,0x80808080);
        for(u32 col=0;col<n;++col){
            const u32 x=x0+16*(col%32),y=n==64 && col<32?512:y0;
            const u32 src=depth?zb+(y?2048:0):12544;
            if(!(col%32)) gs::write(0x06,src|(8ull<<14)|(u64(fmt)<<20)|(9ull<<26)|(10ull<<30)|(3ull<<34));
            const u32 u=x-8+(j==4);
            for(u32 edge:{0u,1u}){
                gs::write(3,(16*(u+8*edge)+8)|(u64(16*(y0+h*edge)+8)<<16));
                gs::write(5,(256+16*(x+8*edge))|(u64(256+16*(y+h*edge))<<16)|(u64(depth?0u:~0u)<<32));
            }
            for(u32 row=0;row<h;++row) for(u32 dx=0;dx<8;++dx){
                const u32 raw=gs::read_pixel(fmt,src,8,u+dx,y0+row);
                const u32 alpha=raw&32768?hi:lo;
                auto channel=[&](u32 shift){
                    const u32 expanded=((raw>>shift)&31)*8;
                    return ((depth?expanded:expanded*alpha/128)/8)<<shift;
                };
                const u32 dst=gs::read_pixel(2,fb,8,x+dx,y+row);
                const u32 color=channel(5)|channel(10)|((alpha>>7)<<15);
                gs::write_pixel(2,fb,8,x+dx,y+row,(dst&255)|(color&0xff00));
            }
        }
        std::memcpy(memory.data(),gs::memory(),memory.size()*4);
        if(!verify(41+j) || lane_batches-prior_lanes!=(lanes()?std::min(j+1,4u):0u)){
            std::fprintf(stderr,"[micro-error] lanes=%u batches=%llu\n",j,(unsigned long long)(lane_batches-prior_lanes));
            return false;
        }
    }
    std::fprintf(stderr,"[lanes-test] samples=921600 comparisons=6 words=%zu selected=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(lane_batches-prior_lanes));
    // Independent CPU GS addresses for all four Z16S pages. The low and
    // high halves are in different 8x8 tiles. Vary GEQUAL independently
    // on either half, then force both to change with saturated depth.
    const auto prior_inset=inset_batches;
    for(u32 j=0;j<8;++j){
        const bool highlight=j==1,masked=j==3,mix=masked || j==2,keep=j==4;
        const u32 z=j==5?0x10040u:0x8001u;
        const u32 mask=masked?0xff000000u:j==6?0xff00u:0u;
        const u32 psm=j&1?20:19,k=j==7 || j%3==0?0:j%3==1?16:8;
        const u32 tex=k==16?blue:k==8?0x40683068u:red;
        for(u32 i=0;i<memory.size();++i) memory[i]=0x195d2ab1u*(i+7*j);
        std::fill_n(memory.begin()+10240,2048,0u);
        std::fill_n(memory.begin()+12288,2048,0x11111111u);
        palette[0]=red;
        palette[1]=palette[17]=blue;
        std::memcpy(gs::memory(),memory.data(),memory.size()*4);
        for(u32 y=0;y<128;++y) for(u32 x=0;x<128;++x)
            gs::write_pixel(58,12544,2,x,y,0x7fffu+((x/8+x+3*y)%4));
        std::memcpy(memory.data(),gs::memory(),memory.size()*4);
        gpu::write_state(memory,1,palette);
        gs::write(0x4c,0x20180ull|(u64(mask)<<32));
        gs::write(0x4e,0x0a000188ull);
        gs::write(0x40,(127ull<<16)|(127ull<<48));
        gs::write(0x47,0x5800c|(keep || !j?1:0)|((keep?64:63)<<4));
        gs::write(0x42,0x44);
        gs::write(0x34,192ull|(2ull<<14));
        gs::write(0x08,5);
        gs::write(0x06,160ull|(2ull<<14)|(u64(psm)<<20)|(4ull<<26)|(4ull<<30)|
                       (u64(!masked)<<34)|(u64(highlight?3:0)<<35));
        gs::write(0x14,j==7?0x60ull:(k==8?0x165ull:0x125ull)|(u64(k)<<32));
        gs::write(0,4|8|16|(mix?64:0));
        Word w[9]{};
        for(u32 i=0;i<3;++i){
            w[3*i]={{0x3e800000u,0x3e800000u,0x3f800000u,0}};
            w[3*i+1]={{128,128,128,128}};
            w[3*i+2]={{i==1?4480u:224u,i==2?4480u:224u,z,i<2?32768u:0u}};
        }
        gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),9,0x512,3,0);
        for(u32 y=0;y<128;++y) for(u32 x=0;x<128;++x){
            if(keep || gs::read_pixel(58,12544,2,x,y)>z) continue;
            const u32 dst=gs::read_pixel(0,12288,2,x,y);
            u32 c=tex&0xff000000;
            for(u32 shift=0;shift<24;shift+=8){
                const int src=(tex>>shift)&255,d=(dst>>shift)&255;
                const int v=mix?d+(((src-d)*(masked?128:64))>>7):src+(highlight?128:0);
                c|=u32(std::clamp(v,0,255))<<shift;
            }
            gs::write_pixel(0,12288,2,x,y,(c&~mask)|(dst&mask));
            gs::write_pixel(58,12544,2,x,y,std::min(z,65535u));
        }
        std::memcpy(memory.data(),gs::memory(),memory.size()*4);
        if(!verify(47+j) || inset_batches-prior_inset!=(inset()?std::min(j+1,6u):0u)){
            std::fprintf(stderr,"[micro-error] inset=%u selected=%llu\n",j,(unsigned long long)(inset_batches-prior_inset));
            return false;
        }
    }
    std::fprintf(stderr,"[inset-test] samples=131072 comparisons=8 words=%zu selected=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(inset_batches-prior_inset));
    // Sample the original high byte through the palette, then blend over
    // the result with a separate indexed material. Include exact equality,
    // signed saturation, both alpha masks, a wrong Z and the raw threshold.
    const auto prior_overlay=overlay_batches;
    for(u32 j=0;j<4;++j){
        const u32 h=j&1?448:512,zb=h*16,fb=j&1?zb/2:0,mask=j&1?0xff000000u:0;
        const u32 z=j==2?65536:65535,tail=j==3?48:64;
        for(u32 i=0;i<memory.size();++i) memory[i]=0x593a86b5u*(i+19+j);
        std::fill_n(memory.begin()+12544*64,2048,0u);
        for(u32 i=0;i<256;++i) palette[i]=0x2d830f25u*(i+1);
        palette[0]=red;
        std::memcpy(gs::memory(),memory.data(),memory.size()*4);
        for(u32 y=0;y<h;++y) for(u32 x=0;x<512;++x)
            gs::write_pixel(49,zb,8,x,y,65533+((x+3*y)%5));
        std::memcpy(memory.data(),gs::memory(),memory.size()*4);
        gpu::write_state(memory,1,palette);
        gs::write(0x40,(511ull<<16)|(u64(h-1)<<48));
        gs::write(0x4c,0x80000ull|(fb/32)|(u64(mask)<<32));
        gs::write(0x4e,0x101000000ull|(zb/32));
        gs::write(0x47,gt);
        gs::write(0x42,1);
        gs::write(0x08,0);
        gs::write(0x14,0);
        gs::write(0x06,fb|(8ull<<14)|(27ull<<20)|(9ull<<26)|(9ull<<30)|(3ull<<34));
        gs::write(0,6|16|64|256);
        gs::write(1,0x80808080);
        for(u32 x=0;x<512;x+=32) for(u32 edge:{0u,1u}){
            const u64 u=16*(x+edge*32),v=16*edge*h;
            gs::write(3,(u+8)|((v+8)<<16));
            gs::write(5,(u+256)|((v+256)<<16)|(u64(z)<<32));
        }
        for(u32 y=0;y<h;++y) for(u32 x=0;x<512;++x){
            if(gs::read_pixel(49,zb,8,x,y)>=z) continue;
            auto& dst=memory[gs::address32(fb,8,x,y)/4];
            const u32 tex=palette[dst>>24];
            u32 out=(mask?dst:tex)&0xff000000u;
            for(u32 bit=0;bit<24;bit+=8){
                const int cs=(tex>>bit)&255,cd=(dst>>bit)&255,a=tex>>24;
                out|=u32(std::clamp(cs+(((cd-cs)*a)>>7),0,255))<<bit;
            }
            dst=out;
        }
        gs::write(0x4c,0x80000ull|(fb/32));
        gs::write(0x4e,0x01000000ull|(zb/32));
        gs::write(0x47,ge);
        gs::write(0x42,0x44);
        gs::write(0x14,0x20);
        gs::write(0x06,12544ull|(2ull<<14)|(19ull<<20)|(4ull<<26)|(4ull<<30)|(3ull<<34));
        for(u32 i=0;i<tail;++i){
            const u32 x=i*8+(i%7),y=i%2?h-1:0;
            for(u32 edge:{0u,1u}){
                gs::write(3,8|(8<<16));
                gs::write(5,(256+16*(x+edge))|(u64(256+16*(y+edge))<<16)|(0x20000ull<<32));
            }
            auto& dst=memory[gs::address32(fb,8,x,y)/4];
            u32 out=red&0xff000000u;
            for(u32 bit=0;bit<24;bit+=8) out|=(((dst>>bit&255)+(red>>bit&255))>>1)<<bit;
            dst=out;
            auto& depth=memory[(gs::address32(zb,8,x,y)/4)^1536];
            depth=(depth&0xff000000u)|0x20000u;
        }
        if(!verify(55+j) || overlay_batches-prior_overlay!=(overlay()?std::min(j+1,2u):0u)){
            std::fprintf(stderr,"[micro-error] overlay=%u selected=%llu\n",j,(unsigned long long)(overlay_batches-prior_overlay));
            return false;
        }
    }
    std::fprintf(stderr,"[overlay-test] samples=983280 comparisons=4 words=%zu selected=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(overlay_batches-prior_overlay));
    // Both draw pages, a partial first tile row and full-height last row.
    // Exercise suffix-only, shared and rejected pixels. Perturb UV by one
    // sixteenth (same nearest texel), saturated Z and FBA independently.
    const auto prior_raw=raw_batches;
    for(u32 j=0;j<5;++j){
        const u32 fb=(j&1)*4096,top=207;
        const bool mip=j&1;
        for(u32 i=0;i<memory.size();++i) memory[i]=0x593a86b5u*(i+19+j);
        std::fill_n(memory.begin()+12544*64,4096,0u);
        palette[0]=red;
        const auto depth=[](u32 x,u32 y){return (gs::address32(8192,8,x,y)/4)^1536;};
        memory[depth(96,top)]=0xabffffff;
        gpu::write_state(memory,1,palette);
        gs::write(0x40,(511ull<<16)|(511ull<<48));
        gs::write(0x4c,0x80000ull|(fb/32));
        gs::write(0x4e,0x101000100ull);
        gs::write(0x47,ge);
        gs::write(0x42,0x8000000089ull);
        gs::write(0x4a,j!=4);
        gs::write(0x08,0);
        gs::write(0x14,0);
        gs::write(0x06,fb|(8ull<<14)|(9ull<<26)|(9ull<<30)|(1ull<<34));
        gs::write(0,6|16|64|256);
        gs::write(1,0x3f80000080302010ull);
        for(u32 x=64;x<448;x+=32) for(u32 edge:{0u,1u}){
            const u64 u=16*(x+edge*32),v=16*(edge?512:top);
            gs::write(3,(u+8+(j==2))|((v+8)<<16));
            gs::write(5,(u+256)|((v+256)<<16)|(u64(j==3?0xffffffu:~0u)<<32));
        }
        for(u32 y=top;y<512;++y) for(u32 x=64;x<448;++x){
            auto& dst=memory[gs::address32(fb,8,x,y)/4];
            const u32 alpha=dst>>24;
            u32 out=(alpha|(j==4?0u:128u))<<24;
            for(u32 bit=0;bit<24;bit+=8) out|=std::min(255u,((dst>>bit)&255)*alpha/128)<<bit;
            dst=out;
        }
        gs::write(0x4a,0);
        gs::write(0x4e,0x01000100ull|(u64(mip)<<32));
        gs::write(0x47,(mip?ge:gt)|0x800d);
        gs::write(0x42,0x44);
        gs::write(0x08,5);
        gs::write(0x14,mip?0x20:0x60);
        gs::write(0x06,12544ull|(u64(mip?2:4)<<14)|(u64(mip?19:20)<<20)|
                       (u64(mip?6:8)<<26)|(u64(mip?3:7)<<30)|(1ull<<34));
        for(u32 x:{16u,64u,96u,447u}){
            const u32 y=x==447?511:top;
            Word w[9]{};
            gs::write(0,4|8|16|64);
            for(u32 i=0;i<3;++i){
                w[3*i]={{0x3e800000u,0x3e800000u,0x3f800000u,0}};
                w[3*i+1]={{128,128,128,128}};
                w[3*i+2]={{252+16*x+(i==1?16u:0u),252+16*y+(i==2?16u:0u),0xffffffu,i<2?32768u:0u}};
            }
            gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),9,0x512,3,0);
            auto& z=memory[depth(x,y)];
            if(!mip && (z&0xffffff)==0xffffff) continue;
            auto& dst=memory[gs::address32(fb,8,x,y)/4];
            u32 out=red&0xff000000u;
            for(u32 bit=0;bit<24;bit+=8) out|=(((dst>>bit&255)+(red>>bit&255))>>1)<<bit;
            dst=out;
            if(!mip) z|=0xffffff;
        }
        if(!verify(60+j) || raw_batches-prior_raw!=(raw()?std::min(j+1,2u):0u)){
            std::fprintf(stderr,"[micro-error] raw=%u selected=%llu\n",j,(unsigned long long)(raw_batches-prior_raw));
            return false;
        }
    }
    std::fprintf(stderr,"[raw-test] samples=585620 comparisons=5 words=%zu selected=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(raw_batches-prior_raw));
    // Independent HIGHLIGHT2 and MODULATE passes. Vary Z, alpha and issue
    // order, and deliberately make Z or alpha observable in the last cases.
    const auto prior_dual=dual_batches;
    for(u32 j=0;j<4;++j){
        const u32 fb=(j&1)*4096;
        std::fill(memory.begin(),memory.end(),0u);
        palette[0]=red;
        palette[1]=blue;
        std::fill_n(memory.begin()+12608*64,2048,0x01010101u);
        for(u32 x=0;x<16;++x){
            memory[gs::address32(fb,8,x,0)/4]=bg;
            memory[(gs::address32(8192,8,x,0)/4)^1536]=z24;
        }
        gpu::write_state(memory,1,palette);
        gs::write(0x40,(511ull<<16)|(511ull<<48));
        gs::write(0x08,1);
        gs::write(0x34,12608ull|(2ull<<14));
        gs::write(0x14,0x125ull|(16ull<<32));
        gs::write(0x42,0x44);
        gs::write(0x47,ge|0x800c);
        for(u32 pass=0;pass<2;++pass){
            const u32 mask=pass && j!=3?0xff000000:0;
            const bool zmask=pass && j!=2;
            gs::write(0x4c,0x80000ull|(fb/32)|(u64(mask)<<32));
            gs::write(0x4e,0x01000100ull|(u64(zmask)<<32));
            gs::write(0x06,12544ull|(2ull<<14)|(19ull<<20)|(4ull<<26)|(4ull<<30)|
                      (pass?0ull:(1ull<<34)|(3ull<<35)));
            for(u32 n=0;n<16;++n){
                const u32 x=pass?15-n:n;
                const u32 alphas[]={0,1,64,128,255,0,127,0};
                const u32 a=pass?alphas[x%8]:32;
                const u32 z=pass?(x==7?0x800000u:0x800002u):(x==15?0x7fffffu:0x800001u);
                gs::write(0,4|8|16|(pass?64:0));
                Word w[9]{};
                for(u32 i=0;i<3;++i){
                    w[3*i]={{0x3e800000u,0x3e800000u,0x3f800000u,0}};
                    w[3*i+1]={{128,128,128,a}};
                    w[3*i+2]={{252+16*x+(i==1?16u:0u),252+(i==2?16u:0u),z,i<2?32768u:0u}};
                }
                gs::write_packed_run(reinterpret_cast<const std::uint8_t*>(w),9,0x512,3,0);
                auto& depth=memory[(gs::address32(8192,8,x,0)/4)^1536];
                if(z<(depth&0xffffff)) continue;
                if(!zmask) depth=(depth&0xff000000u)|z;
                auto& dst=memory[gs::address32(fb,8,x,0)/4];
                u32 word=pass?a<<24:blue&0xff000000u;
                for(u32 bit=0;bit<24;bit+=8){
                    const int c=(blue>>bit)&255,d=(dst>>bit)&255;
                    const int channel=pass?d+(((c-d)*int(a))>>7):c+int(a);
                    word|=u32(std::clamp(channel,0,255))<<bit;
                }
                dst=(dst&mask)|(word&~mask);
            }
        }
        if(!verify(65+j) || dual_batches-prior_dual!=(dual()?std::min(j+1,2u):0u)){
            std::fprintf(stderr,"[micro-error] dual=%u selected=%llu\n",j,(unsigned long long)(dual_batches-prior_dual));
            return false;
        }
    }
    std::fprintf(stderr,"[dual-test] samples=128 comparisons=4 words=%zu selected=%llu invalid=0\n",
                 memory.size(),(unsigned long long)(dual_batches-prior_dual));
    if(worker_materials!=(columns() ? 3u : overlay() || raw() ? 2u : lanes() ? 4u : 0u)) return false;
    std::fprintf(stderr,"[tile-test] worker_selected=%llu invalid=0\n",(unsigned long long)worker_materials);
    return true;
}
}
