// Controlled API failures and pacing gaps without any system scheduling changes.
#include "toca_hint.hpp"
#include <cassert>
#include <vector>

struct APerformanceHintManager {} manager;
struct APerformanceHintSession {} session;
using namespace toca_hint;
using Pilot=Producer<8000,8003,50>;
static_assert(Producer<5100,9000,60>::target==15666666);
static int fail=0,resolved=0,opened=0,closed=0;
static Time clock_ns=0;
static std::vector<Time> observed;
static Time now(){return ++clock_ns;}
static Api fake(){
    ++resolved;
    if(fail==1) return {};
    return {[]()->Manager*{return fail==2?nullptr:&manager;},
            [](Manager* m,const std::int32_t* ids,std::size_t n,Time target)->Session*{
                assert(m==&manager && n==1 && *ids==gettid() && target==19000000);
                if(fail==4) return nullptr;
                ++opened;
                return &session;
            },
            [](Manager* m)->Time{assert(m==&manager);return fail==3?-1:10000000;},
            [](Session* s,Time work){
                assert(s==&session);
                observed.push_back(work);
                return fail==5?32:0;
            },
            [](Session* s){assert(s==&session);++closed;}};
}

int main(){
    auto* out=std::tmpfile();
    assert(out);
    for(fail=0;fail<=10;++fail){
        observed.clear();
        resolved=opened=closed=0;
        const bool on=fail!=10;
        {
            Pilot p(true,on,fake);
            for(unsigned i=0;i<3 && !p.bad;++i){
                // Only work enters the report; the pacing interval must not.
                clock_ns+=5000000;
                p.begin(clock_ns);
                if(fail==7) p.begin(clock_ns);
                if(fail==8) break;
                clock_ns+=11000000+i;
                p.complete(8001+i+(fail==6),clock_ns+(fail==9?3:0),now);
            }
            assert(p.finish(out)==(fail==0 || !on));
            assert(!p.finish(out));
        }
        assert(resolved==int(on) && closed==opened && opened==int(on && !(fail>=1 && fail<=4)));
        if(!fail) assert((observed==std::vector<Time>{11000000,11000001,11000002}));
        else assert(observed.size()==(fail==5?1u:0u));
    }
    fail=0;
    { Pilot interrupted(true,true,fake); interrupted.begin(10); }
    assert(opened==1 && closed==1);
    std::fclose(out);
}
