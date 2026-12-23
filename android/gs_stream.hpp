// Include after the private staged gs.cpp. All references are local game data.
#include "gs_events.hpp"
#include "gs_prefix.hpp"
#include <array>
#include <fstream>
#include <sched.h>
#include <sys/resource.h>
#include <time.h>

namespace ps2::gs::gpu {
void probe_cursor(ps2::state::Stream&);
void probe_submit();
}
namespace ps2::gif { void probe_status(std::uint32_t); }
namespace gs_probe {
namespace gs=ps2::gs;
namespace gpu=ps2::gs::gpu;
namespace gif=ps2::gif;
namespace queue=ps2::gs::queue;
using Bytes=std::vector<Byte>;
using Header=queue::Header;
static_assert(sizeof(Header)==16 && sizeof(Event)==16 && sizeof(gs::DisplayRegs)==48);
static_assert(sizeof(gs::State)==2536 && offsetof(gs::State,queue)==364 &&
              sizeof(gs::Vertex)==40 && offsetof(gs::Vertex,f)==36);
struct Range { I magic,version,from,first,end,scale,reserved[2]; };
constexpr I magic=0x31534750; // PGS1
static Range range{};
static std::string folder;
static std::ofstream packets,oracle;
static std::ifstream expected;
static I marker=0,pictures=0,reads=0,downloads=0;
static U commands=0,gif_bytes=0;
static bool invalid=false,finished=false;
#ifdef TOCA_RGB_CHECK
static Bytes last_expected,last_actual;
#endif

static bool error(const char* label,U index=0){
    if(!invalid) std::fprintf(stderr,"[gs-error] %s marker=%u command=%llu index=%llu\n",
        label,marker,(unsigned long long)commands,(unsigned long long)index);
    invalid=true;
    return false;
}
static void check(bool valid,const char* why){
    if(!valid) throw std::runtime_error(why);
}
static void write(std::ostream& out,const void* p,std::size_t n){
    if(n) out.write(static_cast<const char*>(p),n);
    if(!out) error("capture-write");
}
static Bytes load(const char* name,std::size_t limit){
    std::ifstream in(folder+name,std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>0 && std::size_t(n)<=limit,"invalid stream size");
    Bytes data(static_cast<std::size_t>(n));
    in.seekg(0);
    check(bool(in.read(reinterpret_cast<char*>(data.data()),n)),"short capture");
    return data;
}
static void compare(const Byte* a,const Byte* b,std::size_t n,const char* label){
    if(!std::memcmp(a,b,n)) return;
    std::size_t at=0;
    while(at<n && a[at]==b[at]) ++at;
    std::fprintf(stderr,"[gs-delta] expected=%02x got=%02x\n",a[at],b[at]);
    error(label,at);
    throw std::runtime_error(label);
}
static void registers(Byte* state){
    for(unsigned i=0;i<3;++i) std::memset(state+364+40*i+37,0,3);
}
static void graphics(ps2::state::Stream& stream){
    // Both pinned versions serialize the same GS/GIF fields from v9 onwards.
    stream.set_version(11);
    gs::state(stream);
    gif::state(stream);
    stream.tag("cursor");
    stream.pod(cbp0);
    stream.pod(cbp1);
    gpu::probe_cursor(stream);
    stream.tag("end");
}
static Bytes snapshot(){
    ps2::state::Writer w;
    graphics(w);
    return std::move(w.out);
}
static void save(const char* file){
    auto data=snapshot();
    std::ofstream out(folder+file,std::ios::binary);
    write(out,data.data(),data.size());
    out.close();
    if(!out) error("snapshot-write");
}
void configure(const std::string& path,I first,I end){
    folder=path;
    range={magic,1,first-4,first,end,1,{}};
}
void boundary(I field){
    if(!range.first) return;
    if(field==range.from){
        packets.open(folder+"/gs-packets.bin",std::ios::binary);
        oracle.open(folder+"/gs-pictures.bin",std::ios::binary);
        write(packets,&range,sizeof range);
        // The producer is paused just after posting this picture. The kState
        // round trip drains both workers before accessing their serial state.
        save("/gs-begin.bin");
        recording=true;
    }else if(field==range.end){
        save("/gs-end.bin");
        recording=false;
        packets.close();
        oracle.close();
        finished=packets && oracle;
    }
}
static bool shape(const Header& h){
    if(h.type==queue::kVblank) return h.arg0==range.from+pictures && !h.arg1 && !h.bytes;
    if(h.type==queue::kPresent) return h.arg0==marker+1 && !h.arg1 && h.bytes==48;
    if(h.type==queue::kGif) return h.arg0>=1 && h.arg0<=3 && h.bytes && U(h.arg1)*16==h.bytes;
    if(h.type==FifoResponse) return h.arg1==marker && h.bytes && U(h.arg0)*16==h.bytes;
    return h.type>=Read && h.type<=GifStatus && h.arg1==marker && h.bytes==sizeof(Event);
}
void packet(const Header& h,const Byte* p){
    if(!recording || invalid || h.type==queue::kState) return;
    if(h.type==queue::kDownload){
        // Never serialize the guest pointer. Record the request and actual
        // response on either side of the synchronous download instead.
        if(h.arg1) error("non-synchronous-download",h.arg1);
        return;
    }
    if(h.type==queue::kVblank) marker=h.arg0;
    if(!shape(h)){error("unexpected-packet",h.type);return;}
    ++commands;
    if(h.type==queue::kGif) gif_bytes+=h.bytes;
    if(h.type==Read) ++reads;
    if(h.type==FifoResponse) ++downloads;
    write(packets,&h,sizeof h);
    write(packets,p,h.bytes);
}
static void check_block(const void* ptr,std::size_t size,const char* label){
    if(!replaying){write(oracle,ptr,size);return;}
    static Bytes ref;
    ref.resize(size);
    check(bool(expected.read(reinterpret_cast<char*>(ref.data()),size)),"short oracle");
    if(size==sizeof(gs::State) && !std::strcmp(label,"registers")){
        Bytes actual(static_cast<const Byte*>(ptr),static_cast<const Byte*>(ptr)+size);
        registers(ref.data());
        registers(actual.data());
        compare(ref.data(),actual.data(),size,label);
        return;
    }
    const auto* actual=static_cast<const Byte*>(ptr);
#ifdef TOCA_RGB_CHECK
    if(size==ordered_rgb::vram && !std::strcmp(label,"VRAM") && ordered_rgb::pages(range.first)
            && ordered_strip::mode!=ordered_strip::Control && ordered_strip::mode!=ordered_strip::Forced){
        const auto display=gs::display_regs();
        check(ordered_rgb::layout(range.first,&display,&gs::g_state),"unexpected CT32 layout");
        ordered_rgb::Delta planes[2];
        auto bad=ordered_rgb::compare(ref.data(),actual,range.first,planes);
        if(bad!=size){
            std::fprintf(stderr,"[gs-delta] expected=%02x got=%02x\n",ref[bad],actual[bad]);
            error(label,bad);
            throw std::runtime_error(label);
        }
        for(unsigned i=0;i<2;++i)
            std::fprintf(stderr,"[gs-rgb-v2] field=%u page=%u pixels=%u outside=%u max=%u\n",
                         marker+1,i,planes[i].pixels,planes[i].outside,planes[i].maximum);
        if(marker+1==range.end){
            last_expected=ref;
            last_actual.assign(actual,actual+size);
        }
        return;
    }
#endif
    compare(ref.data(),actual,size,label);
}
void picture(I field){
    if((!recording && !replaying) || invalid) return;
    if(field!=range.from+pictures+1 || marker+1!=field){error("picture-order",field);return;}
    std::vector<I> vram,palette;
    I scale=0;
    gpu::read_state(vram,scale,palette);
    if(scale!=1 || vram.size()!=1048576 || palette.size()!=512){error("readback-layout");return;}
    const U meta[]={field,commands,gs::primitives_drawn()};
    check_block(meta,sizeof meta,"picture-header");
    check_block(&gs::g_state,sizeof(gs::State),"registers");
    check_block(vram.data(),vram.size()*4,"VRAM");
    check_block(palette.data(),palette.size()*4,"palette");
    ++pictures;
}
static bool report(const char* mode){
    if(pictures!=range.end-range.from || !gif_bytes) error("coverage",pictures);
    std::fprintf(stderr,"[gs-stream] mode=%s from=%u first=%u end=%u pictures=%u commands=%llu gif=%llu reads=%u fifo=%u invalid=%d\n",
        mode,range.from,range.first,range.end,pictures,(unsigned long long)commands,
        (unsigned long long)gif_bytes,reads,downloads,int(invalid));
    return !invalid;
}
bool complete(){
    if(!finished || recording) error("capture-incomplete");
    return report("record");
}
static U clock_ns(clockid_t which){
    timespec t{};
    check(clock_gettime(which,&t)==0,"missing CPU clock");
    return U(t.tv_sec)*1000000000+t.tv_nsec;
}
static void check_state(const char* name){
    auto ref=load(name,16<<20);
    auto got=snapshot();
    check(ref.size()==got.size() && ref.size()>8393869,"state size");
    registers(ref.data()+8);
    registers(got.data()+8);
#ifdef TOCA_RGB_CHECK
    if(!last_expected.empty() && !std::strcmp(name,"/gs-end.bin")){
        check(ordered_rgb::closing(ref.data(),got.data(),ref.size(),last_expected.data(),last_actual.data()),
              "inconsistent final VRAM or state");
        return;
    }
#endif
    compare(ref.data(),got.data(),ref.size(),name);
}
// Optional stability check for a replay with synchronous readbacks. Set
// affinity on this one thread only, after driver initialization.
struct Placement {
    cpu_set_t saved{};
    bool active=false;
    I samples=0;
    void start(){
        if(replay_core<0) return;
        check(replay_core<8 && !sched_getaffinity(0,sizeof saved,&saved) &&
              CPU_ISSET(replay_core,&saved),"unavailable replay core");
        cpu_set_t mask{};
        CPU_SET(replay_core,&mask);
        check(!sched_setaffinity(0,sizeof mask,&mask),"set replay core");
        active=true;
    }
    void sample(){
        if(!active) return;
        check(sched_getcpu()==replay_core,"replay placement changed");
        ++samples;
    }
    void finish(){
        if(!active) return;
        check(!sched_setaffinity(0,sizeof saved,&saved),"restore replay affinity");
        active=false;
        std::fprintf(stderr,"[gs-core] core=%d samples=%u\n",replay_core,samples);
    }
    ~Placement(){ if(active) sched_setaffinity(0,sizeof saved,&saved); }
};
bool replay(const std::string& path,bool validate,int stop){
    folder=path;
    replaying=true;
    try {
        setenv("PS2_GS","gpu",1);
        setenv("PS2_GPU_BACKEND","vulkan",1);
        setenv("PS2_SCALE","1",1);
        setenv("PS2_GPU_SUBMIT_THREAD","0",1);
        setenv("PS2_PILOT_NATIVE32","1",1);
        setenv("PS2_EARLY_FIFO","1",1);
        gs::init();
        check(gpu::mode()==gpu::Mode::primary && !gpu::has_surface() && !queue::active(),"headless initialization");
        auto data=load("/gs-packets.bin",std::size_t(3)<<30);
        check(data.size()>=sizeof range,"missing range");
        std::memcpy(&range,data.data(),sizeof range);
        check(range.magic==magic && range.version==1 && range.scale==1 && range.from+4==range.first &&
              range.end>range.first && range.end<=20000,"capture version or range");
        auto initial=load("/gs-begin.bin",16<<20);
        ps2::state::Reader r(initial.data(),initial.size());
        graphics(r);
        GsPrefix prefix;
        const U last=stop<0 ? -std::int64_t(stop) : stop;
        I swept=0;
        if(last){
            check(!validate && prefix.start(folder+"/prefix.bin"),"prefix output");
            if(stop<0) check(prefix.append(0,gs::memory(),false),"initial prefix");
        }
        if(validate){
            check_state("/gs-begin.bin");
            expected.open(folder+"/gs-pictures.bin",std::ios::binary);
            check(bool(expected),"missing oracle");
        }
        std::size_t at=sizeof range;
        Placement placement;
        placement.start();
        U wall=0,cpu=0,process=0,previous=0;
        Bytes fifo;
        while(at<data.size()){
            Header h;
            check(data.size()-at>=sizeof h,"truncated header");
            std::memcpy(&h,data.data()+at,sizeof h);
            at+=sizeof h;
            const Byte* p=data.data()+at;
            check(h.bytes<=data.size()-at && shape(h),"invalid packet");
            at+=h.bytes;
            if(h.type==queue::kVblank && h.arg0==range.first){
                gpu::wait_idle();
                process=clock_ns(CLOCK_PROCESS_CPUTIME_ID);
                cpu=clock_ns(CLOCK_THREAD_CPUTIME_ID);
                wall=clock_ns(CLOCK_MONOTONIC);
            }
            ++commands;
            if(!fifo.empty()) check(h.type==FifoResponse,"missing FIFO response");
            if(h.type==queue::kVblank){
                placement.sample();
                marker=h.arg0;
                gs::vblank(true);
            }else if(h.type==queue::kGif){
                if(validate) gif::scan_signals(h.arg0,p,h.arg1);
                gif::render(h.arg0,p,h.arg1);
                gif_bytes+=h.bytes;
            }else if(h.type==queue::kPresent){
                auto regs=gs::display_regs();
                compare(p,reinterpret_cast<Byte*>(&regs),sizeof regs,"display-registers");
                gpu::probe_submit();
                if(validate) picture(h.arg0);
                else ++pictures;
            }else if(h.type==FifoResponse){
                check(fifo.size()==h.bytes,"wrong FIFO size");
                compare(p,fifo.data(),fifo.size(),"FIFO");
                fifo.clear();
                ++downloads;
            }else{
                Event e;
                std::memcpy(&e,p,sizeof e);
                check(e.tick>=previous,"event clock");
                previous=e.tick;
                switch(h.type){
                case Write: gs::write_privileged(h.arg0,e.value); break;
                case Read:
                    check(gs::read_privileged(h.arg0)==e.value,"privileged response");
                    ++reads;
                    break;
                case Signal: gs::signal(h.arg0,e.value); break;
                case Finish: gs::raise_finish(); break;
                case GifStatus: gif::probe_status(h.arg0); break;
                case FifoRequest:
                    check(h.arg0 && h.arg0<=(1<<20),"FIFO length");
                    check(gs::g_shadow.offset==e.value,"FIFO cursor");
                    fifo.resize(h.arg0*16);
                    gs::read_image(fifo.data(),h.arg0);
                    break;
                default: throw std::runtime_error("unknown event");
                }
            }
            if(commands==last || (stop<0 && (h.type==queue::kGif || h.type==queue::kPresent))){
                check(++swept<=2048,"too many readbacks");
                std::vector<I> vram,palette;
                I scale=0;
                gpu::read_state(vram,scale,palette);
                check(scale==1 && vram.size()==1048576 && prefix.append(commands,vram.data(),commands==last),
                      "prefix readback");
                if(commands==last){
                    std::fprintf(stderr,"[gs-prefix] command=%llu marker=%u\n",(unsigned long long)commands,marker);
                    return true;
                }
            }
        }
        gpu::wait_idle();
        check(!last && wall && fifo.empty(),"incomplete interval");
        wall=clock_ns(CLOCK_MONOTONIC)-wall;
        cpu=clock_ns(CLOCK_THREAD_CPUTIME_ID)-cpu;
        process=clock_ns(CLOCK_PROCESS_CPUTIME_ID)-process;
        placement.sample();
        placement.finish();
        if(validate){
            check(expected.peek()==EOF && !expected.bad(),"extra oracle data");
            check_state("/gs-end.bin");
        }else{
            rusage usage{};
            check(getrusage(RUSAGE_SELF,&usage)==0,"peak RSS");
            std::fprintf(stderr,"[gs-time] wall_ns=%llu cpu_ns=%llu process_ns=%llu peak_kib=%ld\n",
                (unsigned long long)wall,(unsigned long long)cpu,(unsigned long long)process,usage.ru_maxrss);
        }
    }catch(const std::exception& e){error(e.what());}
    return report(validate?"verify":"time");
}
}
