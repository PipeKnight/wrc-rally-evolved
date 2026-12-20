"""Bring the demand-driven single-page read scheduling to the older mobile runtime."""
from pathlib import Path
import sys

def add_early(s):
    if 'PS2_EARLY_FIFO' in s: return s
    def add(anchor,new):
        nonlocal s
        if s.count(anchor)!=1: raise ValueError(anchor)
        s=s.replace(anchor,new)
    anchor="std::uint32_t g_surface_width = 0, g_surface_height = 0;"
    add(anchor,anchor+"""
bool g_early_fifo = false;
std::uint32_t g_fifo_window = 0, g_fifo_hold = 0;""")
    anchor='    if (const char *scale = std::getenv("PS2_SCALE"))'
    add(anchor,'''    g_early_fifo = os::env("PS2_EARLY_FIFO") == "1";
    g_fifo_window = g_fifo_hold = 0;
'''+anchor)
    anchor="""    if (b.key != ~0ull && b.key != key) {
        g_why = kWhyKey;
        emit_all();
    }"""
    add(anchor,"""    if (b.key != ~0ull && b.key != key) {
        const bool start_early = g_fifo_window && g_scale == 1 &&
            b.prims.size() / kPrimWords >= 1600 &&
            !g_live && !hw::enabled() && !g_bench.capturing && !g_profile_out;
        g_why = kWhyKey;
        emit_all();
        if (start_early) {
            g_fifo_window = 0;
            submit();
        }
    }""")
    anchor="void flush() {\n    if (g_mode == Mode::off) return;"
    add(anchor,anchor+"\n    if (g_fifo_window && !--g_fifo_window) g_fifo_hold = 0;")
    start=s.index("bool finish_download(")
    end=s.index("\n}",start)
    piece=s[start:end]
    revised=piece.replace("const auto started = diagnose ?", """const bool sample = g_early_fifo && g_scale == 1 && g_pending.bytes == 8192;
    const auto started = (diagnose || sample) ?""").replace("const bool done = g_pending.ready;", """if (!sample || !g_pending.ready) g_fifo_hold = 0;
    else if (std::chrono::steady_clock::now() - started >= std::chrono::milliseconds(5)) g_fifo_hold = 4;
    else if (g_fifo_hold) --g_fifo_hold;
    g_fifo_window = g_fifo_hold ? 2 : 0;
    const bool done = g_pending.ready;""")
    assert "g_fifo_hold = 4" in revised and "const bool sample" in revised
    add(piece,revised)
    return s

def integrate(s):
    s=add_early(s)
    # A small Z probe can straddle two 64 x 32 pages and even two page
    # rows. The copied span then includes the unused pages between rows.
    anchor="g_pending.bytes == 8192;"
    marker="g_pending.bytes > 0 && g_pending.bytes <= 8192u * 16u;"
    if marker in s: return s
    if s.count(anchor)!=1: raise ValueError("FIFO size guard changed")
    return s.replace(anchor,marker)

if __name__=="__main__":
    for directory in sys.argv[1:]:
        path=Path(directory)/"runtime/src/gs/gpu/gpu.cpp"
        original=path.read_text()
        updated=integrate(original)
        if updated!=original: path.write_text(updated)