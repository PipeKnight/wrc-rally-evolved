"""Extend the private rig in staging. No changes to the pinned engine."""
from pathlib import Path
import sys

import pilot_rig
from profile_frontend import once


HEADER = '#include "pilot_timeline.hpp"\n'


def queue_code(source):
    anchor="    if (lender_ && bytes >= kLendMin"
    source=once(source,anchor,"""    // Only the single-producer rig. Flush before a synchronous request,
    // a picture or a boundary, and keep the original forced flush on full.
    if(timeline::group && this==&g_render && timeline::active(timeline::producer)){
        if(type==kGif){ hold(); ++timeline::held; }
        else flush();
    }
"""+anchor)
    anchor="    published_ = write_;"
    source=once(source,anchor,anchor+"""
    if(this==&g_render && timeline::active(timeline::producer)) ++timeline::publications;""")
    source=once(source,"    if (head + pad + need - tail_seen_ > capacity_) [[unlikely]] {", """
    auto* sample=timeline::first && this==&g_render ?
        timeline::post(head,pad,capacity_,space_end(std::memory_order_acquire),
                       header.type,header.arg0,header.bytes):nullptr;
    if (head + pad + need - tail_seen_ > capacity_) [[unlikely]] {""")
    source=once(source,"if (head + pad + need - tail_seen_ > capacity_) wait_for_space(head + pad + need - capacity_);",
                """if (head + pad + need - tail_seen_ > capacity_) {
            if(sample) sample->blocked=timeline::now();
            wait_for_space(head + pad + need - capacity_);
            if(sample) sample->resumed=timeline::now();
        }""")
    source=once(source,"    if (!holding_ || write_ - published_ >= kBatchBytes) publish();",
                """    if(sample) sample->ready=timeline::now();
    if (!holding_ || write_ - published_ >= timeline::kib*1024u) publish();""")
    source=once(source,"        read_ += capacity_ - pos;", """        read_ += capacity_ - pos;
        if(timeline::first && this==&g_render) timeline::wrapping=timeline::now();""")
    anchor="    tail_.store(read_, std::memory_order_release);\n    if (producer_waiting_"
    return HEADER+once(source,anchor,"    if(this==&g_render) timeline::pop(start);\n"+anchor)


def gs_code(source):
    # A peek can be retried if the worker has spent its time allowance. Start
    # timing only when the worker actually commits to handling the message.
    anchor="        if(h.type==queue::kVblank) rig_vblank(h.arg0);"
    source=once(source,anchor,"        timeline::take(h.type,h.arg0);\n"+anchor)
    anchor="    for (std::uint32_t done = g_presented.load(); g_posted_presents - done > 2; done = g_presented.load()) queue::wait(g_presented, done, queue::Wait::Present);"
    return HEADER+once(source,anchor,"""    auto done=g_presented.load();
    const auto pending=g_posted_presents-done;
    const auto begin=timeline::active(timeline::producer)?timeline::now():0;
    const bool waiting=pending>timeline::flight;
    for (; g_posted_presents - done > timeline::flight; done = g_presented.load())
        queue::wait(g_presented, done, queue::Wait::Present);
    if(begin) timeline::limits.push_back({begin,waiting?timeline::now():begin,
        static_cast<unsigned>(frame_count()),pending,unsigned(sched_getcpu())});""")


