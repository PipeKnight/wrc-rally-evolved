"""Generate a read-checked, non-playable CPU floor probe in private staging."""
from pathlib import Path
import sys

import native_kernel
import pilot_rig
from profile_frontend import once


HEADER='#include "floor_placement.hpp"\n'


def gs_code(code):
    anchor="        switch (h.type) {\n        case queue::kGif:"
    code=once(code,anchor,"""        floor_probe::message(h.type,h.arg0,h.arg1,payload,h.bytes);
"""+anchor)
    anchor="            on_present(regs);"
    code=once(code,anchor,"""            if(floor_probe::collecting){
                floor_probe::draws.put(g_primitives,h.arg0,"primitive-count");
                    floor_probe::registers<State,Vertex>(g_state,h.arg0);
            }
"""+anchor)
    # Keep GS writes, primitive assembly, SIGNAL, FINISH and LABEL. Cut only
    # the handoff to gpu.cpp. A read without verified data rejects this mode.
    code=once(code,"bool gpu_on() { return gpu::mode() != gpu::Mode::off; }",
              "bool gpu_on() { return !floor_probe::sink() && gpu::mode() != gpu::Mode::off; }")
    if "gpu::draw(g_state,vertices,3);" in code:
        code=once(code,"gpu::draw(g_state,vertices,3);","if(!floor_probe::sink()) gpu::draw(g_state,vertices,3);")
    anchor="void read_image(std::uint8_t *data, std::uint32_t qwords) {"
    code=once(code,anchor,anchor+"""
    if(floor_probe::in_range(frames_run())){
        floor_probe::fail("unexpected-fifo",frames_run(),++floor_probe::fifo);
        ps2::halt("Unverified GS read");
        return;
    }""")
    anchor="std::uint64_t read_privileged(std::uint32_t address) {"
    code=once(code,anchor,"static std::uint64_t floor_privileged(std::uint32_t address) {")
    anchor="void write_privileged(std::uint32_t address, std::uint64_t value) {"
    code=once(code,anchor,"""std::uint64_t read_privileged(std::uint32_t address) {
    const auto value=floor_privileged(address);
    floor_probe::read(frames_run(),ps2::now(),address,value);
    return value;
}

"""+anchor)
    return HEADER+code


def gif_code(code):
    anchor="void render(int path, const std::uint8_t *data, std::uint32_t qwc) {"
    code=once(code,anchor,'#include "floor_gif.hpp"\n\n'+anchor)
    anchor="    GsSink sink{path};\n    walk(g_paths[path], data, qwc, sink);"
    return HEADER+once(code,anchor,"""    if(floor_probe::collecting && floor_probe::mode==floor_probe::Record){
        PlanSink plan{{path}};
        walk(g_paths[path],data,qwc,plan);
        PlanSink::emit(0);
        return;
    }
    GsSink sink{path};
    if(floor_probe::collecting && floor_probe::mode==floor_probe::Parsed){
        if(!floor_probe::bad && !PlanSink::replay(sink,data,qwc))
            floor_probe::fail("GIF-plan",floor_probe::marker,floor_probe::ops.pos);
        return;
    }
    walk(g_paths[path], data, qwc, sink);""")


def queue_code(code):
    anchor="    if (ring_bytes) std::memcpy(at + sizeof header, data, ring_bytes);"
    code=once(code,anchor,"""    if (ring_bytes) {
        floor_probe::Scope copying(g_role==Role::Emulation && floor_probe::profiling,1);
        if(copying.on) floor_probe::copy_bytes+=ring_bytes;
        std::memcpy(at+sizeof header,data,ring_bytes);
    }""")
    anchor="    } else {\n        futex_wait(posted_, seen, timeout_ms);"
    code=once(code,anchor,"""    } else {
        const auto t=now_ns();
        futex_wait(posted_, seen, timeout_ms);
        floor_probe::total.wait[5]+=now_ns()-t;""")
    for var,kind in (("t0","why"),("w0","Wait::RingFull")):
        anchor=f"{var} = wait_stats() ? now_ns() : 0;"
        code=once(code,anchor,f"""{var} = now_ns();
    const auto wait_cpu=floor_probe::requested!=-2 && g_role==Role::Emulation ?
        floor_probe::time_ns(CLOCK_THREAD_CPUTIME_ID):0;""")
        code=once(code,f"if ({var}) note_wait({kind}, now_ns() - {var});",
                  f"""floor_probe::total.wait[unsigned({kind})]+=now_ns()-{var};
    if(wait_cpu) floor_probe::main_wait_cpu+=floor_probe::time_ns(CLOCK_THREAD_CPUTIME_ID)-wait_cpu;""")
    anchor="void Ring::pop(const Header &header) {"
    return HEADER+once(code,anchor,anchor+"""
    if(this==&g_vu && header.type==kPresent) floor_probe::sample(1,header.arg0);""")


