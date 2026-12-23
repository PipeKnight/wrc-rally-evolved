"""Private indexed strip path for the main runtime. Reuse its ordered GPU batching."""
from pathlib import Path
import sys

import pilot_gs
import pilot_timeline
import ordered_clock
import ordered_shader
from profile_frontend import once


INCLUDE='#include "ordered_strip.hpp"\n'
PACKED=r"""
    if(ordered_strip::mode!=ordered_strip::Control && ordered_strip::mode!=ordered_strip::Spans){
        auto& t=ordered_strip::totals;
        ++t.calls;
        if(nreg!=3 || (regs&4095)!=0x512 || (g_state.prim&7)!=4) ++t.format;
        else if(!mobile_strip::accepts(count,regs,nreg,reg,g_state.prim,g_state.count)) ++t.partial;
        else if(count>256*3 || wide::enabled() || gsseq() || trace::any() || cpu_raster() ||
                !gpu_on() || gpu::scale()!=1) ++t.unsupported;
        else if(ordered_strip::mode==ordered_strip::Forced) ++t.forced;
        else {
            const auto prior=t;
            ordered_strip::issue<Vertex>(g_state,data,count/3,
                [](const Vertex* mesh,const std::uint8_t* indices,unsigned n){
                    gpu::ordered_draw(g_state,mesh,indices,n);
                });
            g_primitives+=t.kicks-prior.kicks;
            g_writes[5]+=t.vertices-prior.vertices-(t.adc-prior.adc);
            g_writes[13]+=t.adc-prior.adc;
            return;
        }
    }
"""

LIMITS=r"""
    WGPULimits active = WGPU_LIMITS_INIT;
    if(wgpuDeviceGetLimits(g_device,&active)!=WGPUStatus_Success) return give_up();
    std::fprintf(stderr,"[ordered-device] timestamp=%u subgroups=%u f16=%u dual=%u storage=%llu buffer=%llu bindings=%u"
                        " threads=%u shared=%u\n",
        unsigned(wgpuDeviceHasFeature(g_device,WGPUFeatureName_TimestampQuery)),
        unsigned(wgpuDeviceHasFeature(g_device,WGPUFeatureName_Subgroups)),
        unsigned(wgpuDeviceHasFeature(g_device,WGPUFeatureName_ShaderF16)),
        unsigned(wgpuDeviceHasFeature(g_device,WGPUFeatureName_DualSourceBlending)),
        (unsigned long long)active.maxStorageBufferBindingSize,(unsigned long long)active.maxBufferSize,
        active.maxStorageBuffersPerShaderStage,active.maxComputeInvocationsPerWorkgroup,active.maxComputeWorkgroupStorageSize);
"""


