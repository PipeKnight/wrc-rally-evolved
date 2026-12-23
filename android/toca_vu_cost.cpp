// One captured corpus, four separate dispatch tables. Keep case restores,
// frequency reads and full-state checks outside the price of a dispatch.
#include "cost_cases.hpp"
#include <algorithm>
#include <sched.h>
#include <time.h>

void register_norm_vu();
void register_quot_vu();
void register_affn_vu();
void toca_norm_report(bool);
void toca_quot_report(bool);
void toca_affn_report(bool);

struct Batch {
    std::vector<Case> cases;
    Key kicks=0,multiple=0;
};

static void verify(std::map<Key,Batch>& work){
    register_mobile_vu();
    arm=1;
    register_norm_vu();
    arm=2;
    register_quot_vu();
    arm=3;
    register_affn_vu();
    std::map<Key,Target> selected;
    for(auto t:targets)
        check(selected.emplace(t.key,t).second && tables[0].at(t.key).unit==1,"selected key");
    for(auto [k,p]:tables[0]) for(unsigned j=1;j<=3;++j){
        const auto q=tables[j].at(k);
        check(p.unit==q.unit,"wrong unit");
        for(unsigned i=0;i<j;++i)
            check((tables[i].at(k).function!=q.function)==selected.contains(k),"wrong dispatch");
    }
    U h[8];
    check(std::fread(h,sizeof h,1,stdin)==1 && h[0]==0x31435556 && h[1]==sizeof(Case) &&
          h[2]==2048 && h[3]==(dtm?30:46) && h[4]==(dtm?8700:5500) &&
          h[5]==(dtm?9700:6200) && h[6]==(dtm?4716088:3754796) && !h[7],"header");
    for(U i=0;i<h[2]+h[3];++i){
        Case c;
        check(std::fread(&c,sizeof c,1,stdin)==1,"truncated case");
        if(!selected.contains(c.key)) continue;
        const auto t=selected.at(c.key);
        check(c.entry==t.pc && c.top<1024 && c.size==sizeof c.r && c.r.vf[0].w[3]==ps2::fp::kOne &&
              c.field>=h[4] && c.field<h[5] && c.efu==t.efu,"case header");
        auto& b=work[c.key];
        b.cases.push_back(c);
        for(unsigned candidate=1;candidate<=3;++candidate){
            const auto prior=trace.kicks,multi=trace.multiple;
            compare(c,candidate);
            if(candidate==1){
                b.kicks+=trace.kicks-prior;
                b.multiple+=trace.multiple-multi;
            }
        }
    }
    check(std::getc(stdin)==EOF && trace.multiple,"incomplete corpus");
    for(auto t:targets){
        const auto& b=work.at(t.key);
        check(b.cases.size()==t.count,"missing program cases");
        std::printf("verified %016llX %u %llu %llu\n",(unsigned long long)t.key,t.count,
                    (unsigned long long)b.kicks,(unsigned long long)b.multiple);
    }
    std::fflush(stdout);
}

#ifdef __ANDROID__
static Key ns(clockid_t id){
    timespec t{};
    check(!clock_gettime(id,&t),"clock");
    return Key(t.tv_sec)*1000000000+t.tv_nsec;
}

static int frequency(){
    auto* f=std::fopen("/sys/devices/system/cpu/cpufreq/policy3/scaling_cur_freq","r");
    int value=0;
    check(f && std::fscanf(f,"%d",&value)==1 && value>0,"CPU frequency");
    std::fclose(f);
    return value;
}

static void measure(const std::map<Key,Batch>& work){
    cpu_set_t mask;
    CPU_ZERO(&mask);
    CPU_SET(4,&mask);
    check(!sched_setaffinity(0,sizeof mask,&mask),"placement");
    timed=true;
    constexpr char order[]="0123" "000000" "0123130220313210" "0123130220313210";
    constexpr size_t batch=8,rounds=48;
    alignas(64) static Case active[batch];
    for(unsigned trial=0;order[trial];++trial){
        arm=order[trial]-'0';
        const int before=frequency();
        for(auto t:targets){
            const auto& b=work.at(t.key);
            const auto fn=tables[arm].at(t.key).function;
            Key cpu=0,wall=0;
            timed_kicks=0;
            for(size_t pass=0;pass<rounds;++pass){
                check(sched_getcpu()==4,"migration");
                for(size_t i=0;i<b.cases.size();i+=batch){
                    const size_t n=std::min(batch,b.cases.size()-i);
                    std::memcpy(active,&b.cases[i],sizeof(Case)*n);
                    const Key start=ns(CLOCK_MONOTONIC),thread=ns(CLOCK_THREAD_CPUTIME_ID);
                    for(size_t j=0;j<n;++j){
                        current=&active[j];
                        fn(current->r,current->mem.data());
                    }
                    cpu+=ns(CLOCK_THREAD_CPUTIME_ID)-thread;
                    wall+=ns(CLOCK_MONOTONIC)-start;
                }
            }
            check(sched_getcpu()==4 && timed_kicks==rounds*b.kicks,"missing timed kick or migration");
            std::printf("cost %u %u %016llX %zu %llu %llu %llu\n",trial,arm,(unsigned long long)t.key,
                        rounds*t.count,(unsigned long long)timed_kicks,(unsigned long long)cpu,(unsigned long long)wall);
        }
        std::printf("clock %u %u 4 %d %d\n",trial,arm,before,frequency());
    }
    std::fflush(stdout);
}
#endif

int main(){
    std::map<Key,Batch> work;
    verify(work);
#ifdef __ANDROID__
    measure(work);
#endif
    toca_norm_report(true);
    toca_quot_report(true);
    toca_affn_report(true);
}
