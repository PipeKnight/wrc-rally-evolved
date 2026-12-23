// Private TOCA producer. The census and the rendering check use separate binaries.
#include "ps2/disc.hpp"
#include "ps2/system.hpp"
#include "gs/gpu/gpu.hpp"
#include "ordered_strip.hpp"
#include <atomic>
#include <charconv>
#include <chrono>
#include <cstring>
#include <thread>
#include <unistd.h>
#include <fcntl.h>
#include "host_rig.hpp"
#ifdef TOCA_TIMER
#include "toca_timer.hpp"
#endif
#ifdef TOCA_GEOMETRY
#include "toca_geometry.hpp"
#endif
#if defined(DTM_GRID) || defined(CLIO_STOP)
#include "gs/gs.hpp"
static void grid_picture(unsigned f,const ps2::gs::DisplayRegs& regs){
#ifdef CLIO_STOP
    if(f!=36330 && f!=36365 && f!=36440 && f!=36580 && f!=36700) return;
#elif defined(TOCA_CLIO)
    if(f!=2150 && f!=3300 && f!=4610 && f!=5040 && f!=6140 && f!=6400 && f!=7100 && f!=7300) return;
#else
    if(f!=6438 && f!=6740 && f!=8000 && f!=8200) return;
#endif
    std::vector<std::uint32_t> rgba;
    std::uint32_t w=0,h=0;
    if(!ps2::gs::display(regs,rgba,w,h) || !w || !h || rgba.size()<size_t(w)*h) std::abort();
    std::ofstream out("grid-"+std::to_string(f)+".ppm",std::ios::binary);
    out<<"P6\n"<<w<<" "<<h<<"\n255\n";
    for(size_t i=0;i<size_t(w)*h;++i) out.write(reinterpret_cast<const char*>(&rgba[i]),3);
    out.close();
    if(!out) std::abort();
}
#endif

void register_generated_code();
void register_generated_vu();
void register_mobile_vu();
namespace ps2::gs::gpu { void probe_submit(); }
#ifdef DTM_RENDER
void dtm_picture(unsigned,const ps2::gs::DisplayRegs&);
void dtm_closing_state();
#endif

#ifdef TOCA_CLIO
static constexpr int short_end=7300;
#else
static constexpr int short_end=rig::hz==60 ? 6400 : 9700;
#endif

static std::string play(int fd,const char* card,int limit,bool vulkan) {
    // Insert the actual pilot's boot, options, game registration and checkpoint here.
    // HOST_BOOT
    if(!gpu) return "Missing Vulkan command builder";
    unsigned long long audio=0,active=0;
    ps2::set_audio_sink([&](const std::int16_t* pcm,std::size_t n){
        if(n!=32) std::abort();
#ifdef TOCA_GEOMETRY
        geometry::audio.add(pcm,n*2*sizeof(*pcm));
#endif
        audio+=n;
        if(std::any_of(pcm,pcm+n*2,[](auto x){return x!=0;})) ++active;
    });
    std::ofstream counts("spu2.txt");
#if defined(TOCA_CLIO) && !defined(DTM_GRID)
    // Observe the three World Tour time mirrors on the new grid before selecting one.
    std::ofstream clocks("clio-time.txt");
#endif
    std::atomic<bool> drain=false;
    ps2::start_render_thread();
    std::thread render([&]{
        auto display=[](const ps2::gs::DisplayRegs& regs){
            const auto f=ps2::gs::present_frame();
            rig::before_present(f);
            ps2::gs::gpu::probe_submit();
#if defined(DTM_GRID) || defined(CLIO_STOP)
            grid_picture(f,regs);
#endif
#ifdef DTM_RENDER
            dtm_picture(f,regs);
#endif
            rig::after_present(f);
        };
        for(;;){
            const bool stopping=drain.load();
            if(ps2::gs::render_pending(display,8.0)==ps2::Rendered::idle){
                if(stopping) break;
                ps2::wait_render_work(2);
            }
        }
    });
#ifdef TOCA_GEOMETRY
    std::thread worker;
    if(geometry::enabled) {
        ps2::start_vu_thread();
        worker=std::thread(ps2::run_vu_thread);
    }
#endif
    o.on_vblank=[&]{
        const auto f=ps2::frames_run();
        rig::prepare(f+1,short_end);
        ps2::post_present();
        rig::field(f);
#if defined(TOCA_CLIO) && !defined(DTM_GRID)
        clocks<<f;
        for(auto address:{0x0055ae04,0x0055d3a8,0x0055d3f4}){
            std::uint32_t value;
            std::memcpy(&value,ps2::g_ram+address,4);
            clocks<<' '<<value;
        }
        clocks<<'\n';
#endif
#ifdef TOCA_TIMER
        toca_timer::observe(f,limit);
#endif
#ifdef DTM_RENDER
        if(f==unsigned(limit)) dtm_closing_state();
#endif
        counts<<f<<' '<<audio<<' '<<active<<'\n';
    };
    ps2::run();
#ifdef TOCA_GEOMETRY
    if(worker.joinable()){
        ps2::drain_vu_thread();
        pilot_end_geometry();
        worker.join();
    }
#endif
    drain=true;
    ps2::wake_render_thread();
    render.join();
    o.on_vblank={};
    ps2::set_audio_sink({});
    counts.close();
#ifdef TOCA_GEOMETRY
    geometry::finish();
#endif
#if defined(TOCA_CLIO) && !defined(DTM_GRID)
    clocks.close();
    if(!clocks) return "Incomplete Clio time journal";
#endif
    if(!counts || !rig::finish()) return "Invalid host output";
    ordered_strip::report();
    return ps2::halt_reason();
}

