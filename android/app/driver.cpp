#include "pad.hpp"
#include "save_first.hpp"
#include "edition.hpp"
#include "disc/open.hpp"
#include "ps2/disc.hpp"
#include "gs/gpu/gpu.hpp"
#include <vector>
#include <aaudio/AAudio.h>
#include <android/log.h>
#include <android/native_window_jni.h>
#include <jni.h>
#include <unistd.h>
#include <atomic>
#include <chrono>
#include <cstring>
#include <string_view>
#include <mutex>
#include <thread>
#include <utility>

#ifdef ORDERED_RENDERER
#include "frame_drop.hpp"     // here, not first inside the namespace below: the renderer reads the same variables
#include "ordered_strip.hpp"
#endif
#include "game.hpp"          // ../games/NAME
#define TOUCH_BUTTONS mobile::buttons()
#include "touch/android.hpp"

#ifdef BENCH
#include "bench/bench.hpp"
#define TUNE(thread) bench::tune(thread)
#else
#include "report.hpp"
#define TUNE(name) report::thread(name)
namespace ps2::vu { extern std::uint64_t g_vu0_interpreted; }
extern "C" std::uint64_t ps2_ee_interpreted;       // prepare.py
#endif

namespace {
namespace gpu = ps2::gs::gpu;
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
std::mutex guard, inputGuard;
ANativeWindow *window = nullptr;
bool changed = true;
std::atomic<bool> active{false}, stopping{false};
mobile::Pad pad;
uint16_t pending = 0;

void readPad(bool racing, bool unseen) {
#ifdef BENCH
    if (bench::pad()) return;
#endif
    std::lock_guard lock(inputGuard);
    if (unseen) {       // nobody holds the controller while the game only finishes a save
        pending = 0;
        mobile::Pad{}.publish(racing);
        ps2::latch_pads_now();
        return;
    }
    auto sample = pad;
    sample.buttons |= pending;
    pending = 0;
    const auto touch = mobile::touch.poll();
    if (mobile::touch.steering()) sample.steering = touch.axis(gt3r::PadAxis::LX);
    sample.publish(racing, touch.pressure.data());
    // The backend's regular latch already ran before this vblank callback.
    ps2::latch_pads_now();
}

// A single presenter owns the swap chain. Hold the window until posting finishes.
void present(const ps2::gs::DisplayRegs *regs = nullptr) {
#ifdef BENCH_HOST
    if (regs) gpu::flush(), bench::shot(*regs);
    return;
#endif
    std::lock_guard lock(guard);
    if (!active || !window) return;
    if (gpu::mode() == gpu::Mode::primary) {
        if (changed) {
            gpu::drop_android_surface();
            changed = false;
            if (!gpu::attach_surface({gpu::SurfaceTarget::Android, nullptr, 0, window, nullptr, 640, 480})) {
                ps2::halt("Cannot attach Vulkan. Reopen with software graphics.");
                return;
            }
            __android_log_print(ANDROID_LOG_INFO, "Driver", "Attached Vulkan surface");
        }
#ifdef BENCH
        if (regs && bench::hidden()) return;
#endif
        if (regs) ps2::gs::present(*regs);
        else ps2::present_frame();
#ifdef BENCH
        if (regs) bench::shot(*regs);
#endif
        return;
    }
    static std::vector<uint32_t> rgba;
    uint32_t w = 0, h = 0;
    if (!ps2::display_frame(rgba, w, h) || !w || !h || w > 4096 || h > 4096 || rgba.size() < w * h) return;
    if (ANativeWindow_getWidth(window) != int(w) || ANativeWindow_getHeight(window) != int(h) ||
        ANativeWindow_getFormat(window) != WINDOW_FORMAT_RGBX_8888)
        if (ANativeWindow_setBuffersGeometry(window, w, h, WINDOW_FORMAT_RGBX_8888)) return;
    ANativeWindow_Buffer dst{};
    if (ANativeWindow_lock(window, &dst, nullptr)) return;
    if (dst.format == WINDOW_FORMAT_RGBX_8888 && dst.width >= int(w) && dst.height >= int(h))
        for (unsigned y = 0; y < h; ++y)
            std::memcpy(static_cast<uint32_t *>(dst.bits) + y * dst.stride, rgba.data() + y * w, w * 4);
    ANativeWindow_unlockAndPost(window);
}

#ifdef ORDERED_RENDERER
#include "mobile-fast.hpp"
#else
struct Render {
    explicit Render(bool = false) {}
    void post() { present(); }
    void finish() {}
};
#endif

struct Audio {
    AAudioStream *stream = nullptr;
    uint64_t frames = 0, missed = 0;
    Clock::duration waited{};     // since the last field, for room in the device's buffer
    int prime = 0;
    bool started = false;
    std::atomic<bool> muted{false};
    std::atomic<const char *> lost{nullptr};      // why the session has to end; a save under way is finished first
    std::vector<int16_t> silence;
    bool start() {
        if (AAudioStream_requestStart(stream) != AAUDIO_OK) {
            lost = "Cannot start audio. Check the output device and reopen.";
            return false;
        }
        started = true;
        __android_log_print(ANDROID_LOG_INFO, "Driver", "Audio started at %llu frames; xruns=%d",
                            (unsigned long long)frames, AAudioStream_getXRunCount(stream));
        return true;
    }
    bool pause() {
        if (!started) return true;
        if (AAudioStream_requestPause(stream) != AAUDIO_OK) return false;
        auto state = AAudioStream_getState(stream);
        if (state == AAUDIO_STREAM_STATE_PAUSING)
            AAudioStream_waitForStateChange(stream, state, &state, 250000000);
        if (state != AAUDIO_STREAM_STATE_PAUSED) return false;
        started = false;
        __android_log_print(ANDROID_LOG_INFO, "Driver", "Audio paused at %llu frames; xruns=%d",
                            (unsigned long long)frames, AAudioStream_getXRunCount(stream));
        return true;
    }
    Audio() {
        AAudioStreamBuilder *builder = nullptr;
        if (AAudio_createStreamBuilder(&builder) != AAUDIO_OK) return;
        AAudioStreamBuilder_setFormat(builder, AAUDIO_FORMAT_PCM_I16);
        AAudioStreamBuilder_setChannelCount(builder, 2);
        AAudioStreamBuilder_setSampleRate(builder, 48000);
        auto result = AAudioStreamBuilder_openStream(builder, &stream);
        AAudioStreamBuilder_delete(builder);
        if (result != AAUDIO_OK) return;
        // Prime with actual SPU2 batches only. Pause retains any queued frames.
        // 80 ms outlast the stalls of a race on the phone; 40 did not.
        int most = 3840;
#ifdef BENCH
        most = int(bench::value("prime", most));
#endif
        const int room = most + 2 * AAudioStream_getFramesPerBurst(stream);
        if (AAudioStream_getBufferSizeInFrames(stream) < room) AAudioStream_setBufferSizeInFrames(stream, room);
        prime = std::min(most, AAudioStream_getBufferSizeInFrames(stream));
        if (prime <= 0) return;
        ps2::set_audio_sink([this](const int16_t *pcm, size_t count) {
#ifdef BENCH
            if (bench::silent()) return;
#endif
            if (muted) {
                silence.assign(2 * count, 0);
                pcm = silence.data();
            }
            while (count && !stopping && !lost) {
                const auto from = Clock::now();
                auto n = AAudioStream_write(stream, pcm, count, started ? 20000000 : 0);
                waited += Clock::now() - from;
                if (n < 0 && n != AAUDIO_ERROR_TIMEOUT) {
                    lost = "Audio device disconnected. Reopen to reconnect.";
                    return;
                }
                if (n <= 0) {
                    if (!started) {
                        if (!start()) return;
                        continue;
                    }
                    missed += count;
                    break;
                }
                frames += n;
                count -= n;
                pcm += 2 * n;
                if (!started && int64_t(frames) - AAudioStream_getFramesRead(stream) >= prime && !start()) return;
            }
        });
    }
    ~Audio() {
        ps2::set_audio_sink({});
        if (stream) AAudioStream_close(stream);
    }
};

#ifndef BENCH
report::Counts counts(const Audio &audio) {
    report::Counts now;
    now.frames = audio.frames;
    now.missed = audio.missed;
    now.xruns = uint64_t(std::max(0, AAudioStream_getXRunCount(audio.stream)));
#ifdef ORDERED_RENDERER
    now.left = frame_drop::dropped;
    now.pictures = frame_drop::pictures;
#endif
    now.vu1 = ps2::vu1_interpreted_calls();
    now.vu0 = ps2::vu::g_vu0_interpreted;
    now.ee = ps2_ee_interpreted;
    return now;
}
#endif

#ifdef BENCH_HOST
// No Java here to ask (interactive/bench/host.sh): the program of Linux does it, so a test picks the translation as the phone does.
static std::string host_digest(const std::string &card, const std::vector<uint8_t> &elf) {
    const auto name = card + ".program";
    char text[65]{};
    if (auto *f = std::fopen(name.c_str(), "wb")) std::fwrite(elf.data(), 1, elf.size(), f), std::fclose(f);
    if (auto *p = popen(("sha256sum '" + name + "'").c_str(), "r")) { if (!std::fgets(text, sizeof text, p)) text[0] = 0; pclose(p); }
    std::remove(name.c_str());
    return text;
}
#else
// SHA-256 of a program, by Java. Empty after a Java exception.
std::string digest(JNIEnv *env, jclass activity, std::vector<uint8_t> &program) {
    auto method = env->GetStaticMethodID(activity, "digest", "(Ljava/nio/ByteBuffer;)Ljava/lang/String;");
    auto bytes = env->NewDirectByteBuffer(program.data(), jlong(program.size()));
    if (!method || !bytes) return {};
    auto sum = static_cast<jstring>(env->CallStaticObjectMethod(activity, method, bytes));
    if (env->ExceptionCheck() || !sum) return {};
    auto chars = env->GetStringUTFChars(sum, nullptr);
    std::string text = chars ? chars : "";
    if (chars) env->ReleaseStringUTFChars(sum, chars);
    env->DeleteLocalRef(sum);
    env->DeleteLocalRef(bytes);
    return text;
}
#endif

std::string play(JNIEnv *env, jclass activity, int fd, const std::string &card, bool vulkan, bool racing,
                 bool skip, bool half, int language = 1) {
    const bool russian = language == 8;             // Discs.java
    if (russian) language = 1;
#ifdef BENCH
    fd = bench::read(card, fd);
#else
    report::open(card.substr(0, card.rfind('/')) + "/report.txt");
    report::header();
#endif
    if (auto wrong = disc::open(fd); !wrong.empty()) return wrong;
    std::string path, why;
    std::vector<uint8_t> elf;
    if (!ps2::disc::read_boot_elf(path, elf, why)) return "Cannot read the PS2 boot program.";
    auto file = path.substr(path.find_last_of("\\/:") + 1);
    file.resize(file.find(';') == std::string::npos ? file.size() : file.find(';'));
    const auto config = mobile::contents("SYSTEM.CNF", 65536);
    auto edition = mobile::edition(std::string(config.begin(), config.end()), file);
    const bool complete = mobile::complete(mobile::files);
    // The boot program alone decides: discs of several countries hold the same one under different names.
    const mobile::Program *program = nullptr;
    for (int selectors = 0;; ++selectors) {
#ifdef BENCH_HOST
        const auto sha256 = host_digest(card, elf);
#else
        const auto sha256 = digest(env, activity, elf);
        if (sha256.empty()) return env->ExceptionCheck() ? "" : "Cannot check the disc.";
#endif
        program = mobile::find(mobile::programs, sha256);
        if (!program) return mobile::refusal(edition, sha256, mobile::tried, complete);
        if (!program->starts) break;
        if (program->serial) edition = mobile::behind(edition, program->serial);
        if (selectors == 2) return "Cannot find the game behind the disc's selector.";
        file = russian && program->russian && mobile::present(program->russian) ? program->russian : program->starts;
        elf = mobile::contents(file.c_str(), 32u << 20);
        if (elf.empty()) return "The image is incomplete: it has no " + file + ". Copy the disc again.";
        path = "cdrom0:\\" + file + ";1";
    }
    if (!complete)
        return "The image of " + edition.serial + " is incomplete: files of the game are missing. Copy the disc again.";
    const int fields = edition.pal ? 50 : 60;
#ifndef BENCH
    report::say("Disc: %s, version %s, %d Hz, console language %d", edition.serial.c_str(), edition.version.c_str(), fields, language);
#endif
    setenv("PS2_CARD_TIMING", "1", 1);
    setenv("PS2_EE_LIVE", "0", 1);
    setenv("PS2_VU_LIVE", "0", 1);
    for (const auto &s : mobile::switches) setenv(s.name, s.value, 1);
    setenv("PS2_GS", vulkan ? "gpu" : "software", 1);
    setenv("PS2_GPU_BACKEND", "vulkan", 1);
    setenv("PS2_GPU_SUBMIT_THREAD", "0", 1);
    setenv("PS2_PRESENT_MODE", "fifo", 1);
#ifdef ORDERED_RENDERER
    setenv("PS2_SCALE", "1", 1);
    setenv("PS2_EARLY_FIFO", "1", 1);
    setenv("PS2_PILOT_NATIVE32", "1", 1);
    ordered_strip::mode = vulkan ? mobile::drawing : ordered_strip::Control;
#endif
    mobile::vectors();
#ifdef PERSONAL
    program->translation();
#else
    setenv("PS2_INTERP_RANGE", "all", 1);
#endif
#ifdef BENCH
    bench::load(fields);
    language = int(bench::value("language", language));
#endif
    ps2::read_switches();
    auto &options = ps2::g_options;
    options.disc_path = "local.iso";
    options.disc_program = true;
    options.program_path = file;
    options.language = unsigned(language);
    options.pal = edition.pal;
    options.rate_forced = true;
    options.memcard_path = card;
#ifdef BENCH
    if (auto own = bench::path("card"); !own.empty()) options.memcard_path = own;
#endif
    uint32_t entry;
    if (!ps2::load_elf(elf, entry)) return "Cannot load the boot program.";
    ps2::boot(entry, {path});
    // The runtime would go on with its software renderer: a few pictures a second, and nothing tells the player why.
    if (vulkan && gpu::mode() != gpu::Mode::primary)
        return "This phone's graphics driver did not start the Vulkan renderer. Please send the test report. "
               "Without Vulkan the game is far too slow to play.";
    ps2::set_pad_connected(0, true);
    Audio audio;
    if (audio.prime <= 0) return "Cannot open 48 kHz stereo audio. Check the output device and reopen.";
    __android_log_print(ANDROID_LOG_INFO, "Driver", "Boot %s Vulkan=%d audio=%d, %d Hz", file.c_str(),
                        gpu::mode() == gpu::Mode::primary, audio.prime > 0, fields);
#ifdef BENCH
    if (auto why = bench::begin(); !why.empty()) return why;
    Render render(bench::value("split", 0));
#else
#ifdef ORDERED_RENDERER
    frame_drop::half = half;
    if (vulkan && (skip || half)) frame_drop::configure(skip ? 2 : 1);
#endif
    Render render(true);
#endif
#ifndef BENCH
    report::say("Sound: %d frames ready before the start, buffer %d of %d, burst %d", audio.prime,
                AAudioStream_getBufferSizeInFrames(audio.stream), AAudioStream_getBufferCapacityInFrames(audio.stream),
                AAudioStream_getFramesPerBurst(audio.stream));
    report::Session session(fields);
#ifdef ORDERED_RENDERER
    if (render.worker.joinable() && render.vectors.joinable()) {
        session.vectors = render.vectors.native_handle();
        session.drawing = render.worker.native_handle();
        session.threads = true;
    }
#endif
#endif
    auto next = Clock::now();
    mobile::SaveFirst saveFirst;
    options.on_vblank = [&] {
        const char *why = stopping ? "Stopped" : audio.lost.load();
        const bool away = !why && !active;                              // once a field: the app may change these at any moment
        const bool saving = saveFirst(why || away), held = away && !saving;
        audio.muted = saving;
#ifndef BENCH
        if (saveFirst.gave_up) report::say("Card: the save was not finished %d fields after the app was left. The card file keeps the last whole save.", saveFirst.most);
#endif
        while (held && !active && !stopping) {
            if (!audio.pause()) { ps2::halt("Cannot pause the audio device. Reopen to reconnect."); return; }
            std::this_thread::sleep_for(20ms);
            next = Clock::now();
        }
        if (why && !saving) { ps2::halt(why); return; }
        readPad(racing, saving);
        render.post();
        if (ps2::frames_run() % 250 == 0)
            __android_log_print(ANDROID_LOG_INFO, "Driver", "Field %llu audio=%llu missed=%llu xruns=%d",
                                (unsigned long long)ps2::frames_run(), (unsigned long long)audio.frames,
                                (unsigned long long)audio.missed, AAudioStream_getXRunCount(audio.stream));
#ifdef BENCH
        if (!bench::field(render, audio)) { next = Clock::now(); return; }
#endif
        next += std::chrono::nanoseconds(1000000000 / fields);
        const auto now = Clock::now();
        const auto waited = std::exchange(audio.waited, {});
#ifdef ORDERED_RENDERER
        frame_drop::margin = int(std::chrono::duration_cast<std::chrono::microseconds>(next - now + waited).count());
#endif
        // A full audio buffer paced this field, so the guest is not late: its clock and the device's drifted apart.
        if (next < now - 100ms || (next < now && waited > 2ms)) next = now;
        std::this_thread::sleep_until(next);
#ifdef BENCH
        bench::slept();
#else
        if (held) session.reset(counts(audio));
        else session.field(counts(audio), std::chrono::duration<double, std::milli>(std::max(next - now, Clock::duration{}) + waited).count());
#endif
    };
    ps2::run();
    render.finish();
    options.on_vblank = {};
    gpu::drop_android_surface();
    const char *unfinished = mobile::card_at_end();
#ifndef BENCH
    if (unfinished) report::say("%s", unfinished);
    session.end(counts(audio), ps2::halt_reason());
#endif
    __android_log_print(ANDROID_LOG_INFO, "Driver", "Session ended after %llu fields; card flush returned: %s",
                        (unsigned long long)ps2::frames_run(), ps2::halt_reason().c_str());
    if (unfinished) __android_log_print(ANDROID_LOG_WARN, "Driver", "%s", unfinished);
    return ps2::halt_reason();
}
}

