// The producer must never hold the surface lock while waiting for the queue.
struct Render {
    std::atomic<bool> drain{false};
    std::thread worker;
    Render() {
        if (gpu::mode() != gpu::Mode::primary) return;
        ps2::start_render_thread();
        worker = std::thread([this] {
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
        drain = true;
        ps2::wake_render_thread();
        worker.join();
    }
    ~Render() { finish(); }
};