def gpu(code):
    head="void draw(const State &st, const Vertex *v, int count) {"
    begin=code.index(head)
    split=code.index("    std::uint32_t rec[kPrimWords] = {};",begin)
    end=code.index("\n}",split)
    # Keep one copy of the renderer's overlap checks, state transitions,
    # texture invalidation, shape records and tile-helper synchronization.
    # Only the invariant setup is shared across a strip. All original early
    # exits remain local to the individual primitive.
    body=code[begin+len(head):split]
    draw=code[split:end]
    if "cache.serial" not in draw or "b.prims.append(rec, kPrimWords);" not in draw:
        raise ValueError("review batch boundaries")
    replacement=r"""template<bool indexed>
static void draw_range(const State& st,const Vertex* mesh,int count,const std::uint8_t* indices,unsigned n) {
"""+body+r"""
    auto emit=[&](const Vertex* v){
"""+draw+r"""
    };
    if constexpr(indexed){
        for(unsigned i=0;i<n;++i) emit(mesh+indices[i]);
    }else emit(mesh);
}
void ordered_draw(const State& st,const Vertex* mesh,const std::uint8_t* indices,unsigned n){
    draw_range<true>(st,mesh,3,indices,n);
}
"""+head+r"""
    draw_range<false>(st,v,count,nullptr,1);"""
    code=code[:begin]+replacement+code[end:]
    code=once(code,"    g_adapter = adapter;",LIMITS+"    g_adapter = adapter;")
    # Only an assigned decode in this batch, after both setups' independent
    # wrap checks. Do not edit the CLUT ring, persisted cache keys or GS writes.
    anchor="            for (int k : kKey) same = same && o[k] == w[k];"
    code=once(code,anchor,anchor+"""
            if (!same && ordered_strip::reuse() && ordered_strip::same_direct(o,w)) {
                ++ordered_strip::direct_reuses;
                same=true;
            }""")
    anchor="    plan_decodes(prims);"
    code=once(code,anchor,anchor+"""
    if (ordered_strip::reuse()) {
        ordered_strip::decode_jobs+=g_decodes.size();
        for (const auto& d:g_decodes) ordered_strip::decode_words+=d.words;
    }""")
    anchor='    g_scale_edges = os::env("PS2_SCALE_EDGES") != "0";'
    code=once(code,anchor,anchor+"""
    tiles::enable_sample_spans(ordered_strip::precise() && g_scale==1 && !hw::enabled());
    if(ordered_strip::mode==ordered_strip::SmallTiles) g_tile=4;
    if(ordered_strip::mode==ordered_strip::LargeTiles) g_tile=16;""")
    return INCLUDE+code


def profile(code):
    # A separate oracle replay supplies the exact, pre-dispatch geometry and
    # ordered 16-bit tile lists behind each measured command. No time trial
    # opens either file. The GS-only runner has no EE frame counter.
    code=once(code,"frame_count() >= g_profile_from && frame_count() < g_profile_to",
              "ordered_strip::marker() >= g_profile_from && ordered_strip::marker() < g_profile_to")
    code=once(code,"static_cast<unsigned long long>(frame_count()), i, kEntryPoints[g_commands[i].pipeline]",
              "static_cast<unsigned long long>(ordered_strip::marker()), i, kEntryPoints[g_commands[i].pipeline]")
    anchor="            g_profile_to = z;"
    code=once(code,anchor,anchor+r"""
            if(ordered_strip::trace) {
                ordered_lists=os::open(std::string(path)+".bin","wb");
                if(!g_profile_out || !ordered_lists || !g_timestamps) return false;
                std::fprintf(stderr,"[ordered-profile] first=%llu end=%llu tick=%.12g\n",a,z,pilot_tick_ns);
            }""")
    code=once(code,"std::FILE *g_profile_out = nullptr;",
              "std::FILE *ordered_lists = nullptr;\nstd::FILE *g_profile_out = nullptr;")
    anchor="    g_shape_params.push_back(param);"
    code=once(code,anchor,r"""    if(ordered_lists && ordered_strip::marker()>=g_profile_from && ordered_strip::marker()<g_profile_to){
        if(job || g_strips || g_split || lists.strips || g_commands.size()>2048) std::abort();
        const auto& c=g_commands.back();
        const std::uint32_t desc[]={0x314c4750,ordered_strip::marker(),unsigned(g_commands.size()-1),
            prims,unsigned(b.setups.size()/kSetupWords),lists.tiles,lists.total,lists.words,
            unsigned(c.strips),unsigned(c.mip),unsigned(g_tile),snapshot};
        const auto save=[](const void* data,size_t n){
            if(n && std::fwrite(data,4,n,ordered_lists)!=n) std::abort();
        };
        save(desc,12);
        save(b.prims.data(),b.prims.size());
        save(b.setups.data(),b.setups.size());
        if(c.mip) save(b.mips.data(),b.mips.size());
        save(g_arena.data()+tile_offset,lists.words);
    }
"""+anchor)
    return code+r"""
namespace ps2::gs::gpu {
bool micro_batch(unsigned count,unsigned selector){
    // Close only the batch. Check that the entire sequence is still queued
    // together, without intervening submissions or other dispatches.
    flush_all();
    if(g_commands.size()!=count || g_commands.back().pipeline!=kRaster) return false;
    const auto& c=g_commands.back();
    return !ordered_strip::indexed_mip() || (c.strips && c.mip==selector);
}
bool close_ordered_trace(){
    return g_profile_out && ordered_lists && !std::fclose(g_profile_out) && !std::fclose(ordered_lists);
}
}
"""


