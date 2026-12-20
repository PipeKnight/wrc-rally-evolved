#pragma once
#include <time.h>
#include <array>
#include <cstdint>
#include <algorithm>
#include <chrono>
#include <android/log.h>

#ifdef PS2_GPU
extern "C" bool pilot_gpu_counters(std::uint64_t*,std::uint64_t*,std::uint64_t*);
#endif

struct PilotProfile {
    using Clock=std::chrono::steady_clock;
    static double cpu(clockid_t clock) {
        timespec t{};
        if(clock_gettime(clock,&t)!=0) return -1;
        return t.tv_sec*1000.0+t.tv_nsec/1000000.0;
    }
    Clock::time_point last=Clock::now();
    double process=cpu(CLOCK_PROCESS_CPUTIME_ID), guest=cpu(CLOCK_THREAD_CPUTIME_ID);
    std::array<double,100> dt{};
    double sum=0;
    unsigned n=0;
    std::uint64_t samples=0, passes=0, ns=0, calls=0;
    // Called on the drawing thread. A count of zero means no valid GPU samples.
    void sample(unsigned long long field,bool gpu,bool fast,std::uint64_t interpreted) {
        if(field==0) return;
        auto now=Clock::now();
        double elapsed=std::chrono::duration<double,std::milli>(now-last).count();
        last=now; dt[n++]=elapsed; sum+=elapsed;
        if(n!=dt.size()) return;
        double p=cpu(CLOCK_PROCESS_CPUTIME_ID), g=cpu(CLOCK_THREAD_CPUTIME_ID);
        std::uint64_t t=0,m=0,k=0;
        bool timestamps=false;
#ifdef PS2_GPU
        if(gpu) timestamps=pilot_gpu_counters(&t,&m,&k);
#endif
        auto count=m-samples;
        double measured=(t-ns)/1e6;
        std::sort(dt.begin(),dt.end());
        __android_log_print(ANDROID_LOG_INFO,"PS2Pilot",
            "timing field=%llu fast=%d wall_ms=%.3f p95_ms=%.3f max_ms=%.3f process_cpu_ms=%.3f main_cpu_ms=%.3f other_cpu_ms=%.3f timestamps=%d gpu_sample_ms=%.4f samples=%llu passes=%llu vu1i_delta=%llu",
            field,int(fast),sum/n,dt[94],dt.back(),(p-process)/n,(g-guest)/n,((p-process)-(g-guest))/n,
            int(timestamps),count?measured/count:-1.0,
            (unsigned long long)count,(unsigned long long)(k-passes),(unsigned long long)(interpreted-calls));
        process=p; guest=g; calls=interpreted; ns=t; samples=m; passes=k; n=0; sum=0;
    }
};
