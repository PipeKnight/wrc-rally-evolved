// Private per-disc APK runner. One boot per process, no live compilation or network.
#include "ps2/disc.hpp"
#include "ps2/system.hpp"
#include <aaudio/AAudio.h>
#include <android/native_window_jni.h>
#include <android/log.h>
#include <jni.h>
#include <unistd.h>
#include <atomic>
#include <chrono>
#include <mutex>
#include <thread>
#include <algorithm>
#include <cstring>
#include "touch.c"
#include "pilot_profile.hpp"
#include <vector>
#include <cstdio>
static JNIEnv *probeEnv=nullptr;
static jobject probeObj=nullptr;
static jmethodID sendFrame;
static std::vector<jint> sequence;
static bool demoMode=false;
static unsigned fastUntil=0;
static bool fastProbe() { return (probeEnv || demoMode) && ps2::frames_run() < fastUntil; }
static unsigned scripted(unsigned field){
    unsigned result=0;
    for(size_t i=0;i+2<sequence.size();i+=3)
        if(field-unsigned(sequence[i])<unsigned(sequence[i+1])) result|=sequence[i+2];
    return result;
}
#ifdef PS2_GPU
#include "gs/gpu/gpu.hpp"
#include "gs/gs.hpp"
#endif

void register_generated_code();
void register_generated_vu();
void register_mobile_vu();
#ifdef MOBILE_OVERLAY
void register_mobile_overlay();
#endif