def vif(code):
    anchor="    if (shadow(unit)) gs::queue::vu().post(gs::queue::kVif1, count, 0, words, count * 4);"
    # Shadow excludes the enqueue. A nested copy is charged to copy.
    return HEADER+once(code,anchor,anchor+"""
    floor_probe::Scope mirror(shadow(unit) && floor_probe::profiling,2);
    if(mirror.on) floor_probe::shadow_words+=count;""")


def interpreter(code):
    # Record mode only. Count entry PCs and actual instruction fetches
    # independently: interpreter control flow can leave the forced region.
    anchor="    ++g_entries;"
    code=once(code,anchor,anchor+"""
    if(floor_probe::profiling) ++floor_probe::entries;""")
    anchor="            const Insn i = fetch(pc);"
    code=once(code,anchor,"""            if(floor_probe::profiling){
                floor_probe::interp_pc.store(pc,std::memory_order_relaxed);
                ++floor_probe::fetched;
                floor_probe::guarded+=pc>=0x00257220 && pc<0x00257600;
            }
"""+anchor)
    return HEADER+code


def host(code,game):
    if game=="rre":
        from motegi import producer
        code=producer(code)
        code=once(code,"if(env && rig::capture_frame(f,ps2::g_options.max_frames))",
                  "if(env && floor_probe::mode==floor_probe::Record && (f==6000 || f==6500 || f==6999))")
    if game=="wrc":
        code=once(code,"    ps2::boot(entry,{name});","    o.rtc_epoch=1700000000;\n    ps2::boot(entry,{name});")
        anchor='#include "pilot_profile.hpp"'
        code=once(code,anchor,anchor+'\n#include "pilot_rig.hpp"')
        # WRC has no verified player-pose address. Check the same three
        # pictures as the coverage pilot, only on the untimed record pass.
        code=once(code,'if(env && (f%500==0 || f+1==ps2::g_options.max_frames))',
                  'if(env && floor_probe::mode==floor_probe::Record && (f==14000 || f==14500 || f==14599))')
        code=once(code,'            ps2::gs::present(regs);',"""            rig::before_present(f);
            ps2::gs::present(regs);
            rig::after_present(f);""")
        code=once(code,'present();\n        overhead','present();\n        rig::field(ps2::frames_run());\n        overhead')
        code=once(code,'if(probeEnv) std::fflush(nullptr);',
                  'if(probeEnv && !rig::finish()) return "Invalid rig output";\n    if(probeEnv) std::fflush(nullptr);')
    code=once(code,'            ps2::gs::present(regs);',
              '            if(!floor_probe::sink()) ps2::gs::present(regs);')
    code=once(code,'            rig::after_present(f);',
              '            rig::after_present(f);\n            floor_probe::sample(2,f);')
    anchor='        rig::field(ps2::frames_run());'
    code=once(code,anchor,anchor+"""
        const unsigned f=ps2::frames_run();
        floor_probe::sample(0,f);
        floor_probe::placement(f);
        if(floor_probe::mode==floor_probe::Record){
            if(f==floor_probe::first){
                mobile_clock::start(0);
                floor_probe::profiling=true;
            }
            if(f==floor_probe::last-100){
                floor_probe::profiling=false;
                mobile_clock::finish(0);
                std::fprintf(stderr,"[floor-interp] entries=%llu fetches=%llu guarded=%llu copies=%llu shadowWords=%llu\\n",
                    floor_probe::entries,floor_probe::fetched,floor_probe::guarded,
                    floor_probe::copy_bytes,floor_probe::shadow_words);
            }
        }
        floor_probe::state(f,ps2::now(),ps2::iop::cycles(),
            &ps2::g_cpu,sizeof ps2::g_cpu,&ps2::iop::g_cpu,sizeof ps2::iop::g_cpu,
            ps2::g_ram,ps2::kRamSize,ps2::iop::g_ram,ps2::iop::kRamSize);
        if(floor_probe::in_range(f)){
            struct Check : ps2::state::Stream {
                unsigned frame;
                explicit Check(unsigned f):Stream(true),frame(f){}
                void bytes(void* p,std::size_t n) override {
                    floor_probe::snapshots.block(p,n,frame,"timers-hardware");
                }
            } check(f);
            ps2::hw::state(check);
            ps2::iop::hw::state(check);
            floor_probe::guest.put(floor_probe::snapshots.pos,f,"hardware-size");
        }
        if(floor_probe::bad){ps2::halt("Floor divergence");return;}""")
    anchor='        if(fastProbe()) { next=Clock::now(); return; }'
    code=once(code,anchor,'        if(floor_probe::mode && f>=floor_probe::first-30) return;\n'+anchor)
    anchor='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    code=once(code,anchor,"""    if(probeEnv && !floor_probe::finish(rig::folder)) return "Invalid floor measurement";
    if(probeEnv && !floor_probe::save_placement(rig::folder)) return "Invalid placement";