def upload_trial(code):
    # A row-aligned first fragment can still be shorter than TRXREG.
    # Keep the declared size off the GPU and out of the texture cache key.
    anchor="struct PreOp {"
    code=once(code,anchor,anchor+"\n    std::uint32_t image_pixels=0;")
    anchor="    op.image = im.id;"
    code=once(code,anchor,anchor+"\n    op.image_pixels=im.total;")
    # region() is linear, but locate() masks the final address to 4 MiB.
    # Use the same conservative guard in the reference and the candidate.
    anchor="bool uploads_overlap(const PreOp &a, const PreOp &b) {"
    code=once(code,anchor,"""bool upload_may_wrap(const PreOp& op){
    return op.x1>2047 || op.y1>2047 ||
           (op.range.hi>kMemorySize && !ordered_strip::UploadRun::span(op.rec).hi);
}
"""+anchor+"""
    if(upload_may_wrap(a) || upload_may_wrap(b)) return true;""")
    anchor="    if (batch_conflict(op.range, op.clut)) emit_all();"
    code=once(code,anchor,"""    const bool wrap=!op.clut && upload_may_wrap(op);
    if(wrap) ++ordered_strip::uploads.wraps;
    if ((wrap && !g_batch.prims.empty()) || batch_conflict(op.range, op.clut)) emit_all();""")
    code=once(code,"void emit_pre() {","""void emit_pre() {
    ordered_strip::UploadRun run;
    const bool join=ordered_strip::join_uploads() && !g_live && !hwcache::g_on &&
                    !g_bench.configured && !g_profile_out && !post::enabled();""")
    anchor="                if (squares) g_commands.push_back({kUpload, std::min(squares, 1024u), (squares + 1023) / 1024, push_params({offset, count, squares, 1})});"
    code=once(code,anchor,"""                if(ordered_strip::upload_trial()){
                    auto& stats=ordered_strip::uploads;
                    ++stats.commands;
                    stats.records+=count;
                    stats.squares+=squares;
                    bool whole=true;
                    for(auto k=i;k<j;++k){
                        const auto& op=g_pre[k];
                        stats.pixels+=op.rec[7];
                        whole&=op.rec[7]==op.image_pixels;
                    }
                    if(!whole) run.used=0;
                    if(join && whole){
                        // Never cross emit_pre, a palette, a linear dispatch
                        // or a gap in the arena. Keep the 1-D dispatch limit.
                        const bool prev=run.used && !g_commands.empty() && g_commands.back().pipeline==kUpload;
                        auto* p=prev ? g_param_records[g_commands.back().param].data() : nullptr;
                        const bool adjacent=p && p[3]==1 && p[1]==run.used &&
                            p[0]+p[1]*16==offset && p[2]+squares<=1024;
                        if(run.append(records,count,adjacent)){
                            for(unsigned n=0;n<count;++n) records[n*16+11]+=p[2];
                            p[1]+=count;
                            p[2]+=squares;
                            g_commands.back().x=p[2];
                            ++stats.joined;
                            i=j;
                            continue;
                        }
                    }
                }
"""+anchor)
    anchor="        else dispatch_linear(kUpload, total, push_params({offset, count, total}));"
    return once(code,anchor,"""        else {
            run.used=0;
            if(ordered_strip::upload_trial()){
                auto& stats=ordered_strip::uploads;
                ++stats.commands;
                ++stats.linear;
                stats.records+=count;
                stats.pixels+=total;
            }
            dispatch_linear(kUpload, total, push_params({offset, count, total}));
        }""")


