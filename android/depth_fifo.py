"""Coalesce CPU FIFO reads from a single small Z24 transfer in the Android runtime."""
from pathlib import Path
import sys

def integrate(text):
    if "struct MobileDepthTail" in text: return text
    def edit(pattern, new):
        nonlocal text
        if text.count(pattern)!=1: raise ValueError(pattern)
        text=text.replace(pattern,new)
    anchor="ShadowDownload g_shadow_download{};"
    edit(anchor,anchor+"""
// Owned by the emulation thread except while it waits on the first blocking
// queue message. Never reuse across transfers, even at identical coordinates.
struct MobileDepthTail {
    DownloadKey key{};
    std::uint8_t bytes[64]{};
    std::uint32_t size = 0;
} g_tail;
""")
    edit("    g_shadow = DownloadKey{};", "    g_tail.size = 0;\n    g_shadow = DownloadKey{};")
    edit("    switch (reg) {\n    case 0x50: g_shadow.buf", "    g_tail.size = 0;\n    switch (reg) {\n    case 0x50: g_shadow.buf")
    edit('    s.tag("gs");','    if (s.loading()) g_tail.size = 0;\n    s.tag("gs");')
    anchor="    const std::uint32_t seen = g_downloads.load();"
    edit(anchor,"""    static const bool coalesce = ps2::os::env("PS2_ANDROID_FIFO") != "0";
    bool prime = false;
    if (coalesce && kind == PSMZ24 && g_shadow_download.active && qwords > 0) {
        if (key.offset && key.offset < g_tail.size && bytes <= g_tail.size - key.offset &&
            g_tail.key.buf == key.buf && g_tail.key.reg == key.reg && g_tail.key.pos == key.pos) {
            std::memcpy(data, g_tail.bytes + key.offset, bytes);
            // Advance the actual cursor in order even for a partial read. The
            // queue message never carries a pointer into guest memory here.
            const std::uintptr_t dummy = 0;
            queue::post(queue::kDownload, qwords, 2, &dummy, sizeof dummy);
            return;
        }
        prime = key.offset == 0 && g_shadow_download.qwords <= 4 && g_shadow_download.qwords > qwords;
        if (prime) g_tail.key = key;
    }
    g_tail.size = 0;
"""+anchor)
    edit("queue::post(queue::kDownload, qwords, 0, &target","queue::post(queue::kDownload, qwords, prime ? 1 : 0, &target")
    edit("    remember(key, data, bytes);","    if (!depth) remember(key, data, bytes);")
    anchor="            render_read_image(reinterpret_cast<std::uint8_t *>(target), h.arg0);"
    edit(anchor,"""            if (h.arg1 == 2) {
                std::uint8_t discard[64];
                render_read_image(discard, h.arg0);
                break;
            }
            const bool peek = h.arg1 == 1 && g_transfer.active && !g_transfer.x && !g_transfer.y && !g_carried &&
                (g_state.trxdir & 3u) == 1 && g_tail.key.buf == g_state.bitbltbuf &&
                g_tail.key.pos == g_state.trxpos && g_tail.key.reg == g_state.trxreg;
"""+anchor+"""
            if (peek) {
                // Peek into the exact same downloaded image. Leave the cursor
                // and 24-bit packing state where the requested read left them.
                const auto cursor = g_transfer;
                const auto carried = g_carried;
                std::uint8_t saved[sizeof g_carry];
                std::memcpy(saved, g_carry, sizeof saved);
                const auto total = static_cast<std::uint32_t>(g_shadow_download.qwords);
                render_read_image(g_tail.bytes + h.arg0 * 16, total - h.arg0);
                g_tail.size = 16 * total;
                g_transfer = cursor;
                g_carried = carried;
                std::memcpy(g_carry, saved, sizeof saved);
            }""")
    return text

if __name__=="__main__":
    for directory in sys.argv[1:]:
        path=Path(directory)/"runtime/src/gs/gs.cpp"
        original=path.read_text()
        updated=integrate(original)
        if updated!=original: path.write_text(updated)
