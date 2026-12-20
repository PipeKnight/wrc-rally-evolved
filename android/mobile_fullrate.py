"""Full-rate mobile color path for native 32-bit targets with Z24 or Z32."""
def patch_main(src,cpp):
    def edit(s,a,b):
        if s.count(a)!=1: raise ValueError(a)
        return s.replace(a,b)
    # The same swizzle applies to depth 24 and 32. Keep the existing high byte
    # for Z24, stay on the original shader for packed 16-bit surfaces.
    src=edit(src,"override SCALE: u32", "override MOBILE32: bool = false;\noverride SCALE: u32")
    src=edit(src,"    pix_fl = addr(fmt_at(setups + 30u), u32(x), u32(y));\n    pix_zl = addr(fmt_at(setups + 35u), u32(x), u32(y));","""    if (MOBILE32) {
        let offset = spread_x(sx) | spread_y(sy);
        let page = ((sx >> 6u) + (sy >> 5u) * data[setups + 31u]) * 2048u;
        let fbase = (data[setups + 30u] >> 2u) + page;
        let zbase = (data[setups + 35u] >> 2u) + page;
        pix_fl = Loc((fbase + offset) & 1048575u, 0u, 0xFFFFFFFFu);
        pix_zl = Loc((zbase + (offset ^ 1536u)) & 1048575u, 0u, data[setups + 39u]);
    } else {
        pix_fl = addr(fmt_at(setups + 30u), u32(x), u32(y));
        pix_zl = addr(fmt_at(setups + 35u), u32(x), u32(y));
    }""")
    src=edit(src,"    let raw = load_at(l, k);\n    switch s.fpsm", """    let raw = load_at(l, k);
    if (MOBILE32) { return raw; }
    switch s.fpsm""")
    anchor="fn write_frame(s: Setup, l: Loc, k: u32, c: u32, mask: u32) {"
    src=edit(src,anchor,anchor+"""
    if (MOBILE32) {
        var value = c;
        if (mask != 0u) { value = (c & ~mask) | (load_at(l,k) & mask); }
        atomicStore(&vram[l.word], value);
        return;
    }""")
    anchor="    return blend4(fetch_at(s, xa, ya, k), fetch_at(s, xb, ya, k), fetch_at(s, xa, yb, k), fetch_at(s, xb, yb, k), fx, fy);"
    src=edit(src,anchor,"""    if (MOBILE32 && s.dec < 0x10000000u) {
        let last = arrayLength(&decoded) - 1u;
        let a = s.dec + (ya << s.tw);
        let b = s.dec + (yb << s.tw);
        return blend4(decoded[min(a+xa,last)], decoded[min(a+xb,last)],
                      decoded[min(b+xa,last)], decoded[min(b+xb,last)], fx, fy);
    }
"""+anchor)
    # Reuse the secondary slot only when strips are disabled. The backend
    # already owns its creation, bind transitions, mip wait and teardown.
    cpp=edit(cpp,"bool g_strips = false;","""bool g_strips = false;
bool mobile_color32 = false;
bool mobile_target32(const Batch &b) {
    if (!mobile_color32 || b.fpsm != PSMCT32 || (b.zpsm != PSMZ24 && b.zpsm != PSMZ32))
        return false;
    static unsigned seen=0;
    if ((++seen % 4096u)==1u) std::fprintf(stderr,"[mobile32] field=%llu batches=%u z=%u\\n",
        static_cast<unsigned long long>(frame_count()),seen,b.zpsm);
    return true;
}""")
    cpp=edit(cpp,"c.strips = lists.strips || g_split;","c.strips = c.strips || lists.strips || g_split;")
    cpp=edit(cpp,"mip_offset != 0xFFFFFFFFu, lists.strips || g_split});",
             "mip_offset != 0xFFFFFFFFu, lists.strips || g_split || mobile_target32(b)});")
    cpp=edit(cpp,"auto make_pipeline = [=](int entry, bool mip, bool strips = false)", "auto make_pipeline = [=](int entry, bool mip, bool strips = false, bool mobile = false)")
    cpp=edit(cpp,"WGPUConstantEntry constants[9];","WGPUConstantEntry constants[10];")
    anchor='set(true, "SCALE", static_cast<double>(scale));'
    cpp=edit(cpp,anchor,anchor+'\n        set(mobile, "MOBILE32", 1.0);')
    anchor="if (strips && !(g_raster_strips = make_pipeline(kRaster, false, true))) return false;"
    cpp=edit(cpp,anchor,anchor+"""
    mobile_color32 = !strips && scale == 1 && shader_text.empty() &&
        !g_live && !hw::enabled() && !g_bench.configured && os::env("PS2_PILOT_NATIVE32") == "1";
    if (mobile_color32) {
        g_raster_strips = make_pipeline(kRaster, false, false, true);
        g_raster_strips_mip = make_pipeline(kRaster, true, false, true);
        mobile_color32 = g_raster_strips && g_raster_strips_mip;
        if (mobile_color32) std::fprintf(stderr, "[gpu] native-scale 32-bit color with Z24/Z32\\n");
    }""")
    return src,cpp