namespace {
using Clock = std::chrono::steady_clock;
std::mutex guard;
Pad pad{};
ANativeWindow* surface = nullptr;
#ifdef PS2_GPU
static bool changed=true, direct=false;
static void releaseSwap() {
    ps2::gs::gpu::drop_android_surface();
    direct=false;
}
static bool drawSurface(bool attachOnly=false) {
    namespace gpu = ps2::gs::gpu;
    if(gpu::mode()!=gpu::Mode::primary || !surface) return false;
    auto w=ANativeWindow_getWidth(surface), h=ANativeWindow_getHeight(surface);
    if(w<1 || h<1) return false;
    if(changed){
        releaseSwap();
        changed=false;
        direct=gpu::attach_surface({gpu::SurfaceTarget::Android,nullptr,0,surface,nullptr,unsigned(w),unsigned(h)});
        __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","Android surface %dx%d direct=%d",w,h,direct);
        if(!direct) releaseSwap();
    }
    if(!direct) return false;
    gpu::resize_surface(w,h);
    if(!attachOnly) ps2::gs::present();
    return true;
}
#endif
std::atomic<bool> active{false};
std::atomic<bool> stop{false};
unsigned keys=0, pending=0;
u8 axes[]={128,0,0};
void neutral() {
    pad_cancel(&pad);
    keys=pending=0; axes[0]=128; axes[1]=axes[2]=0;
}
#ifdef PS2_GPU
// Only the render thread uses the swap chain after boot. Serialize the
// Surface lifetime with presentation, never with a guest queue wait.
extern "C" void pilot_end_geometry();
static bool geometryRequested=false;
static bool splitRequested=false;
static bool split=false;
static std::atomic<bool> drain=false;
static std::atomic<unsigned long long> shapes{0};
static void renderLoop(JavaVM *vm) {
    JNIEnv *env=nullptr;
    if(vm && vm->AttachCurrentThread(&env,nullptr)!=JNI_OK) env=nullptr;
    std::uint64_t prevNs=0,prevN=0,prevK=0;
    auto renderStart=PilotProfile::cpu(CLOCK_THREAD_CPUTIME_ID);
    auto display=[&](const ps2::gs::DisplayRegs& regs) {
        const unsigned f=ps2::gs::present_frame();
        if (probeEnv) {
            ps2::gs::present(regs);
        } else {
            std::lock_guard lock(guard);
            if (surface && active && !stop && drawSurface(true)) ps2::gs::present(regs);
            if (!surface && direct) releaseSwap();
        }
        if(env && (f%500==0 || f+1==ps2::g_options.max_frames)) {
            std::vector<uint32_t> rgba;
            uint32_t w=0,h=0;
            if(ps2::gs::display(regs,rgba,w,h) && w && h && rgba.size()>=size_t(w)*h) {
                auto pixels=env->NewDirectByteBuffer(rgba.data(),size_t(w)*h*4);
                env->CallVoidMethod(probeObj,sendFrame,jint(f),jint(w),jint(h),pixels);
                env->DeleteLocalRef(pixels);
            }
        }
        shapes=ps2::primitives_drawn();
        if(f%100==0) {
            double now=PilotProfile::cpu(CLOCK_THREAD_CPUTIME_ID);
            std::uint64_t ns=0, count=0, passes=0;
            bool available=pilot_gpu_counters(&ns,&count,&passes);
            double sample=count>prevN?(ns-prevNs)/1e6/(count-prevN):-1;
            __android_log_print(ANDROID_LOG_INFO,"PS2Pilot",
                "render field=%u render_cpu_ms=%.3f timestamps=%d gpu_sample_ms=%.4f samples=%llu passes=%llu",
                f,(now-renderStart)/100,int(available),sample,
                (unsigned long long)(count-prevN),(unsigned long long)(passes-prevK));
            prevNs=ns;prevN=count;prevK=passes;
            renderStart=now;
        }
    };
    for(;;) {
        const bool finishing=drain.load();
        if(ps2::gs::render_pending(display,8.0)==ps2::Rendered::idle) {
            if(finishing) break;
            ps2::wait_render_work(2);
        }
    }
    if(vm && env) vm->DetachCurrentThread();
}
#else
static constexpr bool split=false;
static constexpr unsigned long long shapes=0;
#endif
void present() {
    std::unique_lock lock(guard);
    u8 p[]={axes[0],axes[1],axes[2]};
    pad_merge(&pad,p);
    const unsigned held=keys | pending | scripted(ps2::frames_run()); pending=0;
    ps2::set_pad_buttons(held | (p[1]?0x4000:0) | (p[2]?0x8000:0));
    ps2::set_pad_pressure(14,(held&0x4000)?255:p[1]);
    ps2::set_pad_pressure(15,(held&0x8000)?255:p[2]);
    ps2::set_pad_axis(2,p[0]);
    if(!surface && !probeEnv) return;
    // Keep guest vblanks and pad timing intact during optional QA fast forward.
    if(fastProbe() && ps2::frames_run()%(demoMode && !ps2::g_options.max_frames?5:100)) return;
#ifdef PS2_GPU
    if(split) {
        lock.unlock();
        ps2::post_present();
        return;
    }
    if(drawSurface() && (!probeEnv || (ps2::frames_run()%500 && ps2::frames_run()+1!=ps2::g_options.max_frames))) return;
#endif
    static std::vector<uint32_t> rgba;
    uint32_t w=0,h=0;
    if(!ps2::display_frame(rgba,w,h)|| !w || !h || w>4096 || h>4096 || rgba.size()<size_t(w)*h) return;
    if(probeEnv){
        auto f=ps2::frames_run();
        if(f%500==0 || f+1==ps2::g_options.max_frames) {
            auto pixels=probeEnv->NewDirectByteBuffer(rgba.data(),size_t(w)*h*4);
            probeEnv->CallVoidMethod(probeObj,sendFrame,jint(f),jint(w),jint(h),pixels);
            probeEnv->DeleteLocalRef(pixels);
        }
        return;
    }
    if(ANativeWindow_getWidth(surface)!=int(w) || ANativeWindow_getHeight(surface)!=int(h)
        || ANativeWindow_getFormat(surface)!=WINDOW_FORMAT_RGBX_8888)
        if(ANativeWindow_setBuffersGeometry(surface,w,h,WINDOW_FORMAT_RGBX_8888)) return;
    ANativeWindow_Buffer dst{};
    if(ANativeWindow_lock(surface,&dst,nullptr)) return;
    if(dst.format==WINDOW_FORMAT_RGBX_8888 && dst.width>=int(w)&&dst.height>=int(h))
        for(unsigned y=0;y<h;y++)
            memcpy((uint32_t*)dst.bits+y*dst.stride,rgba.data()+y*w,w*4);
    ANativeWindow_unlockAndPost(surface);
}
std::string play(int fd,const char* card,int limit,bool vulkan) {
    auto size=lseek(fd,0,SEEK_END);
    if(size<=0) return "Choose a seekable ISO in local storage.";
    std::string name,why;
    std::vector<uint8_t> elf;
    if(!ps2::disc::open("local.iso",size,[fd](uint64_t off,void* out,size_t len){
        size_t done=0;
        while(done<len){
            auto n=pread(fd,(char*)out+done,len-done,off+done);
            if(n<0 && errno==EINTR) continue;
            if(n<=0) break;
            done+=n;
        }
        return done;
    }) || !ps2::disc::read_boot_elf(name,elf,why)) return "Cannot read the PS2 boot program.";
    auto file=name.substr(name.find_last_of("/\\:")+1);
    file=file.substr(0,file.find(';'));
    if(file!=DISC_ID) return "This build needs " DISC_ID ". Choose the matching disc.";
    setenv("PS2_CARD_TIMING","1",1);
    setenv("PS2_EE_LIVE","0",1);
    setenv("PS2_VU_LIVE","0",1);
    setenv("PS2_LANGUAGE","1",1);
#ifdef WRC
    setenv("PS2_VU_DEFER_XGKICK","1",1);
    setenv("PS2_EE_LIVE_REPEATED_INTERPRET","1",1);
    setenv("PS2_INTERP_RANGE","00257220,00257600",1);
#endif

#ifdef TOCA3
    setenv("PS2_TOCA_EFU_TIMING","1",1);
#endif
    setenv("PS2_SCALE","1",1);
    setenv("PS2_GS",vulkan?"gpu":"software",1);
    setenv("PS2_GPU_BACKEND","vulkan",1);
    // Both Android runtimes already know how to replay validated hardware
    // pipeline keys before the first draw. Store recipes only, never Vulkan
    // binaries from another device. The package owns this private directory.
    // Keep probes in the QA cache, separate from the user's normal session.
    if (vulkan && card && *card && std::getenv("PS2_GPU_HW")) {
        std::string path(card);
        const auto sep=path.find_last_of('/');
        if (sep!=std::string::npos && sep>0) {
            path.resize(sep+1);
            path+="pilot-hw-v1-" DISC_ID ".keys";
            setenv("PS2_HW_PIPELINES",path.c_str(),1);
        }
    }
    const bool submit=probeEnv && std::getenv("PS2_PILOT_SUBMIT");
    setenv("PS2_GPU_SUBMIT_THREAD",submit?"1":"0",1);
    setenv("PS2_EARLY_FIFO","1",1);
    ps2::read_switches();
    auto& o=ps2::g_options;
    o.disc_path="local.iso"; o.disc_program=true; o.program_path=file;
    o.pal=PAL_DISC; o.rate_forced=true; o.memcard_path=card; o.max_frames=limit;
#ifdef WRC
    if(probeEnv || demoMode) o.memcard_path.clear();
#endif
    register_generated_code();
#ifdef MOBILE_OVERLAY
    register_mobile_overlay();
#endif
    register_generated_vu();
#ifdef PILOT_EXTRA_VU
    register_mobile_vu();
#endif
    uint32_t entry;
    if(!ps2::load_elf(elf,entry)) return "Unable to load program.";
    __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","%s boot %08x",DISC_ID,entry);
    ps2::boot(entry,{name});
    ps2::set_pad_connected(0,true);
#ifdef PS2_GPU
    const bool gpu=ps2::gs::gpu::mode()==ps2::gs::gpu::Mode::primary;
#else
    const bool gpu=false;
#endif
    __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","renderer %s requested %s",gpu?"Vulkan":"CPU",vulkan?"Vulkan":"CPU");
    AAudioStreamBuilder* builder=nullptr;
    AAudioStream* audio=nullptr;
    if(!probeEnv && AAudio_createStreamBuilder(&builder)==AAUDIO_OK) {
        AAudioStreamBuilder_setFormat(builder,AAUDIO_FORMAT_PCM_I16);
        AAudioStreamBuilder_setChannelCount(builder,2);
        AAudioStreamBuilder_setSampleRate(builder,48000);
        if(AAudioStreamBuilder_openStream(builder,&audio)==AAUDIO_OK){
            if(AAudioStream_requestStart(audio)==AAUDIO_OK)
                ps2::set_audio_sink([audio](const int16_t *samples,size_t frames){
                    if(active && !stop && !fastProbe()) AAudioStream_write(audio,samples,frames,5000000);
                });
        }
        AAudioStreamBuilder_delete(builder);
    }
#ifdef PS2_GPU
    std::thread consumer,geometry;
    if(gpu && splitRequested) {
        // QA intents can launch before the first Surface callback.
        for(int i=0;!probeEnv && !active && !stop && i<300;i++)
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        JavaVM *vm=nullptr;
        std::lock_guard lock(guard);
        if((!probeEnv || probeEnv->GetJavaVM(&vm)==JNI_OK) && drawSurface(true)){
            ps2::start_render_thread();
            split=true;
            consumer=std::thread(renderLoop,vm);
            if(geometryRequested) {
                try {
                    // Start before any guest work is posted.
                    ps2::start_vu_thread();
                    geometry=std::thread(ps2::run_vu_thread);
                    __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","Geometry worker online");
                } catch (...) {
                    drain=true;
                    ps2::wake_render_thread();
                    consumer.join();
                    throw;
                }
            }
            __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","Vulkan render worker online");
        }
    }
#endif
    PilotProfile metrics;
    auto next=Clock::now();
    int previousUnderruns=-1;
    o.on_vblank=[&]{
        while(!active && !stop) {
            std::this_thread::sleep_for(std::chrono::milliseconds(25));
            next=Clock::now();
        }
        if(stop){ps2::halt("Stopped");return;}
        static double overhead=0;
        auto mark=Clock::now();
        present();
        overhead+=std::chrono::duration<double,std::milli>(Clock::now()-mark).count();
        metrics.sample(ps2::frames_run(),gpu && !split,fastProbe(),ps2::vu1_interpreted_calls());
        if(ps2::frames_run()%100==0) {
            __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","profile f%llu vu1i %llu display_ms %.2f",
                (unsigned long long)ps2::frames_run(),(unsigned long long)ps2::vu1_interpreted_calls(),overhead/100);
            overhead=0;
        }
        if(ps2::frames_run()%100==0) __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","frame %llu shapes %llu",
            (unsigned long long)ps2::frames_run(),(unsigned long long)(split?shapes+0:ps2::primitives_drawn()));
        if(fastProbe()) { next=Clock::now(); return; }
        if(audio && (previousUnderruns<0 || ps2::frames_run()%100==0)){
            int current=AAudioStream_getXRunCount(audio);
            __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","sound field=%llu xruns=%d delta=%d",
                (unsigned long long)ps2::frames_run(),current,
                previousUnderruns<0 || current<previousUnderruns ? -1 : current-previousUnderruns);
            previousUnderruns=current;
        }
        next+=std::chrono::nanoseconds(1000000000/(PAL_DISC?50:60));
        if(next<Clock::now()-std::chrono::milliseconds(100)) next=Clock::now();
        std::this_thread::sleep_until(next);
    };
