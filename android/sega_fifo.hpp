// Private recording of a pressure-mode race. Separate writers until the GS worker joins.
#pragma once
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>

namespace sega_fifo {
using U=std::uint64_t;
using I=std::uint32_t;
constexpr I first=10000,limit=11200;
inline I mode=~0u;
inline U now(){
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
struct Client {
    U enter,post,posted,returned,cycles,offset,qwords,action;
    std::uint8_t data[16];
};
struct Worker {
    U take,done,x,y,active,carried,carry,action;
    std::uint8_t data[16];
};
struct Transfer {
    U begin,copy,submitted,map,wait,ready,collected,serial,offset,bytes,armed,early;
};
struct Field {
    Client client[3];
    Worker worker[3];
    Transfer transfer;
    I issued,served,requests,invalid;
};
static_assert(sizeof(Field)==592);
inline Field fields[limit-first]{};
inline bool client_error=false;
inline Field* render=nullptr;
inline Transfer* pending=nullptr;
inline Client* client(I f,U cycles,U offset,I qwords,U buf,U pos,U reg){
    if(f<first || f>=limit) return nullptr;
    auto& a=fields[f-first];
    if(a.issued>=3 || qwords!=1 || offset!=16*a.issued || buf!=0x31081800 ||
       pos || reg!=0x400000004ull){client_error=true;return nullptr;}
    auto* c=&a.client[a.issued++];
    *c={now(),0,0,0,cycles,offset,qwords,0};
    return c;
}
inline Worker* take(I qwords,I action){
    if(!render) return nullptr;
    if(qwords!=1 || render->served>=3){render->invalid=1;return nullptr;}
    auto* w=&render->worker[render->served++];
    w->take=now(); w->action=action;
    return w;
}
inline void done(Worker* w,const std::uint8_t* src,I x,I y,bool active,I carried,const std::uint8_t* carry){
    if(!w) return;
    w->x=x; w->y=y; w->active=active; w->carried=carried;
    std::memcpy(&w->carry,carry,3);
    std::memcpy(w->data,src,16);
    w->done=now();
}
inline bool finish(const std::string& path){
    I requests=0,issued=0,served=0,prime=0,hits=0,early=0,armed=0,invalid=client_error;
    for(auto& f:fields){
        requests+=f.requests;
        issued+=f.issued;
        served+=f.served;
        early+=f.transfer.early!=0;
        armed+=f.transfer.armed!=0;
        invalid+=f.invalid || f.requests>1 || f.issued!=f.served || f.issued!=3*f.requests;
        for(I i=0;i<f.issued;++i){
            auto& c=f.client[i];
            auto& w=f.worker[i];
            prime+=c.action==1;
            hits+=c.action==2;
            invalid+=!w.done || !c.returned || w.action!=c.action || std::memcmp(w.data,c.data,16)!=0;
        }
    }
    invalid+=!requests || mode>=4;
    I header[]={0x31444653,1,mode,first,limit,sizeof(Field),requests,invalid};
    std::ofstream out(path+"/sega-fifo.bin",std::ios::binary);
    out.write(reinterpret_cast<const char*>(header),sizeof header);
    out.write(reinterpret_cast<const char*>(fields),sizeof fields);
    out.close();
    invalid+=!out;
    std::fprintf(stderr,"[sega-fifo] mode=%u transfers=%u issued=%u served=%u prime=%u hits=%u armed=%u early=%u invalid=%u\n",
                 mode,requests,issued,served,prime,hits,armed,early,invalid);
    return invalid==0;
}
}
