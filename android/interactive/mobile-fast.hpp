#include "frame_drop.hpp"
#ifndef TUNE
#define TUNE(thread)
#endif
// The producer must never hold the surface lock while waiting for the queue.
struct Render {
    std::atomic<bool> drain{false};
    std::thread worker, vectors;
    // With split, VIF1 and VU1 get a thread of their own. Start it before the guest posts any work.
    explicit Render(bool split = false) {
        if (gpu::mode() != gpu::Mode::primary) return;
        ps2::start_render_thread();
        if (split) {
            ps2::start_vu_thread();
            vectors = std::thread([] {
                TUNE("vu");
                ps2::run_vu_thread();
            });
        }
        worker = std::thread([this] {
            TUNE("render");
            auto display = [](const ps2::gs::DisplayRegs &regs) { present(&regs); };
            for (;;) {
                bool finishing = drain.load();
                if (ps2::gs::render_pending(display, 8.0) != ps2::Rendered::idle) continue;
                if (finishing) break;
                ps2::wait_render_work(2);
            }
        });
    }
    void post() {
        if (worker.joinable()) ps2::post_present();
        else present();
    }
    void finish() {
        if (!worker.joinable()) return;
        // The vector thread never returns. Empty its queue and leave it asleep until the process ends.
        if (vectors.joinable()) {
            ps2::drain_vu_thread();
            vectors.detach();
        }
        drain = true;
        ps2::wake_render_thread();
        worker.join();
    }
    ~Render() { finish(); }
};
