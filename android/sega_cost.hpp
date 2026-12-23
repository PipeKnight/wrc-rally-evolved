// Separate process, stock shader. Preserve the command and shape descriptors
// so the measured dispatch can be matched to the physical store journal.
#pragma once
#include "sega_writes.hpp"
namespace sega_cost {
using namespace sega_writes;
using U=std::uint64_t;
struct Span { I field,packet,command,kind; U start,end; };
inline std::vector<Span> spans;
inline I copies=0,dispatches=0;
inline double period=0;
inline void interval(I kind,const U* stamps){
    if(!stamps || !stamps[0] || stamps[1]<stamps[0] ||
       (!spans.empty() && spans.back().end>stamps[0])) {invalid=true;return;}
    if(kind==9) ++copies;
    else if(++dispatches>commands.size() || commands[dispatches-1].kind!=kind) invalid=true;
    spans.push_back({field,packet,dispatches,kind,stamps[0],stamps[1]});
}
inline bool finish(const std::string& path){
    if(invalid || !dispatches || dispatches!=commands.size() || copies!=9 ||
       !submit || shapes.empty() || !(period>0)) return false;
    std::ofstream out(path+"/sega-cost.bin",std::ios::binary);
    I head[]={0x31435a53,1,first,first+8,I(shapes.size()),dispatches,copies,submit};
    out.write(reinterpret_cast<const char*>(head),sizeof head);
    out.write(reinterpret_cast<const char*>(shapes.data()),shapes.size()*sizeof(Shape));
    out.write(reinterpret_cast<const char*>(commands.data()),commands.size()*sizeof(Command));
    out.write(reinterpret_cast<const char*>(&period),sizeof period);
    out.write(reinterpret_cast<const char*>(spans.data()),spans.size()*sizeof(Span));
    out.close();
    std::fprintf(stderr,"[sega-cost] first=%u shapes=%zu commands=%u copies=%u submits=%u tick=%.12g invalid=%d\n",
                 first,shapes.size(),dispatches,copies,submit,period,int(!out));
    return bool(out);
}
}
