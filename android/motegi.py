"""Stage the four Motegi presentation paths in one private Android binary."""
from pathlib import Path
import sys

import pilot_rig
from profile_frontend import once


HEADER='#include "motegi.hpp"\n'


def gs(code):
    a="    queue::post(queue::kPresent, static_cast<std::uint32_t>(frame_count()), 0, &regs, sizeof regs);"
    code=once(code,a,"""    const auto picture=static_cast<unsigned>(frame_count());
    auto* entry=motegi::measured(picture)?&motegi::ee[picture-motegi::first]:nullptr;
    if(entry) entry->before=motegi::now();
"""+a)
    a="    for (std::uint32_t done = g_presented.load(); g_posted_presents - done > 2; done = g_presented.load()) queue::wait(g_presented, done, queue::Wait::Present);"
    return HEADER+once(code,a,"""    // Match the stock post-then-wait semantics between the two fences.
    const unsigned cap=motegi::boundary(picture) && motegi::mode<4?0:motegi::depth;
    auto done=g_presented.load();
    if(entry){
        entry->queued=motegi::now();
        entry->pending=g_posted_presents-done;
        entry->cap=cap;
    }
    for(;g_posted_presents-done>cap;done=g_presented.load())
        queue::wait(g_presented,done,queue::Wait::Present);
    if(entry){
        entry->back=motegi::now();
        entry->done=g_posted_presents-done;
    }""")


def gpu(code):
    a="void submit(WGPUTextureView present_view = nullptr) {"
    code=once(code,a,'#include "motegi_gpu.hpp"\n'+a)
    a="        g_query_read = make_buffer(16, WGPUBufferUsage_MapRead | WGPUBufferUsage_CopyDst);"
    code=once(code,a,a+"""
        motegi::period=pilot_tick_ns;
        if(motegi::detail){
            qd.count=4;
            motegi_queries=wgpuDeviceCreateQuerySet(g_device,&qd);
            motegi_resolve=make_buffer(32,WGPUBufferUsage_QueryResolve | WGPUBufferUsage_CopySrc);
            for(auto& slot:motegi_read) slot=make_buffer(32,WGPUBufferUsage_MapRead | WGPUBufferUsage_CopyDst);
        }""")
    a="    post::drain();  // the last picture is presented before this one's acquire"
    code=once(code,a,"""    auto* sample=motegi::picture();
    if(sample) sample->drain=motegi::now();
"""+a+"""
    if(sample){
        sample->drained=motegi::now();
        sample->width=g_surface_width;
        sample->height=g_surface_height;
        sample->format=g_surface_format;
        sample->scale=g_scale;
        for(auto v:blit) sample->add(v);
    }""")
    a="        wgpuSurfaceGetCurrentTexture(g_surface, &st);\n    }\n    ps2::hitch::enter_present_stage(nullptr);"
    code=once(code,a,"""        if(sample) sample->acquire=motegi::now();
        if(motegi::mode==0){
            st.texture=motegi_texture();
            st.status=WGPUSurfaceGetCurrentTextureStatus_SuccessOptimal;
        }else wgpuSurfaceGetCurrentTexture(g_surface,&st);
        if(sample){
            sample->acquired=motegi::now();
            sample->status=motegi::mode==0?0:unsigned(st.status);
        }
    }
    ps2::hitch::enter_present_stage(nullptr);""")
    a="""            rig_surface_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(
                std::chrono::steady_clock::now().time_since_epoch()).count();
            wgpuSurfacePresent(g_surface);
        }"""
    code=once(code,a,"""            if(motegi::mode!=0){
                rig_surface_ns=motegi::now();
                if(sample) sample->present=rig_surface_ns;
                const auto status=wgpuSurfacePresent(g_surface);
                if(sample){
                    sample->returned=motegi::now();
                    sample->handoff=status;
                }
            }
        }""")
    a="    const bool post_writes = async && post::mode() == 1;"
    code=once(code,a,a+"""
    auto* probe=present_view?motegi::picture():nullptr;
    if(probe){
        if(async || card_work || probe->prepare || rig_render_field+1!=motegi::current ||
                g_commands.empty() || g_commands.back().pipeline!=kDisplay) motegi::bad=true;
        probe->prepare=motegi::now();
        probe->commands=g_commands.size();
        for(const auto& cmd:g_commands){
            probe->add(unsigned(cmd.pipeline)+unsigned(cmd.mip)*16u+unsigned(cmd.strips)*32u);
            probe->add(cmd.x);probe->add(cmd.y);probe->add(cmd.param);
            probe->draws+=(cmd.pipeline==kRaster);
        }
    }
    const bool trace=probe && motegi_queries;
    auto slot=trace?motegi_read[motegi::current-motegi::first]:nullptr;""")
    code=once(code,"    const bool measure = g_timestamps && !g_query_pending",
              "    const bool measure = !trace && g_timestamps && !g_query_pending")
    a="    if (measure) cd.timestampWrites = &writes;"
    code=once(code,a,a+"""
    if(trace){writes.querySet=motegi_queries;cd.timestampWrites=&writes;}""")
    a="        encode_present(enc, present_view, nullptr);\n    }\n    if (async) {"
    code=once(code,a,"""        if(trace){
            writes.beginningOfPassWriteIndex=2;
            writes.endOfPassWriteIndex=3;
            encode_present(enc,present_view,&writes);
            wgpuCommandEncoderResolveQuerySet(enc,motegi_queries,0,4,motegi_resolve,0);
            wgpuCommandEncoderCopyBufferToBuffer(enc,motegi_resolve,0,slot,0,32);
        }else encode_present(enc, present_view, nullptr);
    }
    if (async) {""")
    a="        wgpuQueueSubmit(g_queue, 1, &cmd);\n    }\n    if (g_live) hw::live_wgpu_time"
    return HEADER+once(code,a,"""        if(probe) probe->submit=motegi::now();
        wgpuQueueSubmit(g_queue, 1, &cmd);
        if(probe) probe->submitted=motegi::now();
        if(trace){
            WGPUBufferMapCallbackInfo cb=WGPU_BUFFER_MAP_CALLBACK_INFO_INIT;
            cb.mode=WGPUCallbackMode_AllowProcessEvents;
            cb.userdata1=probe;
            cb.callback=[](WGPUMapAsyncStatus s,WGPUStringView,void* p,void*){
                if(s==WGPUMapAsyncStatus_Success)
                    static_cast<motegi::Picture*>(p)->complete=motegi::now();
            };
            wgpuBufferMapAsync(slot,WGPUMapMode_Read,0,32,cb);
        }
    }
    if (g_live) hw::live_wgpu_time""")