int main(int argc,char** argv){
#ifdef TOCA_GEOMETRY
    if(argc!=6 || std::strcmp(argv[3],"fixed") || (std::strcmp(argv[5],"serial") && std::strcmp(argv[5],"worker"))) return 2;
    geometry::enabled=!std::strcmp(argv[5],"worker");
    --argc;
#endif
    if(argc!=3 && argc!=5) return 2;
    int limit=short_end;
    if(argc==5){
        const auto* end=argv[4]+std::strlen(argv[4]);
        const auto result=std::from_chars(argv[4],end,limit);
        if(result.ec!=std::errc{} || result.ptr!=end || limit<=short_end || limit>90000) return 2;
        if(!std::strcmp(argv[3],"author")){
            std::ifstream line("rig-road.txt");
            rig::Waypoint p{};
            while(line>>p.x>>p.z>>p.limit) rig::road.push_back(p);
            if(!line.eof() || rig::road.size()!=rig::road_size) return 2;
        }else if(std::strcmp(argv[3],"fixed")) return 2;
    }
    const int fd=open(argv[1],O_RDONLY);
    if(fd<0) return 2;
    ordered_strip::mode=static_cast<ordered_strip::Mode>(std::atoi(argv[2]));
    rig::folder=".";
    rig::state=2;
    rig::clean=rig::dtm=true;
#ifdef TOCA_CLIO
    rig::sample=7200;
#else
    rig::sample=rig::hz==60 ? 5534 : 9430;
#endif
#ifdef DTM_GRID
    if(argc!=3 || ordered_strip::mode!=ordered_strip::Control) return 2;
    limit=rig::checkpoint_field+200;
    rig::state=1;
    rig::sample=0;
#endif
    rig::rows.resize(limit+1);
    rig::inputs.resize(limit+1);
    std::ifstream in("rig-input.txt");
    for(int f=1;f<=(rig::road.empty()?limit:short_end);++f){
        auto& a=rig::inputs[f];
        int seq=0;
        if(!(in>>seq>>a.mask>>a.lx>>a.ly>>a.gas>>a.brake) || seq!=f ||
           a.mask>65535 || (a.lx|a.ly|a.gas|a.brake)>255) return 2;
    }
    if(!(in>>std::ws).eof()) return 2;
    setenv("PS2_PILOT_NATIVE32","1",1);
    setenv("PS2_TILE_THREAD","0",1);
#if defined(DTM_RENDER) || defined(DTM_GRID)
    unsetenv("PS2_GPU_SKIP");
#else
    setenv("PS2_GPU_SKIP","raster,snapshot,resolve,load_clut,upload,decode,copy_read,copy_write,display",1);
#endif
    auto why=play(fd,"probe.ps2",limit,true);
    close(fd);
    std::fprintf(stderr,"[host-stop] %s\n",why.c_str());
    return why=="frame limit reached" ? 0 : 1;
}
