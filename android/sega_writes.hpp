// Headless only. Track physical words regardless of GS page interpretation.
#pragma once
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>

namespace sega_writes {
using I=std::uint32_t;
constexpr I capacity=65536,words=1+capacity*8;
inline I first=0,field=0,packet=0,submit=0;
inline bool active(){return first && field-(first-1)<9;}
struct Shape { I packet,kind,lo,hi,flags,modes,fbp,zbp,formats; };
struct Command { I field,packet,submit,kind,offset,count; };
inline std::vector<Shape> shapes;
inline std::vector<Command> commands;
inline bool invalid=false;
inline void shape(const I* rec,const I* setup){
    if(!active()) return;
    shapes.push_back({packet,rec[1],rec[2],rec[3],setup[0],setup[7],setup[1],setup[5],
                      setup[3] | (setup[6]<<8) | (setup[2]<<16)});
}
template<class Params> void batch(Params& p,I prims){
    if(!active()) return;
    if(!prims || shapes.size()<prims){invalid=true;return;}
    p[61]=prims;
    p[62]=static_cast<I>(shapes.size()-prims);
}
template<class Commands,class Params> void stamp(const Commands& batch,Params& params){
    if(!active()) return;
    ++submit;
    for(const auto& c:batch){
        auto& p=params[c.param];
        if(p[63]) invalid=true;
        commands.push_back({field,packet,submit,I(c.pipeline),p[62],p[61]});
        p[63]=static_cast<I>(commands.size());
    }
}
void collect(I*);
inline bool finish(const std::string& path){
    std::vector<I> log(words);
    collect(log.data());
    const I rows=log[0];
    if(invalid || !rows || rows>capacity || shapes.empty() || commands.empty()) return false;
    std::ofstream out(path+"/sega-writes.bin",std::ios::binary);
    I header[]={0x31575a53,1,first,first+8,static_cast<I>(shapes.size()),static_cast<I>(commands.size()),rows,submit};
    out.write(reinterpret_cast<const char*>(header),sizeof header);
    out.write(reinterpret_cast<const char*>(shapes.data()),shapes.size()*sizeof(Shape));
    out.write(reinterpret_cast<const char*>(commands.data()),commands.size()*sizeof(Command));
    out.write(reinterpret_cast<const char*>(log.data()+1),rows*8*sizeof(I));
    out.close();
    std::fprintf(stderr,"[sega-writes] first=%u shapes=%zu commands=%zu stores=%u submits=%u invalid=%d\n",
                 first,shapes.size(),commands.size(),rows,submit,int(!out));
    return bool(out);
}
}