def ring_trial(code):
    # Keep the original epoch length and the same slot numbers. Before a
    # slot can wrap, emit_all closes even batches that read only old slots.
    # Subsequent dispatches run after those readers, just as when the
    # runtime reuses its snapshot scratch inside a single compute pass.
    anchor="    plan_decodes(prims);"
    code=once(code,anchor,anchor+"""
    if(ordered_strip::ring_trial()){
        if(auto* f=ordered_strip::ring.at(rig_render_field ? rig_render_field : ordered_strip::marker())){
            ++f->batches;
            f->prims+=prims;
            f->jobs+=g_decodes.size();
            for(const auto& d:g_decodes) f->words+=d.words;
        }
    }""")
    anchor="""    if (g_clut_loads + 2 >= kClutSlots) {
        emit_all();
        submit();
    }"""
    code=once(code,anchor,"""    if (g_clut_loads + 2 >= kClutSlots) {
        emit_all();
        auto& ring=ordered_strip::ring;
        const bool join=ordered_strip::defer_ring() && !ring.pending &&
            g_clut_loads+2==kClutSlots && !g_live && !hw::enabled() && !hwcache::g_on &&
            !g_bench.configured && !g_profile_out && !post::enabled() && !g_fifo_window &&
            g_pre.empty() && g_batch.prims.empty() && !g_commands.empty() &&
            g_commands.size()<=1024 && g_arena.size()+g_shapes.begin<=(2u<<20);
        if(ordered_strip::ring_trial()) ring.cut(rig_render_field ? rig_render_field : ordered_strip::marker(),join);
        if(join){
            // Only transient decode offsets can restart. Keep the queue
            // serial and all cached upload/texture protections in force.
            g_clut_loads=0;
            g_decoded_used=0;
        }else submit();
    }""")
    anchor="    if (g_live) hw::live_submitted();"
    code=once(code,anchor,anchor+"""
    if(ordered_strip::ring_trial() && g_clut_loads){
        if(auto* f=ordered_strip::ring.at(rig_render_field ? rig_render_field : ordered_strip::marker()))
            ++f->submits;
    }
    ordered_strip::ring.pending=false;""")
    anchor="            const auto width=ordered_strip::palette_width();"
    return once(code,anchor,"""            if(ordered_strip::ring_trial()){
                ordered_strip::ring.loads+=count;
                ++ordered_strip::ring.commands;
                if(auto* f=ordered_strip::ring.at(rig_render_field ? rig_render_field : ordered_strip::marker())){
                    f->loads+=count;
                    ++f->commands;
                }
            }
"""+anchor)