def producer(code):
    """Same pre-boot RTC and next-latch steering for presentation and exclusion probes."""
    code=once(code,"if(rig::dtm) o.rtc_epoch=1700000000;","if(probeEnv) o.rtc_epoch=1700000000;")
    return HEADER+once(code,"    rig::prepare(ps2::frames_run()+1);",
                       "    if(probeEnv) ps2::set_pad_axis(2,motegi::stick(ps2::frames_run()+1));")


def game(code):
    head='''extern "C" void motegi_boundary(unsigned);
extern "C" void motegi_shutdown();
'''
    code=producer(code)
    a="            rig::before_present(f);"
    code=once(code,a,"            motegi::current=f;\n"+a)
    a="            rig::after_present(f);"
    code=once(code,a,a+"""
            if(motegi::boundary(f)) motegi_boundary(f);
            motegi::current=0;""")
    a="    if(vm && env) vm->DetachCurrentThread();"
    code=once(code,a,"    if(probeEnv) motegi_shutdown();\n"+a)
    code=once(code,"if(!probeEnv && AAudio_createStreamBuilder",
              "if((!probeEnv || motegi::mode==3) && AAudio_createStreamBuilder")
    code=once(code,"if(active && !stop && !fastProbe()) AAudioStream_write(audio,samples,frames,5000000);",
              """if(active && !stop && !fastProbe()){
                        auto& a=motegi::audio;
                        const auto t=motegi::now();
                        const auto n=AAudioStream_write(audio,samples,frames,5000000);
                        a.ns+=motegi::now()-t;
                        ++a.calls;a.frames+=frames;
                        if(n<0) ++a.errors;
                        else {a.accepted+=n;a.shorts+=size_t(n)!=frames;}
                    }""")
    a="    std::thread consumer,geometry;"
    code=once(code,a,"""    if(motegi::mode==3 && (!audio || AAudioStream_getSampleRate(audio)!=48000 ||
       AAudioStream_getChannelCount(audio)!=2 || AAudioStream_getFormat(audio)!=AAUDIO_FORMAT_PCM_I16))
        return "Invalid Motegi audio stream";
"""+a)
    a="        rig::field(ps2::frames_run());"
    code=once(code,a,a+"""
        if(audio && motegi::boundary(ps2::frames_run())){
            auto& a=motegi::sound[ps2::frames_run()==motegi::last];
            a=motegi::audio;
            a.written=AAudioStream_getFramesWritten(audio);
            a.played=AAudioStream_getFramesRead(audio);
            a.xruns=AAudioStream_getXRunCount(audio);
            a.state=AAudioStream_getState(audio);
            a.before=motegi::now();
            a.status=AAudioStream_getTimestamp(audio,CLOCK_MONOTONIC,&a.position,&a.timestamp);
            a.after=motegi::now();
        }""")
    a='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    code=once(code,a,a+'''
    if(probeEnv && !motegi::finish(rig::folder)) return "Invalid Motegi output";''')
    return head+code+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_motegi(
        JNIEnv*,jobject,jint mode,jint depth,jboolean detail){
    motegi::mode=mode;motegi::depth=depth;motegi::detail=detail;
}
"""


def probe(code):
    a="    private native void timeline("
    code=once(code,a,"    private native void motegi(int mode,int depth,boolean detail);\n"+a)
    a="                HandlerThread thread=new HandlerThread"
    code=once(code,a,'''                int cell=Integer.parseInt(args.getString("motegi","-1"));
                int depth=Integer.parseInt(args.getString("flight","0"));
                boolean detail="1".equals(args.getString("motegiDetail"));
                boolean background="1".equals(args.getString("motegiBackground"));
                if(!testing || !direct || limit!=7000 || fast!=5500 || cell<0 || cell>3 ||
                   depth<1 || depth>2 || (detail && !clean) || dtm || window!=0 || (background && cell>=2))
                    throw new IllegalArgumentException("bad Motegi cell");
                motegi(cell,depth,detail);
                Motegi stage=background?null:Motegi.launch(getTargetContext(),args.getString("motegiLaunch"));
                result.putString("launch",background?"background":"foreground");
                android.util.Log.i("PS2Pilot","Motegi ready "+cell+" "+depth+" "+result.getString("launch"));
