"""Private single-producer VU1 dispatch probe. No code change in a timed APK."""
from pathlib import Path
import sys

import pilot_rig
from profile_frontend import once


def generate(base,out,game):
    first,end={"toca2":(8700,9700),"toca3":(5500,6200)}[game]
    pilot_rig.generate(base,out)
    vu=(base/"vu_micro.cpp").read_text()
    # Count both the fast cached path and the slow lookup. A compiled escape
    # can chain to a different address; record that dispatch in its own row.
    anchor="    g_chaining = true;"
    vu=once(vu,anchor,anchor+"""
    const auto probe_field=frame_count();
    const bool profiling=probe_field>=vu_probe::first && probe_field<vu_probe::end;
    bool chained=false;""")
    anchor="        if (plain && !live::ready()) {"
    vu=once(vu,anchor,"""        const auto started=profiling ? vu_probe::clock_ns(CLOCK_MONOTONIC) : 0;
        const auto prev=profiling ? interpreted_calls() : 0;
"""+anchor)
    for indent,key in (("                ","e.key"),("            ","g_entries[g_vu1_entry>>3].key")):
        anchor="\n"+indent+"g_vu1_entry = pc & 16383u;"
        vu=once(vu,anchor,anchor+f"""
{indent}if(frame_count()>=vu_probe::first && frame_count()<vu_probe::end)
{indent}    vu_probe::capture(frame_count(),g_vu1_entry,g_top,g_itop,{key},
{indent}        toca_efu_program(g_vu1_code,g_vu1_entry) && toca_efu_enabled(),g_vu1,g_vu1_mem);""")
    anchor="        if (g_chained < 0) break;"
    vu=once(vu,anchor,"""        if(profiling){
            const auto elapsed=vu_probe::clock_ns(CLOCK_MONOTONIC)-started;
            auto& e=g_entries[(pc & 16383u)>>3];
            const bool missed=interpreted_calls()!=prev;
            auto& r=vu_probe::program(probe_field,pc&16383u,e.key,missed,chained);
            if(!r.calls){
                r.bound=e.function!=nullptr;
                r.registered=g_programs.count(e.key);
                r.efu=toca_efu_program(g_vu1_code,pc&16383u);
                r.timed=r.efu && toca_efu_enabled();
                if(missed) vu_probe::image(e.key,pc&16383u,g_vu1_code);
            }
            r.wall+=elapsed;
            if(missed) r.cpu+=vu_probe::miss_cpu;
            ++r.calls;
        }
        chained=true;
"""+anchor)
    vu=once(vu,"    run_fast(unit, pc);","""    const auto start_cpu=unit==1 ? vu_probe::clock_ns(CLOCK_THREAD_CPUTIME_ID) : 0;
    run_fast(unit, pc);
    if(unit==1) vu_probe::miss_cpu=vu_probe::clock_ns(CLOCK_THREAD_CPUTIME_ID)-start_cpu;""")
    (out/"vu_micro.cpp").write_text(f'#define VU_FIRST {first}\n#define VU_END {end}\n#include "ps2/cpu.hpp"\n#include "vu_probe.hpp"\n'+vu)
    host=out/"game.cpp"
    anchor='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    host.write_text("namespace vu_probe { bool finish(const char*); }\n"+once(host.read_text(),anchor,anchor+"""
    if(probeEnv && !vu_probe::finish(rig::folder.c_str())) return "Invalid VU1 trace";"""))


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
