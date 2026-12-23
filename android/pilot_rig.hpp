// Private timing probes. Collect in RAM until both threads stop.
#pragma once
#include "ps2/memory.hpp"
#include <deque>
#include <fstream>
#include <vector>
#include <string>
#include <cmath>
#include <algorithm>

unsigned rig_mobile_batches=0,rig_render_field=0;
long long rig_surface_ns=0;
bool rig_sampling=false;

namespace rig {
using Tick=long long;
inline Tick stamp(){
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
struct Input { unsigned mask=0,lx=128,ly=128,gas=0,brake=0; };
struct Field {
    Tick end=0,beginPresent=0,endPresent=0,surface=0;
    unsigned long long cycles=0;
    unsigned batches=0;
    float x=0,z=0,fx=0,fz=0;
};
struct Poll { Tick time; unsigned field,size; unsigned char data[32]; };
static std::vector<Input> inputs;
static std::vector<Field> rows;
static std::vector<Poll> polls;
static std::vector<unsigned char> packets;
static std::string folder;
static unsigned sample=0;
static int state=0;
static bool dtm=false,clean=false,invalid=false,overflow=false;
#ifdef TOCA_CLIO
// SLUS-21182, stock Autosport Clio Cup. Keep this grid separate from World Tour.
constexpr unsigned player=0x005A78E0,checkpoint_field=7100,road_size=207,hz=60;
constexpr auto checkpoint_name="/rig-clio-7100.state";
#elif defined(TOCA3)
// SLUS-21182, World Tour. Use the same player matrix as the desktop QA driver.
constexpr unsigned player=0x005A78E0,checkpoint_field=5100,road_size=231,hz=60;
constexpr auto checkpoint_name="/rig-osc-5100.state";
#else
constexpr unsigned player=0x005B2CE0,checkpoint_field=8000,road_size=314,hz=50;
#ifdef TOCA_ENDURANCE
constexpr auto checkpoint_name="/rig-dtm-16-8000.state";
#else
constexpr auto checkpoint_name="/rig-dtm-8000.state";
#endif
#endif
struct Waypoint { float x,z,limit; };
static std::vector<Waypoint> road;

// Only used to author a recording. Replays always read fixed input, even
// if the car has left the road. No guest memory or physics is modified.
Input drive(unsigned f){
    if(f<(hz==60?5201u:8470u)) return {};
    auto pose=ps2::g_ram+player;
    auto read=[&](int off){float v;std::memcpy(&v,pose+off,4);return v;};
    float x=read(48),z=read(56),fx=read(32),fz=read(40);
    if(!std::isfinite(x+z+fx+fz) || std::hypot(fx,fz)<.75f){invalid=true;return {};}
    static float lastX=x,lastZ=z,lastFx=fx,lastFz=fz,speed=0,yaw=0;
    speed+=.2f*(hz*std::hypot(x-lastX,z-lastZ)-speed);
    yaw+=.22f*(hz*std::atan2(lastFz*fx-lastFx*fz,lastFx*fx+lastFz*fz)-yaw);
    lastX=x;lastZ=z;lastFx=fx;lastFz=fz;
    float best=1e8f,px=x,pz=z;
    size_t next=0;
    for(size_t i=0;i<road.size();++i){
        const auto& a=road[i];
        const auto& b=road[(i+1)%road.size()];
        float dx=b.x-a.x,dz=b.z-a.z;
        float t=std::clamp(((x-a.x)*dx+(z-a.z)*dz)/std::max(.001f,dx*dx+dz*dz),0.f,1.f);
        float ax=a.x+t*dx,az=a.z+t*dz,d=(ax-x)*(ax-x)+(az-z)*(az-z);
        if(d<best){best=d;px=ax;pz=az;next=i+1;}
    }
    float ahead=std::clamp(10.f+.46f*speed,12.f,22.f),distance=0,tx=px,tz=pz,goal=23.f;
#ifdef TOCA3
    // The rolling introduction hands over a car at racing speed.
    ahead=std::clamp(13.f+.40f*speed,15.f,28.f);
    goal=28.f;
#endif
    for(size_t i=0;i<road.size() && distance<90;++i){
        const auto& b=road[(next+i)%road.size()];
        float dx=b.x-px,dz=b.z-pz,len=std::hypot(dx,dz);
        if(distance<ahead && len>.001f){
            float t=std::min(1.f,(ahead-distance)/len);
            tx=px+t*dx;tz=pz+t*dz;
        }
        distance+=len;
        goal=std::min(goal,std::sqrt(b.limit*b.limit+8*distance));
        px=b.x;pz=b.z;
    }
    float angle=std::atan2(fz*(tx-x)-fx*(tz-z),fx*(tx-x)+fz*(tz-z));
#ifdef TOCA3
    // Turn in before the outside edge of the two left bends. The original
    // DTM controller ran wide on the exit while unwinding the steering.
    float turn=std::clamp(1.7f*angle-.17f*yaw,-.88f,.88f);
#else
    float turn=std::clamp(1.15f*angle-.25f*yaw,-.88f,.88f);
#endif
    Input a;
    a.lx=unsigned(std::lround(128+126*turn));
    if(speed<goal-.35f) a.gas=255;
    if(speed>goal+1.f) a.brake=255;
    return a;
}

bool capture_frame(unsigned f,unsigned limit){
    return !clean && (f%500==0 || f+1==limit || (dtm && f>=checkpoint_field && f%50==0 && f<limit));
}
bool checkpoint(ps2::Options& o){
    if(!state) return true;
    auto file=folder+checkpoint_name;
    if(state==1){
        o.save_state_path=file;
        o.save_state_frame=checkpoint_field;
        return true;
    }
    return ps2::load_state(file) && ps2::frames_run()==checkpoint_field;
}
void prepare(unsigned f,unsigned fixed_through=0){
    if(!dtm || f>=inputs.size()) return;
#if defined(TOCA3) && !defined(TOCA_CLIO)
    // Keep the stock menu script until the private rolling-start checkpoint.
    if(f<=checkpoint_field) return;
#endif
    // The guest latches the host pad BEFORE on_vblank. Supply the next latch.
    if(!road.empty() && f>=(hz==60?checkpoint_field+101u:8320u)){
        // Warm the controller on a pinned prefix before authoring an extension.
        auto next=drive(f);
        if(f>fixed_through) inputs[f]=next;
    }
    const Input& a=inputs[f];
    ps2::set_pad_buttons(a.mask | (a.gas?0x4000:0) | (a.brake?0x8000:0));
    ps2::set_pad_axis(2,a.lx);
    ps2::set_pad_axis(3,a.ly);
    ps2::set_pad_pressure(14,a.gas);
    ps2::set_pad_pressure(15,a.brake);
}
void field(unsigned f){
    if(f>=rows.size()) return;
    Field& row=rows[f];
    row.end=stamp();
    row.cycles=ps2::now();
    if(dtm && f>=checkpoint_field){
        auto pose=ps2::g_ram+player;
        std::memcpy(&row.x,pose+48,4);
        std::memcpy(&row.z,pose+56,4);
        std::memcpy(&row.fx,pose+32,4);
        std::memcpy(&row.fz,pose+40,4);
    }
}
void before_present(unsigned f){
    rig_surface_ns=0;
    if(f<rows.size()) rows[f].beginPresent=stamp();
}
void after_present(unsigned f){
    if(f>=rows.size()) return;
    rows[f].endPresent=stamp();
    rows[f].surface=rig_surface_ns;
    rows[f].batches=rig_mobile_batches;
}
bool finish(){
    if(rows.empty() || invalid || overflow) return false;
    std::ofstream out(folder+"/rig-fields.txt");
    for(unsigned f=0;f<rows.size();++f){
        auto& r=rows[f];
        if(!r.end) continue;
        char line[256];
        std::snprintf(line,sizeof line,"%u %lld %lld %lld %llu %u %.9g %.9g %.9g %.9g %lld\n",
            f,r.end,r.beginPresent,r.endPresent,r.cycles,r.batches,r.x,r.z,r.fx,r.fz,r.surface);
        out<<line;
    }
    out.close();
    std::ofstream pad(folder+"/rig-polls.txt");
    for(const auto& p:polls){
        pad<<p.field<<' '<<p.time<<' ';
        for(unsigned j=0;j<p.size;++j){
            const char* hex="0123456789abcdef";
            pad<<hex[p.data[j]>>4]<<hex[p.data[j]&15];
        }
        pad<<'\n';
    }
    pad.close();
    if(!road.empty()){
        std::ofstream file(folder+"/rig-recorded.txt");
        for(unsigned f=1;f<inputs.size();++f){
            auto a=inputs[f];
            file<<f<<' '<<a.mask<<' '<<a.lx<<' '<<a.ly<<' '<<a.gas<<' '<<a.brake<<'\n';
        }
        file.close();
        if(!file) return false;
    }
    if(sample){
        std::ofstream gs(folder+"/rig-gif.bin",std::ios::binary);
        gs.write(reinterpret_cast<const char*>(packets.data()),packets.size());
        gs.close();
        if(!gs || packets.empty()) return false;
    }
    return out && pad && !polls.empty();
}
}

void rig_poll(unsigned f,const std::deque<std::uint8_t>& data,std::size_t at,unsigned size){
    if(rig::rows.empty()) return;
    if(!size || size>32 || rig::polls.size()>=100000 || at+size>data.size()){
        rig::invalid=true;
        return;
    }
    rig::Poll p{rig::stamp(),f,size,{}};
    for(unsigned j=0;j<size;++j) p.data[j]=data[at+j];
    rig::polls.push_back(p);
}
void rig_vblank(unsigned f){
    rig_render_field=f;
    rig_sampling=rig::sample && f-rig::sample<8;
}
void rig_packet(unsigned type,unsigned bytes,unsigned a,unsigned b,const void* payload){
    // Retain payloads only for ordinary GIF messages. Other queue entries
    // may contain process pointers or transfer tickets, not command bytes.
    const unsigned size=type==1 && a>=1 && a<=3 ? bytes:0;
    unsigned header[]={rig_render_field,type,bytes,a,b,size};
    auto& dst=rig::packets;
    if(dst.size()+sizeof header+size>96u*1024*1024){rig::overflow=true;return;}
    const auto offset=dst.size();
    dst.resize(offset+sizeof header+size);
    std::memcpy(dst.data()+offset,header,sizeof header);
    if(size) std::memcpy(dst.data()+offset+sizeof header,payload,size);
}

extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_rig(
        JNIEnv* e,jobject,jstring dir,jint limit,jboolean clean,jboolean dtm,jint sample,jint bench,jint state,jboolean drive){
    auto path=e->GetStringUTFChars(dir,nullptr);
    rig::folder=path;
    e->ReleaseStringUTFChars(dir,path);
    rig::dtm=dtm;
    rig::clean=clean;
    rig::sample=sample;
    rig::state=state;
    if(clean){
        auto file=rig::folder+"/runtime-waits.txt";
        if(!std::freopen(file.c_str(),"w",stderr)) rig::invalid=true;
    }else{
        setenv("PS2_QUEUE_STATS","1",1);
    }
    if(sample) rig::packets.reserve(96u*1024*1024);
    if(bench){
        setenv("PS2_GPU_BENCH",(std::to_string(bench)+",3").c_str(),1);
        setenv("PS2_GPU_BENCH_DETAIL","0",1);
    }
    rig::rows.resize(limit+1);
    rig::polls.reserve(2*limit);
    if(dtm){
        if(drive){
            std::ifstream line(rig::folder+"/rig-road.txt");
            rig::Waypoint p{};
            while(line>>p.x>>p.z>>p.limit && rig::road.size()<4096) rig::road.push_back(p);
            if(rig::road.size()!=rig::road_size){
                e->ThrowNew(e->FindClass("java/lang/IllegalArgumentException"),"invalid QA road");
                return;
            }
        }
        std::ifstream in(rig::folder+"/rig-input.txt");
        rig::inputs.resize(limit+1);
        for(int f=1;f<=limit;++f){
            auto& a=rig::inputs[f];
            int seq=0;
            if(!(in>>seq>>a.mask>>a.lx>>a.ly>>a.gas>>a.brake) || seq!=f ||
               a.mask>65535 || (a.lx|a.ly|a.gas|a.brake)>255){
                e->ThrowNew(e->FindClass("java/lang/IllegalArgumentException"),"invalid rig input");
                return;
            }
        }
    }
}
