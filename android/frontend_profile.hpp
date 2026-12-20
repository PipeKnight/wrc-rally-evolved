// Diagnostic-only Android build. No geometry, packet bytes or disc contents are logged.
// Single producer required (no VU worker). The measured guest fields are half-open.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <unordered_set>
#include <map>
#include <ctime>
#include <utility>
#include "ps2/system.hpp"

namespace pilot_frontend {
using U = unsigned long long;
struct Unit {
    U calls=0, ns=0, qwords=0, kicks=0;
};
struct Capture {
    const unsigned start = PROBE_START;
    const unsigned end = PROBE_END;
    unsigned cursor=0;
    bool dumped=false;
    U bytes=0, bulk=0, repeated=0, unique=0, reused=0, samples=0;
    std::unordered_set<std::string> prev, now;
    std::map<std::pair<U,unsigned>, Unit> programs;
    Unit* active=nullptr;
    void finish() {
        if (dumped) return;
        dumped=true;
        for (auto &[key, r]:programs)
            std::fprintf(stderr, "[arch-vu] key=%016llX pc=%04X calls=%llu cpu_ns=%llu kick_qwords=%llu kicks=%llu\n",
                key.first,key.second,r.calls,r.ns,r.qwords,r.kicks);
        std::fprintf(stderr, "[arch-summary] start=%u end=%u fields=%llu unpack=%llu bulk=%llu repeated=%llu unique=%llu reused=%llu programs=%zu\n",
            start,end,samples,bytes,bulk,repeated,unique,reused,programs.size());
        std::fflush(stderr);
    }
    bool advance(unsigned f) {
        if (dumped || f+1<start) return false;
        if (f>=end) {finish();return false;}
        if (cursor!=f) {
            if (cursor+1==f) prev.swap(now); else prev.clear();
            now.clear();
            cursor=f;
            if (f>=start) ++samples;
        }
        return f>=start;
    }
    void input(unsigned f, const void* p, unsigned n) {
        if (dumped || f+1<start) return;
        bool measured=advance(f);
        if (measured) bytes+=n;
        if (dumped || n<128) return;
        auto [it,first]=now.emplace(static_cast<const char*>(p),n);
        if (!measured) return;
        bulk+=n;
        if (first) unique+=n;
        if (prev.count(*it)) {
            repeated+=n;
            if (first) reused+=n;
        }
    }
};
inline Capture& state() { static Capture capture; return capture; }
inline U cpu_ns() {
    timespec t{};
    clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t);
    return U(t.tv_sec)*1000000000+t.tv_nsec;
}
struct Measure {
    Unit data{}, *row=nullptr;
    U stamp=0;
    Measure(unsigned frame) {
        auto &c=state();
        if (!c.advance(frame)) return;
        c.active=&data;
        stamp=cpu_ns();
    }
    void identify(U key, unsigned pc) {
        auto &c=state();
        if (c.active==&data) row=&c.programs[{key,pc}];
    }
    ~Measure() {
        if (state().active==&data) state().active=nullptr;
        if (!row) return;
        row->ns+=cpu_ns()-stamp;
        ++row->calls;
        row->kicks+=data.kicks;
        row->qwords+=data.qwords;
    }
};
inline void kick(unsigned qwords) {
    if (Unit *u=state().active) {u->qwords+=qwords; ++u->kicks;}
}
} // namespace pilot_frontend
