// SCES-53247 SS1, private checkpoint 13900 only. Read guest state on the
// main thread at vblank. Only the recording process may steer from a pose.
#pragma once
#include "pilot_rig.hpp"
#include <array>

namespace wrc_stage {
using Vec=std::array<float,4>;
constexpr unsigned player=0x1cf0920, camera=0x5604c0, track=0xf04f90, station=0x1ccf890;
constexpr unsigned first=13900;
struct Sample {
    Vec position,back,velocity,road,eye,view,reported,normal;
};
static_assert(sizeof(Sample)==128);
static std::vector<Sample> samples;

inline Vec read(unsigned a){
    Vec v;
    std::memcpy(v.data(),ps2::g_ram+a,sizeof v);
    return v;
}
inline Sample pose(){
    return {read(player+48),read(player+32),read(player+144),read(station),
            read(camera+48),read(camera+32),read(station-32),read(station-16)};
}
inline void steer(rig::Input& input,const Sample& p){
    const auto& v=p.velocity;
    const float speed=std::hypot(v[0],v[2]);
    const float x=p.position[0], z=p.position[2], fx=-p.back[0], fz=-p.back[2];
    const float station_m=p.road[0];
    if(!std::isfinite(x+z+fx+fz+station_m+speed) || station_m<190 || station_m>650 ||
       std::hypot(fx,fz)<.75f || std::abs(p.road[1]*5475.f-station_m)>.02f){
        rig::invalid=true;
        return;
    }
    // At 50 Hz the game steers right toward decreasing world X when facing +Z.
    // Aim into the next bend; the release band avoids alternating brake and gas.
    const float look=std::clamp(5.f+.36f*speed,7.f,13.f);
    const float target=(station_m+look)*.2f;
    const unsigned i=unsigned(target);
    const auto a=read(track+32*i),b=read(track+32*(i+1));
    const float dx=a[0]+(b[0]-a[0])*(target-i)-x, dz=a[2]+(b[2]-a[2])*(target-i)-z;
    if(!std::isfinite(dx+dz) || std::hypot(dx,dz)>45.f){rig::invalid=true;return;}
    static float prevX=fx,prevZ=fz,yaw=0;
    yaw+=.23f*(50.f*std::atan2(prevX*fz-prevZ*fx,prevX*fx+prevZ*fz)-yaw);
    prevX=fx;prevZ=fz;
    const float angle=std::atan2(fx*dz-fz*dx,fx*dx+fz*dz);
    const float turn=std::clamp(2.35f*angle-.16f*yaw,-.9f,.9f);
    input.lx=unsigned(std::lround(128+126*turn));
    input.gas=speed<14.5f ? 255 : 0;
    input.brake=speed>16.f ? 255 : 0;
}
inline void prepare(unsigned f){
    if(!wrc_record && rig::inputs.empty()) return;
    if(f<first || f+1>=rig::inputs.size()) return;
    auto& a=rig::inputs[f+1];
    if(wrc_record && f>=14300) steer(a,pose());
    ps2::set_pad_buttons(a.mask|(a.gas?0x4000:0)|(a.brake?0x8000:0));
    ps2::set_pad_axis(2,a.lx);
    ps2::set_pad_axis(3,a.ly);
    ps2::set_pad_pressure(14,a.gas);
    ps2::set_pad_pressure(15,a.brake);
}
inline void field(unsigned f){
    if(f<=first || f>=rig::rows.size()) return;
    if(samples.empty()) samples.reserve(rig::rows.size()-first-1);
    if(f!=first+1+samples.size()) rig::invalid=true;
    auto& p=samples.emplace_back(pose());
    auto& row=rig::rows[f];
    row.x=p.position[0];row.z=p.position[2];row.fx=-p.back[0];row.fz=-p.back[2];
}
inline bool finish(){
    if(rig::invalid || samples.size()+first+1!=rig::rows.size() || samples.empty()) return false;
    std::ofstream out(rig::folder+"/wrc-stage.bin",std::ios::binary);
    const unsigned header[]={0x31535257,1,first+1,unsigned(samples.size()),sizeof(Sample),player,track,station};
    out.write(reinterpret_cast<const char*>(header),sizeof header);
    out.write(reinterpret_cast<const char*>(samples.data()),samples.size()*sizeof(Sample));
    out.close();
    std::fprintf(stderr,"[wrc-stage] first=%u samples=%zu author=%d invalid=%d\n",
                 first+1,samples.size(),int(wrc_record),int(!out));
    return bool(out);
}
}