#define JNI(type) extern "C" JNIEXPORT type JNICALL
JNI(jstring) Java_org_pipeknight_mobile_Driver_boot(JNIEnv *env, jclass cls, jint fd, jstring card,
                                                   jboolean vulkan, jboolean racing, jboolean skip,
                                                   jboolean half, jint language) {
    auto chars = env->GetStringUTFChars(card, nullptr);
    if (!chars) return nullptr;
    std::string save(chars);
    env->ReleaseStringUTFChars(card, chars);
    try {
        auto reason = play(env, cls, fd, save, vulkan, racing, skip, half, language);
        if (env->ExceptionCheck()) return nullptr;
        return env->NewStringUTF(reason.empty() ? "Session ended." : reason.c_str());
    } catch (const std::exception &) {
        return env->NewStringUTF("Cannot start this session.");
    }
}
JNI(void) Java_org_pipeknight_mobile_Driver_screen(JNIEnv *env, jclass, jobject target) {
    std::lock_guard lock(guard);
    if (window) ANativeWindow_release(window);
    window = target ? ANativeWindow_fromSurface(env, target) : nullptr;
    changed = true;
}
JNI(void) Java_org_pipeknight_mobile_Driver_note(JNIEnv *env, jclass, jstring text) {
#ifndef BENCH
    if (auto chars = env->GetStringUTFChars(text, nullptr)) {
        report::note(chars);
        env->ReleaseStringUTFChars(text, chars);
    }
#endif
}
JNI(void) Java_org_pipeknight_mobile_Driver_state(JNIEnv *, jclass, jint mode) {
    if (mode == 2) stopping = true;
    active = mode == 1;
    if (!active) {
        std::lock_guard lock(inputGuard);
        pad = {};
        pending = 0;
        mobile::touch.event(mobile::Touch::Cancel, 0, 0, 0, 0);
    }
}
JNI(void) Java_org_pipeknight_mobile_Driver_input(JNIEnv *, jclass, jint keys, jint steer, jint l, jint r,
                                                  jint brake, jint gas) {
    std::lock_guard lock(inputGuard);
    if (!active) return;
    pending |= keys & ~pad.buttons;
    pad = {uint16_t(keys), uint8_t(steer), uint8_t(l), uint8_t(r), uint8_t(brake), uint8_t(gas)};
}
