// VUC1 diagnostic only. The generated differential includes the exact
// matrix edge cases and compares the entire machine state at kick and exit.
#include "dispatch_cases.hpp"
#include <sched.h>
#include <time.h>

void matrix_register() asm("matrix_Z16register_leaf_vuv");
void retained_register() asm("retained_Z16register_leaf_vuv");
void matrix_report(bool) asm("matrix_Z16toca_leaf_reportb");
void retained_report(bool) asm("retained_Z16toca_leaf_reportb");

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

int main(){
    register_mobile_vu();
    for(arm=1;arm<=3;++arm){
        if(arm==1) register_leaf_vu();
        if(arm==2) matrix_register();
        if(arm==3) retained_register();
        for(int i=0;i<arm;++i) check(table[i].at(LEAF_KEY)!=table[arm].at(LEAF_KEY),"folded programs");
        check(!std::fseek(stdin,0,SEEK_SET),"rewind VUC1");
        verify();
    }
    check(cases.size()==(LEAF_PC==24?640:712),"timed workload");
    cpu_set_t mask;
    CPU_ZERO(&mask);
    CPU_SET(4,&mask);
    check(!sched_setaffinity(0,sizeof mask,&mask),"core 4 unavailable");
    timed=true;
    // Warm every arm, then three stock pairs. Each arm occurs twice in
    // every position and every ordered transition occurs twice within rows.
    constexpr char order[]="0123" "000000" "0123130220313210" "0123130220313210";
    constexpr int batch=8,rounds=48;
    alignas(64) static Case work[batch];
    check(cases.size()%batch==0,"partial batch");
    for(int trial=0;order[trial];++trial){
        int id=order[trial]-'0';
        auto fn=table[id].at(LEAF_KEY);
        Key cpu=0,wall=0;
        const int start=frequency();
        kicks=0;
        for(int pass=0;pass<rounds;++pass){
            check(sched_getcpu()==4,"placement");
            for(size_t i=0;i<cases.size();i+=batch){
                // Exclude the 16 KiB restore. Work on the same small group
                // for each arm, without map lookups or actual GIF delivery.
                std::memcpy(work,&cases[i],sizeof work);
                const Key a=ns(CLOCK_MONOTONIC),b=ns(CLOCK_THREAD_CPUTIME_ID);
                for(auto& c:work){
                    current=&c;
                    fn(c.r,c.mem.data());
                }
                cpu+=ns(CLOCK_THREAD_CPUTIME_ID)-b;
                wall+=ns(CLOCK_MONOTONIC)-a;
            }
        }
        check(sched_getcpu()==4 && kicks==rounds*cases.size(),"incomplete trial");
        std::printf("dispatch %d %d 4 %u %llu %llu %d %d\n",trial,id,kicks,
                    (unsigned long long)cpu,(unsigned long long)wall,start,frequency());
    }
    toca_leaf_report(true);
    matrix_report(true);
    retained_report(true);
}
