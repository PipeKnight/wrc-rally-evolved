// Exercise the real placement guard without pinning the test process.
#include "toca_affinity.hpp"
#include <cassert>
#include <string>

namespace {
struct Fake {
    static inline int reads,writes,bad_read,bad_write,changed_read,extra_read,cpu;
    static inline unsigned bits;
    static void reset(){
        reads=writes=bad_read=bad_write=changed_read=extra_read=0;
        cpu=7;
        bits=255;
    }
    static int read(cpu_set_t& set){
        if(++reads==bad_read){errno=EINVAL;return -1;}
        unsigned value=reads==changed_read?127:bits;
        for(unsigned i=0;i<8;i++) if(value&(1u<<i)) CPU_SET(i,&set);
        if(reads==extra_read) CPU_SET(12,&set);
        return 0;
    }
    static int write(const cpu_set_t& set){
        if(++writes==bad_write){errno=EPERM;return -1;}
        assert(CPU_COUNT(&set)==(writes==1?1:8) && CPU_ISSET(7,&set));
        bits=writes==1?128:255;
        return 0;
    }
    static int core(){if(cpu<0) errno=ENODEV;return cpu;}
};
using Trial=toca_place::Producer<8000,11700,Fake>;
std::string report;
void record(const char* line){assert(report.empty());report=line;}
}

int main(){
    Fake::reset();
    {Trial p(false,true);p.observe(0);assert(p.finish(false,nullptr,record));}
    assert(!Fake::reads && !Fake::writes && report.empty());
    {Trial p(true,true);assert(Fake::bits==128);}
    assert(Fake::bits==255 && Fake::writes==2);
    for(std::string cause:{"ok","auto","stop","get","allowed","initial","initial-extra","set","armed",
                           "armed-extra","field","cpu","outside","migration","count","final","final-extra",
                           "restore","restored","restored-extra","secondary","overflow"}){
        Fake::reset();
        report.clear();
        const bool pin=cause!="auto" && cause!="stop" && cause!="outside";
        const bool valid=cause=="ok" || cause=="auto";
        if(cause=="get") Fake::bad_read=1;
        if(cause=="allowed") Fake::bits=127;
        if(cause=="initial") Fake::changed_read=2;
        if(cause=="initial-extra") Fake::extra_read=1;
        if(cause=="set") Fake::bad_write=1;
        if(cause=="armed") Fake::bad_read=3;
        if(cause=="armed-extra") Fake::extra_read=3;
        if(cause=="outside") Fake::bits=248;
        if(cause=="final") Fake::changed_read=4;
        if(cause=="final-extra") Fake::extra_read=4;
        if(cause=="restore" || cause=="secondary") Fake::bad_write=2;
        if(cause=="restored") Fake::bad_read=5;
        if(cause=="restored-extra") Fake::extra_read=5;
        FILE* file=std::tmpfile();
        assert(file);
        {
            Trial p(true,pin);
            for(unsigned f=8001;f<=11700;++f){
                if(cause=="auto") Fake::cpu=3+f%5;
                if(cause=="stop" && f==8014) break;
                if(cause=="count" && f==11700) break;
                if(f==10901){
                    if(cause=="cpu") Fake::cpu=-1;
                    if(cause=="outside") Fake::cpu=1;
                    if(cause=="migration" || cause=="secondary"){Fake::cpu=4;Fake::bits=255;}
                    if(cause=="field") continue;
                }
                p.observe(f);
            }
            if(cause=="overflow") p.observe(11701);
            assert(p.finish(cause=="stop",file,record)==valid);
            assert(!p.finish(false,file,record));
            const auto reason=valid || cause=="stop" ? "ok" : cause=="secondary" ? "migration" :
                              cause=="overflow" ? "field" : cause=="initial-extra" ? "allowed" :
                              cause.substr(0,cause.find('-'));
            assert(report.find(" cause="+reason+" ")!=std::string::npos);
            if(reason=="migration"){
                assert(report.find("next=10901 cause=migration field=10901 cpu=4 errno=0")!=std::string::npos);
                assert(report.find("fault=255:8:0")!=std::string::npos);
            }
            if(cause=="secondary" || cause=="restore") assert(p.restore_error==EPERM);
            if(cause=="cpu") assert(p.error==ENODEV);
            if(cause=="set") assert(p.error==EPERM && Fake::writes==1);
            if(!pin) assert(Fake::writes==0);
            assert((std::ftell(file)>3700)==valid);
            std::puts(report.c_str());
        }
        std::fclose(file);
        if(pin && cause!="allowed") assert(Fake::bits==255);
    }
}
