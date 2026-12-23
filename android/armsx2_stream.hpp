// Included only in the isolated Android GS.cpp, on the GS thread. The loader
// supplies the v9 state, but the tested input is the very same PGS1 file.
#include <sys/resource.h>
#include <time.h>

extern thread_local const int* pilot_read_cursor;
namespace pilot_stream {
constexpr size_t vram=4*1024*1024;
static u32 command=0,marker=0;
static void require(bool ok,const char* why) {
    if(ok) return;
    std::fprintf(stderr,"[pgs-error] %s marker=%u command=%u\n",why,marker,command);
    std::fflush(stderr);
    std::_Exit(34);
}
static u64 ticks(clockid_t type) {
    timespec t{};
    require(clock_gettime(type,&t)==0,"clock");
    return u64(t.tv_sec)*1000000000+t.tv_nsec;
}
static u64 get(const u8* p) {
    u64 v;
    std::memcpy(&v,p,8);
    return v;
}
static void put(u8* p,u64 v) { std::memcpy(p,&v,8); }
static void retire(bool readback) {
    auto* gs=GSParseTarget();
    gs->Flush(GSState::GSFlushReason::DOWNLOADFIFO);
    GSDrainBackQueue();
    if(readback) {
        gs->ReadbackTextureCache();
        gs->MaterialiseHeldLocalMemory();
    }
    if(GSCurrentRenderer==GSRendererType::VK){
        auto* device=GSDeviceVK::GetInstance();
        device->ExecuteCommandBuffer(true);
        device->WaitForGPUIdle();
    }
}
struct Header { u32 kind,size,x,y; };
struct Range { u32 magic,version,start,first,end,scale,a,b; };
static void replay(const u8* regs,const u8* state,GSDumpReplayer::PacketHook rung){
    const std::string mode=std::getenv("PILOT_GS");
    const bool validate=mode=="verify",time=mode=="time",prefix=mode=="prefix";
    require(validate || time || prefix || mode=="ladder","mode");
    require(!rung || mode=="ladder","ladder during measurement");
    auto* gs=GSParseTarget();
    const bool vk=GSCurrentRenderer==GSRendererType::VK && g_gs_device->GetRenderAPI()==RenderAPI::Vulkan;
    require((vk || (time && GSCurrentRenderer==GSRendererType::NullHW)) && !g_gs_front &&
            GSConfig.UpscaleMultiplier==1.0f && !GSConfig.SkipDrawStart && !GSConfig.SkipDrawEnd &&
            GSConfig.HWDownloadMode==GSHardwareDownloadMode::Enabled && !GSGetManualFrameSkip(),"renderer controls");
    std::fprintf(stderr,"[pgs-config] vk=%u scale=1 back=0 hwreads=1 skip=0 blend=%d auto_flush=%d half_pixel=%d round=%d align=%d native=%d preload=%d inside=%d\n",
        unsigned(vk),int(GSConfig.AccurateBlendingUnit),int(GSConfig.UserHacks_AutoFlush),
        int(GSConfig.UserHacks_HalfPixelOffset),int(GSConfig.UserHacks_RoundSprite),
        int(GSConfig.UserHacks_AlignSpriteX),int(GSConfig.UserHacks_NativeScaling),
        int(GSConfig.PreloadFrameWithGSData),int(GSConfig.UserHacks_TextureInsideRt));
    require(pilot_read_cursor && !std::memcmp(gs->m_mem.m_vm8,state+425,vram),"initial VRAM");
    auto* r=gs->GetRegsMem();
    std::memcpy(r,regs,8192);
    std::ifstream input("gs-packets.bin",std::ios::binary|std::ios::ate);
    const auto size=input.tellg();
    require(size>32 && size_t(size)<(size_t(3)<<30),"packet file");
    std::vector<u8> bytes(static_cast<size_t>(size));
    input.seekg(0);
    require(bool(input.read(reinterpret_cast<char*>(bytes.data()),size)),"short packet file");
    Range range;
    std::memcpy(&range,bytes.data(),sizeof range);
    require(range.magic==0x31534750 && range.version==1 && range.start+4==range.first &&
            range.first<range.end && range.end<=20000 && range.scale==1 && !range.a && !range.b,"range");
    std::ifstream oracle;
    std::vector<u8> ref;
    if(validate){
        oracle.open("gs-pictures.bin",std::ios::binary);
        ref.resize(vram);
    }
    const char* stop=std::getenv("PILOT_STOP");
    const long target=stop?std::strtol(stop,nullptr,10):0;
    require(target>=-20000 && target<INT32_MAX,"prefix range");
    const u32 last=std::abs(target);
    u32 swept=0;
    require(bool(last)==prefix,"prefix index");
    GsPrefix output;
    if(prefix){
        require(output.start("prefix.bin"),"prefix output");
        if(target<0) require(output.append(0,gs->m_mem.m_vm8,false),"initial prefix");
    }
    std::vector<u8> fifo;
    std::ofstream replies;
    if(validate) replies.open("pgs-fifo.bin",std::ios::binary);
    u32 pictures=0,reads=0,downloads=0,misses=0,bad_reads=0,pending=0,requested=0;
    u64 gif=0,wall=0,cpu=0,process=0,previous=0;
    bool field=false;
    for(size_t at=sizeof range;at<bytes.size();){
        Header h;
        require(bytes.size()-at>=sizeof h,"short header");
        std::memcpy(&h,bytes.data()+at,sizeof h);
        at+=sizeof h;
        const u8* p=bytes.data()+at;
        require(h.size<=bytes.size()-at && (!requested || h.kind==37),"short payload or FIFO");
        at+=h.size;
        ++command;
        if(h.kind==5){
            require(!field && h.x==range.start+pictures && !h.size && !h.y,"vblank");
            field=true;
            marker=h.x;
            if(marker==range.first){
                retire(false);
                process=ticks(CLOCK_PROCESS_CPUTIME_ID);
                cpu=ticks(CLOCK_THREAD_CPUTIME_ID);
                wall=ticks(CLOCK_MONOTONIC);
            }
            put(r+4096,(get(r+4096)^0x2000)|8);
        }else if(h.kind==1){
            require(field && h.x>=1 && h.x<=3 && h.size && h.size==16ull*h.y,"GIF");
            if(h.x==1) GSgifTransfer(p,h.y);
            else if(h.x==2) GSgifTransfer2(const_cast<u8*>(p),h.y);
            else GSgifTransfer3(const_cast<u8*>(p),h.y);
            gif+=h.size;
        }else if(h.kind==6){
            require(field && h.x==marker+1 && !h.y && h.size==48,"picture");
            const u64 display[]={get(r),get(r+32),get(r+112),get(r+144),get(r+128),get(r+160)};
            require(!std::memcmp(p,display,48),"display registers");
            GSvsync((get(r+4096)&0x2000)?0:1,true,false);
            field=false;
            ++pictures;
            if(validate){
                retire(true);
                u64 meta[3];
                oracle.read(reinterpret_cast<char*>(meta),24);
                require(oracle && meta[0]==h.x && meta[1]==command,"picture index");
                oracle.seekg(2536,std::ios::cur);
                require(bool(oracle.read(reinterpret_cast<char*>(ref.data()),vram)),"short oracle");
                u8 palette[2048];
                require(bool(oracle.read(reinterpret_cast<char*>(palette),sizeof palette)),"short palette");
                const u8* actual=gs->m_mem.m_vm8;
                if(std::memcmp(actual,ref.data(),vram)){
                    size_t first=0,count=0;
                    while(first<vram && actual[first]==ref[first]) ++first;
                    for(size_t i=first;i<vram;++i) count+=actual[i]!=ref[i];
                    std::fprintf(stderr,"[pgs-delta] picture=%u command=%u byte=%zu expected=%02x actual=%02x count=%zu\n",
                                 h.x,command,first,ref[first],actual[first],count);
                    ++misses;
                }
            }
        }else if(h.kind==37){
            require(requested && h.x==requested && h.y==marker && h.size==16ull*h.x,"FIFO response");
            if(validate){
                const u32 tag[]={command,marker,h.size,u32(*pilot_read_cursor)};
                replies.write(reinterpret_cast<const char*>(tag),sizeof tag);
                replies.write(reinterpret_cast<const char*>(fifo.data()),h.size);
                require(bool(replies),"FIFO receipt");
            }
            if(std::memcmp(fifo.data(),p,h.size)){
                size_t first=0;
                while(first<h.size && fifo[first]==p[first]) ++first;
                if(!bad_reads) std::fprintf(stderr,"[pgs-fifo] marker=%u command=%u byte=%zu expected=%02x actual=%02x\n",
                                             marker,command,first,p[first],fifo[first]);
                ++bad_reads;
            }
            ++downloads;
            requested=0;
        }else{
            require(field && h.size==16 && h.y==marker && get(p)>=previous,"event");
            previous=get(p);
            const u64 value=get(p+8);
            const u32 offset=h.x&0x1ff0;
            // The EE runtime owns interrupts. Apply its delivered events
            // once, including delayed FINISH; never echo a recorded answer.
            switch(h.kind){
            case 32:
                require(!(h.x&15) && offset>=4096 && offset<=4224,"read address");
                if(get(r+offset)!=value){
                    if(!bad_reads) std::fprintf(stderr,"[pgs-read] marker=%u command=%u addr=%x expected=%llx actual=%llx\n",
                        marker,command,h.x,(unsigned long long)value,(unsigned long long)get(r+offset));
                    ++bad_reads;
                }
                ++reads;
                break;
            case 33:
                if(offset==4096){
                    require(!(value&512),"CSR reset");
                    u64 csr=get(r+4096)&~(value&31);
                    if((value&2) && pending){--pending; csr|=2;}
                    put(r+4096,csr);
                }else put(r+offset,value);
                break;
            case 34:{
                require(h.x>=0x60 && h.x<=0x62,"signal");
                if(h.x==0x61) break;
                const u32 shift=h.x==0x62?32:0;
                const u64 mask=(value>>32)<<shift;
                put(r+4224,(get(r+4224)&~mask)|((value<<shift)&mask));
                if(!shift) put(r+4096,get(r+4096)|1);
                break;
            }
            case 35:
                if(get(r+4096)&2) ++pending;
                else put(r+4096,get(r+4096)|2);
                break;
            case 36:
                require(h.x && h.x<=(1<<20) && value<=(1<<22),"FIFO length");
                require(*pilot_read_cursor==int(value),"FIFO offset");
                requested=h.x;
                fifo.assign((h.x+1)*16,0xa5);
                GSInitAndReadFIFO(fifo.data(),h.x);
                require(*pilot_read_cursor==int(value+16*h.x),"FIFO advance");
                break;
            case 38: break; // Arbitration already took place before capture.
            default: require(false,"unknown event");
            }
        }
        if(rung) rung(command-1,h.kind==6);
        if(last==command || (target<0 && (h.kind==1 || h.kind==6))){
            require(++swept<=2048,"too many readbacks");
            retire(true);
            require(output.append(command,gs->m_mem.m_vm8,last==command),"prefix write");
            if(last!=command) continue;
            std::fprintf(stderr,"[pgs-prefix] command=%u marker=%u\n",command,marker);
            return;
        }
    }
    retire(false);
    require(!prefix && wall && !field && !requested && range.end==marker+1 && pictures==range.end-range.start,"coverage");
    wall=ticks(CLOCK_MONOTONIC)-wall;
    cpu=ticks(CLOCK_THREAD_CPUTIME_ID)-cpu;
    process=ticks(CLOCK_PROCESS_CPUTIME_ID)-process;
    if(validate){
        replies.close();
        require(bool(replies),"FIFO close");
        require(oracle.peek()==EOF && !oracle.bad(),"trailing oracle");
    }
    if(time){
        rusage usage{};
        require(!getrusage(RUSAGE_SELF,&usage),"peak RSS");
        std::fprintf(stderr,"[pgs-time] wall_ns=%llu cpu_ns=%llu process_ns=%llu peak_kib=%ld\n",
            (unsigned long long)wall,(unsigned long long)cpu,(unsigned long long)process,usage.ru_maxrss);
    }
    std::fprintf(stderr,"[pgs-result] pictures=%u commands=%u gif=%llu reads=%u fifo=%u mismatches=%u bad_reads=%u\n",
                 pictures,command,(unsigned long long)gif,reads,downloads,misses,bad_reads);
}
}
void PilotReplay(const u8* regs,const u8* state,GSDumpReplayer::PacketHook rung){
    pilot_stream::replay(regs,state,rung);
}