#ifdef PS2_GPU
    auto finishRender=[&]{
        if(geometry.joinable()){
            ps2::drain_vu_thread();
            pilot_end_geometry();
            geometry.join();
            __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","Geometry worker joined");
        }
        if(consumer.joinable()) {drain=true;ps2::wake_render_thread();consumer.join();}
        releaseSwap();
    };
    try {ps2::run();} catch(...) {finishRender();throw;}
    finishRender();
#else
    ps2::run();
#endif
    if(probeEnv) std::fflush(nullptr);
    ps2::flush_memory_card();
    o.on_vblank={};
    ps2::set_audio_sink({});
    if(audio) {
        __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","AAudio underruns=%d frames_written=%lld",
            AAudioStream_getXRunCount(audio),(long long)AAudioStream_getFramesWritten(audio));
        AAudioStream_close(audio);
    }
    return ps2::halt_reason();
}
}
// Same guest and readback as the activity. Instrumentation has no UI or audio output.
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_textureControl(JNIEnv*,jobject,jboolean disable,jint budget) {
    if(!probeEnv) return;
    setenv("PS2_DECODE_CACHE_STAT","1",1);
    if (budget==16 || budget==64) setenv("PS2_PILOT_TEXTURE_MIB",std::to_string(budget).c_str(),1);
    if(disable) setenv("PS2_DECODE_CACHE","0",1);
    std::fprintf(stderr,"[texture-trial] cache=%s\n",disable?"off":"default");
}
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_setup(JNIEnv* e,jobject obj,jintArray steps,jstring dir,jint fast,jboolean record,jboolean raster,jboolean worker,jint trace,jboolean waits,jint tile,jint strips,jboolean point,jboolean quad,jboolean native32,jboolean geometry,jboolean submit) {
    if(submit && worker) setenv("PS2_PILOT_SUBMIT","1",1);
#ifdef PS2_GPU
    geometryRequested=geometry && worker;
#endif
    if(native32) setenv("PS2_PILOT_NATIVE32","1",1);
    if(quad) setenv("PS2_ANDROID_QUAD","1",1);
    if(point) setenv("PS2_MOBILE_POINT","1",1);
    if(tile==4 || tile==8 || tile==16) setenv("PS2_TILE",std::to_string(tile).c_str(),1);
    if(strips>=0 && strips<=2) setenv("PS2_GPU_STRIPS",std::to_string(strips).c_str(),1);
#ifdef PS2_GPU
    splitRequested=worker;
#endif
    if(raster) {
        setenv("PS2_GPU_HW","1",1);
        setenv("PS2_GPU_HW_INDEP_MAX","all",1);
        setenv("PS2_GPU_HW_SWITCH_MIN","0",1);
        __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","Request hardware raster path");
    }
    fastUntil=unsigned(fast);
    if(waits) {
        setenv("PS2_TRACE_DOWNLOADS","1",1);
        auto folder=e->GetStringUTFChars(dir,nullptr);
        std::string log=std::string(folder)+"/runtime-waits.txt";
        e->ReleaseStringUTFChars(dir,folder);
        // Only the disposable instrumentation process uses this diagnostic sink.
        if(auto stream=std::fopen(log.c_str(),"w")) {
            if(dup2(fileno(stream),STDERR_FILENO)>=0) {
                setenv("PS2_WAIT_STATS","1",1);
                setenv("PS2_GPU_WGPU_TIME","100",1);
            }
            std::fclose(stream);
        }
    }
    if(trace>0) {
        auto folder=e->GetStringUTFChars(dir,nullptr);
        auto spec=std::to_string(trace)+","+std::to_string(trace+8)+","+folder+"/passes.txt";
        e->ReleaseStringUTFChars(dir,folder);
        setenv("PS2_GPU_PROFILE",spec.c_str(),1);
    }
    if(record){
        auto chars=e->GetStringUTFChars(dir,nullptr);
        setenv("PS2_VU_RECORD",(std::string(chars)+"/recorded-vu1").c_str(),1);
        setenv("PS2_VU0_RECORD",(std::string(chars)+"/recorded-vu0").c_str(),1);
        e->ReleaseStringUTFChars(dir,chars);
    }
    probeObj=e->NewGlobalRef(obj);
    sendFrame=e->GetMethodID(e->GetObjectClass(obj),"frame","(IIILjava/nio/ByteBuffer;)V");
    sequence.resize(e->GetArrayLength(steps));
    e->GetIntArrayRegion(steps,0,sequence.size(),sequence.data());
    probeEnv=e;
    active=true;
}
#define JNI(name) extern "C" JNIEXPORT name JNICALL
JNI(void) Java_org_pipeknight_mobile_Pilot_workers(JNIEnv*,jclass,jboolean enabled,jboolean geometry,jboolean native32){
#ifdef PS2_GPU
    if(native32) setenv("PS2_PILOT_NATIVE32","1",1);
    splitRequested=enabled;
    geometryRequested=enabled && geometry;
#endif
}
JNI(void) Java_org_pipeknight_mobile_Pilot_demo(JNIEnv* e,jclass,jintArray steps,jint until) {
    sequence.resize(e->GetArrayLength(steps));
    e->GetIntArrayRegion(steps,0,sequence.size(),sequence.data());
    fastUntil=unsigned(until);
    demoMode=true;
}
JNI(jstring) Java_org_pipeknight_mobile_Pilot_boot(JNIEnv* e,jclass,jint fd,jstring path,jint limit,jboolean vulkan) {
    const char* card=e->GetStringUTFChars(path,nullptr);
    std::string reason;
    try{reason=play(fd,card,limit,vulkan);}catch(...){reason="Runtime exception";}
    e->ReleaseStringUTFChars(path,card);
    __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","halt %.160s",reason.c_str());
    return e->NewStringUTF(reason.c_str());
}
JNI(void) Java_org_pipeknight_mobile_Pilot_screen(JNIEnv* e,jclass,jobject target){
    std::lock_guard lock(guard);
#ifdef PS2_GPU
    changed=true;
#endif
    if(surface) ANativeWindow_release(surface);
    surface=target?ANativeWindow_fromSurface(e,target):nullptr;
    neutral();
}
JNI(void) Java_org_pipeknight_mobile_Pilot_state(JNIEnv*,jclass,jint status){
    active=status==1;
    if(status==2) stop=true;
    std::lock_guard lock(guard);
    neutral();
}
JNI(void) Java_org_pipeknight_mobile_Pilot_event(JNIEnv*,jclass,jint id,jint op,jint x,jint y){
    std::lock_guard lock(guard);
    if(op<0) pad_cancel(&pad);
    else pad_touch(&pad,id,op,x,y);
}
JNI(void) Java_org_pipeknight_mobile_Pilot_buttons(JNIEnv*,jclass,jint bits,jint x,jint rt,jint lt){
    std::lock_guard lock(guard);
    pending |= unsigned(bits) & ~keys; keys=bits;axes[0]=x;axes[1]=rt;axes[2]=lt;
}