def gpu_code(source):
    # Capture the packet which *emits* each command. Primitive ranges from
    # individual packets are associated with raster batches by stream order.
    anchor="\n};\n\n// The program a draw command runs."
    source=once(source,anchor,"""
    unsigned packet=static_cast<unsigned>(timeline::takes.size()), prims=0;"""+anchor)
    source=once(source,"    g_shape_params.push_back(param);",
                "    g_commands.back().prims=prims;\n    g_shape_params.push_back(param);")
    anchor="    const bool fresh_batch = b.prims.empty();\n    b.prims.append(rec, kPrimWords);"
    source=once(source,anchor,anchor+"""
    if(auto* t=timeline::current){ ++t->prims; t->textured+=(flags&2u)!=0; }""")
    anchor="    if (!source) offset = arena_append(bytes, n);"
    source=once(source,anchor,anchor+"""
    if(auto* t=timeline::current){ ++t->images; t->imageBytes+=n; }""")
    anchor="    wt::write(g_queue, g_cache, static_cast<std::uint64_t>(offset) * 4, to, static_cast<std::uint64_t>(words) * 4);"
    source=once(source,anchor,anchor+"\n    if(timeline::pass) timeline::pass->cache+=words*4;")
    anchor="    if (g_clut_loads + 2 >= kClutSlots) {"
    source=once(source,anchor,anchor+"\n        if(timeline::pass) ++timeline::clut_breaks;")
    anchor="void submit(WGPUTextureView present_view = nullptr) {"
    source=once(source,anchor,"""
WGPUQuerySet field_queries=nullptr;
WGPUBuffer field_resolve=nullptr,field_read[timeline::capacity]{};
"""+anchor)
    anchor="        g_query_read = make_buffer(16, WGPUBufferUsage_MapRead | WGPUBufferUsage_CopyDst);"
    source=once(source,anchor,anchor+"""
        if(timeline::first){
            timeline::period=pilot_tick_ns;
            qd.count=4;
            field_queries=wgpuDeviceCreateQuerySet(g_device,&qd);
            field_resolve=make_buffer(32,WGPUBufferUsage_QueryResolve | WGPUBufferUsage_CopySrc);
            for(auto& slot:field_read) slot=make_buffer(32,WGPUBufferUsage_MapRead | WGPUBufferUsage_CopyDst);
        }""")
    anchor="        wgpuSurfaceGetCurrentTexture(g_surface, &st);"
    source=once(source,"\n"+anchor+"\n    }", """
        if(timeline::pass) timeline::pass->acquire=timeline::now();
"""+anchor+"""
        if(timeline::pass) timeline::pass->acquired=timeline::now();
    }""")
    anchor="    const bool post_writes = async && post::mode() == 1;"
    source=once(source,anchor,anchor+"""
    auto* trace=timeline::pass;
    WGPUBuffer slot=nullptr;
    if(trace){
        if(!g_timestamps || trace->field || async || card_work ||
           (!present_view && g_clut_loads+2!=kClutSlots)){
            timeline::bad=true;
            trace=nullptr;
        }else{
            trace->field=timeline::consumer;
            trace->packet=timeline::takes.size();
            trace->offset=timeline::batches.size();
            trace->commands=g_commands.size();
            trace->arena=(g_arena.size()+g_shapes.begin)*4;
            trace->params=g_param_records.size()*kParamStride+(present_view?sizeof post::g_blit:0);
            trace->core=sched_getcpu();
            slot=field_read[trace-timeline::passes];
            for(const auto& c:g_commands){
                const auto& param=g_param_records[c.param];
                timeline::batches.push_back({c.packet,unsigned(c.pipeline),c.x,c.y,c.prims,
                    c.pipeline==kRaster?param[3]:0u,
                    (c.pipeline==kUpload || c.pipeline==kLoadClut)?param[1]:0u,
                    unsigned(c.mip)+2u*unsigned(c.strips)});
            }
            trace->prepare=timeline::now();
        }
    }""")
    source=once(source,"    const bool measure = g_timestamps && !g_query_pending",
                """    if(trace) trace->written=timeline::now();
    const bool measure = !trace && g_timestamps && !g_query_pending""")
    anchor="    if (measure) cd.timestampWrites = &writes;"
    source=once(source,anchor,anchor+"""
    if(trace){ writes.querySet=field_queries; cd.timestampWrites=&writes; }""")
    anchor="        encode_present(enc, present_view, nullptr);\n    }\n    if (async) {"
    source=once(source,anchor,"""        if(trace){
            writes.beginningOfPassWriteIndex=2;
            writes.endOfPassWriteIndex=3;
            encode_present(enc,present_view,&writes);
            wgpuCommandEncoderResolveQuerySet(enc,field_queries,0,4,field_resolve,0);
            wgpuCommandEncoderCopyBufferToBuffer(enc,field_resolve,0,slot,0,32);
        }else encode_present(enc, present_view, nullptr);
    }else if(trace){
        wgpuCommandEncoderResolveQuerySet(enc,field_queries,0,2,field_resolve,0);
        wgpuCommandEncoderCopyBufferToBuffer(enc,field_resolve,0,slot,0,16);
    }
    if (async) {""")
    anchor="        wgpuQueueSubmit(g_queue, 1, &cmd);\n    }\n    if (g_live) hw::live_wgpu_time"
    source=once(source,anchor,"""        if(trace) trace->submit=timeline::now();
        wgpuQueueSubmit(g_queue, 1, &cmd);
        if(trace){
            trace->submitted=timeline::now();
            WGPUBufferMapCallbackInfo cb=WGPU_BUFFER_MAP_CALLBACK_INFO_INIT;
            cb.mode=WGPUCallbackMode_AllowProcessEvents;
            cb.userdata1=trace;
            cb.callback=[](WGPUMapAsyncStatus status,WGPUStringView,void* data,void*){
                if(status==WGPUMapAsyncStatus_Success)
                    static_cast<timeline::Pass*>(data)->complete=timeline::now();
            };
            wgpuBufferMapAsync(slot,WGPUMapMode_Read,0,32,cb);
            timeline::advance();
        }
    }
    if (g_live) hw::live_wgpu_time""")
    anchor='extern "C" bool pilot_gpu_counters('
    return HEADER+once(source,anchor,"""
// Defer mapping results and the only blocking poll until after the run.
extern "C" void timeline_drain(){
    if(!field_queries) return;
    wgpuDevicePoll(g_device,true,nullptr);
    for(unsigned i=0;i<timeline::capacity;++i){
        auto& row=timeline::passes[i];
        if(row.complete){
            const void* src=wgpuBufferGetConstMappedRange(field_read[i],0,32);
            if(src) std::memcpy(row.ticks,src,row.acquire?32:16);
            wgpuBufferUnmap(field_read[i]);
        }
        wgpuBufferRelease(field_read[i]);
    }
    wgpuBufferRelease(field_resolve);
    wgpuQuerySetRelease(field_queries);
}

"""+anchor)


def instrument(base,out):
    (out/"queue.cpp").write_text(queue_code((base/"gs/queue.cpp").read_text()))
    for name,patch in (("gs.cpp",gs_code),("gpu.cpp",gpu_code)):
        file=out/name
        file.write_text(patch(file.read_text()))
    app=(out/"game.cpp").read_text()
    app=once(app,"    if(vm && env) vm->DetachCurrentThread();",
             "    timeline_drain();\n    if(vm && env) vm->DetachCurrentThread();")
    anchor='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    app=once(app,anchor,anchor+"""
    if(probeEnv && !timeline::finish(rig::folder)) return "Invalid timeline output";""")
    (out/"game.cpp").write_text(HEADER+'extern "C" void timeline_drain();\n'+app+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_timeline(
        JNIEnv*,jobject,jint first,jint depth,jint kib,jboolean group){
    timeline::configure(first,depth,kib,group);
}
""")


def generate(base,out,game="toca2"):
    pilot_rig.generate(base,out)
    if game=="rre":
        from motegi import producer
        app=out/"game.cpp"
        app.write_text(producer(app.read_text()))
    instrument(base,out)


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