def generate(base,out,game,*,timeline=False):
    if game not in ("toca2","toca3"): raise ValueError("use a TOCA steering control")
    pilot_gs.generate(base,out,game)
    if timeline:
        pilot_timeline.instrument(base,out)
    p=out/"gs.cpp"
    code=p.read_text()
    anchor="void write_packed_run(const std::uint8_t *data, std::uint32_t count, std::uint64_t regs, std::uint32_t nreg, std::uint32_t reg) {"
    code=once(code,anchor,"namespace gpu { void ordered_draw(const State&,const Vertex*,const std::uint8_t*,unsigned); }\n"+anchor+PACKED)
    rgb='#ifdef __ANDROID__\n#define TOCA_RGB_CHECK\n#include "ordered_rgb.hpp"\n#endif\n'
    p.write_text(INCLUDE+rgb+code+'\n#include "ordered_micro.hpp"\n'
                 'ordered_strip::u32 ordered_strip::marker(){ return gs_probe::marker; }\n')
    p=out/"gpu.cpp"
    renderer=ordered_shader.specialize(profile(gpu(p.read_text())),(base/"gs/gpu/gs.wgsl").read_text())
    renderer=upload_trial(renderer)
    p.write_text(ordered_clock.gpu(ring_trial(renderer)) if not timeline else renderer)
    # Use the same APK for disc-free replay and uninstrumented GS delivery
    # on the live DTM route. No recorder or per-picture readbacks in live runs.
    p=out/"game.cpp"
    app=(out/"game.cpp").read_text()
    live=app[:app.index("    if(probeEnv){\n        gs_probe::configure")]
    app=live+app[app.index("    ps2::read_switches();",len(live)):]
    app=once(app,"\n        if(probeEnv) gs_probe::boundary(ps2::frames_run());","")
    app=once(app,'    if(probeEnv && !gs_probe::complete()) return "Invalid GS capture";',
             '    if(probeEnv) ordered_strip::report();')
    app=once(app,"    bool ok=gs_probe::replay(path,validate,stop);",
              """    if(ordered_strip::trace){
        if(!validate || stop) return false;
        setenv("PS2_GPU_PROFILE",("8700,8708,"+path+"/ordered-passes.txt").c_str(),1);
    }
    bool ok=stop==INT32_MAX ? ordered_strip::micro() : gs_probe::replay(path,validate,stop);
    if(ordered_strip::trace && !ps2::gs::gpu::close_ordered_trace()) return false;
    ordered_strip::report();""")
    app="namespace ps2::gs::gpu { bool close_ordered_trace(); }\nnamespace ordered_strip { bool micro(); }\n"+app
    if not timeline:
        anchor="    if(ordered_strip::trace && !ps2::gs::gpu::close_ordered_trace()) return false;"
        app='#include <string>\nnamespace ps2::gs::gpu { bool finish_ordered_clock(const std::string&); }\n'+once(
            app,anchor,anchor+"""
    if(ordered_strip::clock_first && (!ok || !ps2::gs::gpu::finish_ordered_clock(path))) return false;""")
    p.write_text(INCLUDE+app+r"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_ordered(JNIEnv*,jobject,jint mode,jboolean trace,jint clock){
    ordered_strip::mode=static_cast<ordered_strip::Mode>(mode);
    ordered_strip::trace=trace;
    ordered_strip::clock_first=clock;
}
""")
    p=out/"Probe.java"
    probe=once(p.read_text(),"    private native boolean gsReplay","    private native void ordered(int mode,boolean trace,int clock);\n    private native boolean gsReplay")
    probe=once(probe,'                if(!"verify".equals(mode)', '''                if("micro".equals(mode)){mode="prefix";stop=Integer.MAX_VALUE;}
                else if(stop==Integer.MAX_VALUE) throw new IllegalArgumentException("reserved stop");
                if(!"verify".equals(mode)''')
    anchor='            if(args.containsKey("gsReplay")){'
    valid="false" if timeline else ("args.containsKey(\"gsFirst\") ? (clock==9350 || clock==9384 || clock==9430) : clock==8700"
                                    if game=="toca2" else f"clock==5480 || clock==6100 || (clock=={pilot_gs.TOUR_MIXED} && (path==15 || path==47 || path==57)) || (clock=={pilot_gs.TOUR_OVERLAY} && (path==15 || path==50))")
    extra="false" if timeline else ("path==37 || path==38 || path==40 || path==41 || path==43 || path==44 || path==46 || path==49 || path==51 || path==53 || path==55 || path==58 || path==59 || path==60 || path==62 || path==63"
                                    if game=="toca2" else "path==36 || path==39 || path==42 || path==45 || path==47 || path==48 || path==50 || path==52 || path==54 || path==56 || path==57 || path==61")
    p.write_text(once(probe,anchor,f"""            Pilot.state(1);
            int path=Integer.parseInt(args.getString("ordered","0"));
            if(path<0 || (path>35 && !({extra}))) throw new IllegalArgumentException("bad ordered mode");
            boolean profile="1".equals(args.getString("gsProfile"));
            if(profile && !"verify".equals(args.getString("gsReplay"))) throw new IllegalArgumentException("profile requires verification");
            int clock=Integer.parseInt(args.getString("orderedClock","0"));
            if(clock!=0 && (path==36 || path==61 || !({valid}) || profile || !"time".equals(args.getString("gsReplay")) || args.containsKey("gsCore")))
                throw new IllegalArgumentException("bad ordered clock window");
            ordered(path,profile,clock);
"""+anchor))


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],timeline=sys.argv[4:]==["timeline"])
