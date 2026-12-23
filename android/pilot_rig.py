"""Build a TOCA 2 measurement APK without changing either pinned runtime."""
from pathlib import Path
import sys
from profile_frontend import once


def generate(base, out):
    src = Path(__file__).parent
    app = (src / "game.cpp").read_text()
    app = once(app, '#include "pilot_profile.hpp"', '#include "pilot_profile.hpp"\n#include "pilot_rig.hpp"')
    app = once(app, 'if(env && (f%500==0 || f+1==ps2::g_options.max_frames))',
               'if(env && rig::capture_frame(f,ps2::g_options.max_frames))')
    app = once(app, '            ps2::gs::present(regs);', '''            rig::before_present(f);
            ps2::gs::present(regs);
            rig::after_present(f);''')
    app = once(app, 'ps2::set_pad_axis(2,p[0]);',
               'ps2::set_pad_axis(2,p[0]);\n    rig::prepare(ps2::frames_run()+1);')
    app = once(app, 'ps2::boot(entry,{name});', '''if(rig::dtm) o.rtc_epoch=1700000000;
    ps2::boot(entry,{name});
    if(!rig::checkpoint(o)) return "Invalid rig checkpoint";''')
    app = once(app, 'present();\n        overhead', '''present();
        rig::field(ps2::frames_run());
        overhead''')
    app = once(app, 'if(probeEnv) std::fflush(nullptr);',
               'if(probeEnv && !rig::finish()) return "Invalid rig output";\n    if(probeEnv) std::fflush(nullptr);')
    (out / "game.cpp").write_text(app)

    controller(base,out)

    gs = (base / "gs/gs.cpp").read_text()
    key = "        switch (h.type) {\n        case queue::kGif:"
    gs = once(gs, key, """        if(h.type==queue::kVblank) rig_vblank(h.arg0);
        if(rig_sampling) rig_packet(h.type,h.bytes,h.arg0,h.arg1,payload);
""" + key)
    (out / "gs.cpp").write_text("""extern bool rig_sampling;
void rig_vblank(unsigned);
void rig_packet(unsigned,unsigned,unsigned,unsigned,const void*);
""" + gs)

    gpu = (base / "gs/gpu/gpu.cpp").read_text()
    gpu = once(gpu, '    if ((++seen % 4096u)==1u) std::fprintf(stderr,"[mobile32]',
               '    ++rig_mobile_batches;\n    if ((++seen % 4096u)==1u) std::fprintf(stderr,"[mobile32]')
    gpu = once(gpu, '    ++g_vblanks;', '''    ++g_vblanks;
    if(g_vblanks+1==g_bench.vblank || g_bench.capturing)
        std::fprintf(stderr,"[rig-bench] vblank=%llu field=%u capturing=%d mobile=%d\\n",
            (unsigned long long)g_vblanks,rig_render_field,int(g_bench.capturing),int(mobile_color32));''')
    gpu = once(gpu, 'for (int trial = 0; trial < 3; ++trial) best = std::min(best, bench_time(bufs, v.skip, reps, v.restore, v.size_filter));',
               '''for (int trial=0; trial<3; ++trial) {
            double ms=bench_time(bufs,v.skip,reps,v.restore,v.size_filter);
            std::fprintf(stderr,"[rig-trial] %d %.6f %s\\n",trial,ms,v.name);
            best=std::min(best,ms);
        }''')
    # Strips and mobile32 share a pipeline selector. Bench the generic
    # pipeline first; never interpret that result as a mobile32 measurement.
    if gpu.count("wgpuSurfacePresent(g_surface);")!=3:
        raise ValueError("review presentation paths")
    gpu = gpu.replace("wgpuSurfacePresent(g_surface);", """rig_surface_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(
                std::chrono::steady_clock::now().time_since_epoch()).count();
            wgpuSurfacePresent(g_surface);""")
    (out / "gpu.cpp").write_text("extern long long rig_surface_ns;\nextern unsigned rig_mobile_batches,rig_render_field;\n" + gpu)
    link = once((src / "link.sh").read_text(), '"$src/game.cpp"', '-I"$src" "$tmp/game.cpp"')
    link = once(link, '"$runtime/libps2runtime.a" "${libs[@]}"', '"$tmp/runtime.a" "${libs[@]}"')
    (out / "link.sh").write_text(once(link, 'out=packages/', 'out=$tmp/packages/'))
    (out / "package.sh").write_text((src / "package.sh").read_text().replace('packages/$game', '$tmp/packages/$game'))


def controller(base,out):
    sio = (base / "iop/sio2.cpp").read_text()
    sio = once(sio, "    if (pad_log()) log_pad_command(port, cmd, in, p);", """    if(port==0 && cmd==0x42)
        rig_poll(ps2::frames_run(),g_out,at,out_size);
    if (pad_log()) log_pad_command(port, cmd, in, p);""")
    (out / "sio2.cpp").write_text(
        '#include <deque>\n#include <cstdint>\nvoid rig_poll(unsigned,const std::deque<std::uint8_t>&,std::size_t,unsigned);\n' + sio)


if __name__ == "__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]))