"""+anchor)
    return HEADER+'''#include "iop/iop.hpp"
#include "ps2/state.hpp"
#include "hw.hpp"
#include "iop/hw.hpp"
#include "floor_sampler.hpp"
'''+code+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_floor(
        JNIEnv*,jobject,jint mode,jint start,jint limit){
    floor_probe::configure(mode,start,limit,rig::folder);
#ifdef WRC
    setenv("PILOT_STATE",(rig::folder+"/qa-wrc-benchmark-13900-v1.state").c_str(),1);
#endif
}
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_placement(
        JNIEnv*,jobject,jint core){
    if(core==-1 || (core>=3 && core<=7)) floor_probe::requested=core;
    else floor_probe::fail("unknown-core",0,core);
}
"""


def generate(base,out,game,level):
    if game not in ("toca2","wrc","rre") or level not in (("stock",) if game=="rre" else ("O1","O3")):
        raise ValueError("unsupported floor build")
    if game!="wrc":
        pilot_rig.generate(base,out)
    else:
        native_kernel.generate(base,out,game,"coverage")
        pilot_rig.controller(base,out)
    for name,edit in (("gs.cpp",gs_code),("game.cpp",lambda s: host(s,game))):
        file=out/name
        file.write_text(edit(file.read_text()))
    (out/"gif.cpp").write_text(gif_code((base/"gs/gif.cpp").read_text()))
    (out/"queue.cpp").write_text(queue_code((base/"gs/queue.cpp").read_text()))
    (out/"vif.cpp").write_text(vif((base/"vif.cpp").read_text()))
    (out/"interp.cpp").write_text(interpreter((base/"interp.cpp").read_text()))
    sampler=(Path(__file__).parent/"cpu_probe.hpp").read_text()
    sampler=once(sampler,"    timer_t timer{};","    std::atomic<uintptr_t> guest[16000]{};\n    timer_t timer{};")
    anchor="    if(pos<16000) d.pcs[pos].store("
    sampler=once(sampler,anchor,"""    if(pos<16000) d.guest[pos].store(floor_probe::interp_pc.load(std::memory_order_relaxed) |
        (uintptr_t(floor_probe::region.load(std::memory_order_relaxed))<<32),std::memory_order_relaxed);
"""+anchor)
    anchor='        std::fprintf(stderr,"[sample-%d]%s\\n",index,line);'
    sampler=once(sampler,anchor,anchor+"""
        p=0;
        for(unsigned j=i;j<i+32 && j<n;++j)
            p+=snprintf(line+p,sizeof(line)-p," %lx",(unsigned long)d.guest[j].load());
        std::fprintf(stderr,"[sample-interp]%s\\n",line);""")
    (out/"floor_sampler.hpp").write_text(sampler)
    rig=(Path(__file__).parent/"pilot_rig.hpp").read_text()
    anchor="    rig::polls.push_back(p);"
    (out/"pilot_rig.hpp").write_text(once(rig,anchor,"    floor_probe::poll(f,p.data,p.size);\n"+anchor))
    link=(out/"link.sh").read_text()
    if game=="rre":
        # Match the original Motegi EE archive selected by link.sh.
        probe=(Path(__file__).parent/"Probe.java").read_text()
        probe=once(probe,"limit!=(dtm?8900:14600)","dtm || limit!=7000 || fast!=5500")
        (out/"Probe.java").write_text(once(probe,"floor(exclude,dtm?8700:14300,limit);","floor(exclude,6500,limit);"))
        package=out/"package.sh"
        package.write_text(once(package.read_text(),'"$src/Probe.java"','"$tmp/Probe.java"'))
    else:
        link=once(link,"extra=()",'''extra=()
# Cold floor archives can be retained compressed between experiments.
floor_archive() {
    local path="$1/libps2game.a"
    if [[ -s "$path" ]]; then printf '%s' "$path"; return; fi
    gzip -dc "$path.gz" > "$tmp/$1.a" || return 1
    printf '%s' "$tmp/$1.a"
}
'''+f'main=$(floor_archive ee-{level}-$game)')
        link=once(link,'"$p/libps2game.a" "${extra[@]}"','"$main" "${extra[@]}"')
        link=once(link,'overlay="$WRC_OVERLAY_DIR/$abi-overlay/libps2game.a"',f'overlay=$(floor_archive ee-{level}-wrc-offline)')
    link=once(link,'-laaudio -landroid','-lz -laaudio -landroid')
    link=once(link,',-s,-soname',',-soname')
    link+='\nllvm-nm -n -S --defined-only "$out/libpilot.so" > "$tmp/native.nm"\nllvm-strip --strip-all "$out/libpilot.so"\n'
    (out/"link.sh").write_text(link)


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),*sys.argv[3:])