'''+a)
    start=code.index('                AtomicInteger count=new AtomicInteger();')
    end=code.index('\n            }\n            status="frame limit reached"',start)
    return code[:start]+'''                Motegi.Buffers buffers=new Motegi.Buffers();
                try(ImageReader reader=cell<2?ImageReader.newInstance(640,480,PixelFormat.RGBA_8888,4):null){
                    try{
                        if(cell==1){
                            thread.start();
                            reader.setOnImageAvailableListener(buffers,new Handler(thread.getLooper()));
                        }
                        Pilot.screen(cell<2?reader.getSurface():stage.target());
                        result.putString("result",Pilot.boot(file.getFd(),card.getPath(),limit,true));
                    }finally{
                        if(stage!=null){
                            stage.holdForSnapshots(args.getString("motegiLaunch"));
                            result.putString("motegiRelease",args.getString("motegiLaunch"));
                        }else android.util.Log.i("PS2Pilot","Motegi drained");
                        Pilot.screen(null);
                        if(cell==1){
                            reader.setOnImageAvailableListener(null,null);
                            thread.quitSafely();
                            thread.join();
                            buffers.onImageAvailable(reader);
                        }
                        boolean visible=background || stage.valid();
                        if(stage!=null) runOnMainSync(stage::finish);
                        if(!visible) throw new IllegalStateException("Motegi activity lost focus");
                    }
                }
                result.putInt("presented",buffers.count);
                result.putInt("acquireErrors",buffers.errors);
                try(BufferedWriter writer=new BufferedWriter(new FileWriter(new File(dir,"rig-images.txt")))){
                    for(int i=0;i<buffers.count;i++){
                        writer.write(Long.toString(buffers.acquired[i]));
                        writer.newLine();
                    }
                }'''+code[end:]


def generate(base,out):
    pilot_rig.generate(base,out)
    for name,patch in (("gs",gs),("gpu",gpu),("game",game)):
        file=out/(name+".cpp")
        file.write_text(patch(file.read_text()))
    (out/"Probe.java").write_text(probe((Path(__file__).parent/"Probe.java").read_text()))
    activity(out,'"$src/Probe.java"')


def activity(out,probe_path):
    file=out/"package.sh"
    code=once(file.read_text(),probe_path,'"$tmp/Probe.java" "$src/Motegi.java"')
    code=once(code,"  </application>",'''    <activity android:name="org.pipeknight.mobile.Motegi" android:screenOrientation="landscape" android:configChanges="orientation|screenSize|keyboardHidden|keyboard|navigation|uiMode|screenLayout|smallestScreenSize" android:exported="true" android:permission="android.permission.DUMP" android:excludeFromRecents="true"/>
  </application>''')
    file.write_text(code)


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]))
