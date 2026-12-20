"""Private 2x2 rate experiment. Restrict to large scene batches. Off in player builds."""
from pathlib import Path
import sys

def integrate(text):
    if "// Mobile coarse" in text: return text
    def replace(a,b):
        nonlocal text
        if text.count(a)!=1: raise ValueError(a)
        text=text.replace(a,b)
    replace("bool g_strips = false;","""bool g_strips = false;
bool mobile_quad = false;
// Mobile coarse shading uses the spare strip pipeline only without strips.
// Only large, depth-writing batches. No snapshots, masks or per-row tests.
bool coarse_candidate(Batch &b, unsigned prims, unsigned snapshot) {
    if(mobile_quad && prims>=1024) {
        static unsigned samples=0;
        if(++samples%151==1) std::fprintf(stderr,"[quad] n=%u z=%d w=%d mip=%d snap=%u w64=%u max=%d bp=%u/%u mask=%x clip=%x/%x\\n",prims,b.zte,b.zwrite,b.any_mip,snapshot,b.fbw,b.maxx,b.fbp,b.zbp,b.setups[4],b.setups[10],b.setups[11]);
    }
    if (!mobile_quad || prims < 256 || !b.zte ||
        snapshot || !b.fbw || b.maxx >= int(b.fbw*64u) || b.fbp == b.zbp) return false;
    for (size_t i = 0; i < b.setups.size(); i += kSetupWords) {
        const auto *s = &b.setups[i];
        if ((s[7] & (3u << 28)) || s[4] || (s[10] & 65537u) != 65536u ||
            (s[11] & 65537u) != 65536u) return false;
    }
    unsigned triangles=0;
    for (unsigned i = 0; i < prims; ++i)
        triangles += (b.prims.data()[i*kPrimWords+1] & 255u) == 0u;
    if (triangles < prims*3u/4u) return false;
    static unsigned seen=0;
    if (b.any_mip && seen%127u==0) std::fprintf(stderr, "[quad] accepted mip %u\\n",prims);
    if ((++seen % 500u)==1u) std::fprintf(stderr, "[gpu] coarse accepted %u (%u shapes)\\n",seen,prims);
    return true;
}""")
    replace("c.strips = lists.strips || g_split;", "c.strips = c.strips || lists.strips || g_split;")
    replace("mip_offset != 0xFFFFFFFFu, lists.strips || g_split});",
            "mip_offset != 0xFFFFFFFFu, lists.strips || g_split || coarse_candidate(b, prims, snapshot)});")
    replace("auto make_pipeline = [=](int entry, bool mip, bool strips = false)", "auto make_pipeline = [=](int entry, bool mip, bool strips = false, bool quad = false)")
    replace('set(has_strips, "ROWS", strips ? 2.0 : static_cast<double>(tile));',
            'set(has_strips, "ROWS", quad ? tile / 4.0 : strips ? 2.0 : static_cast<double>(tile));')
    anchor="if (strips && !(g_raster_strips = make_pipeline(kRaster, false, true))) return false;"
    replace(anchor,anchor+"""
    mobile_quad = !strips && scale == 1 && (tile == 8 || tile == 16) && shader_text.empty() &&
        !g_live && !g_bench.configured && os::env("PS2_ANDROID_QUAD") == "1";
    if (mobile_quad) {
        g_raster_strips = make_pipeline(kRaster, false, false, true);
        g_raster_strips_mip = make_pipeline(kRaster, true, false, true);
        mobile_quad = g_raster_strips != nullptr && g_raster_strips_mip != nullptr;
        std::fprintf(stderr, "[gpu] Mobile coarse shading %d\\n", int(mobile_quad));
    }""")
    return text

def coarse(shader):
    if "// Mobile coarse" in shader:return shader
    if "// Mobile pixel accumulator" not in shader:raise ValueError("accumulator missing")
    def swap(a,b):
        nonlocal shader
        if shader.count(a)!=1:raise ValueError(a)
        shader=shader.replace(a,b)
    swap("    let sx = (origin & 0xFFFFu) * TILE + lid.x;", """    // Mobile coarse tile, no change to lists or guest addresses
    let quad = !STRIPS && !SPLIT && ROWS * 4u == TILE;
    let lane = lid.y * TILE + lid.x;
    let sx = (origin & 0xFFFFu) * TILE + select(lid.x, (lane % (TILE / 2u)) * 2u, quad);""")
    swap("strip * 2u + lid.y;", "strip * 2u + select(lid.y, (lane / (TILE / 2u)) * 2u, quad);")
    swap("var<private> mobile_color: u32;", """var<private> mobile_wrote: u32;
var<private> mobile_color: u32;""")
    swap("    mobile_color = ((value", "    mobile_wrote |= 1u;\n    mobile_color = ((value")
    swap("        mobile_depth = z & zl.mask;", "        mobile_wrote |= 2u;\n        mobile_depth = z & zl.mask;")
    anchor="    mobile_commit(pix_zl, k, original_depth, mobile_depth);"
    swap(anchor,anchor+"""
    if (quad && mobile_wrote != 0u) {
        for (var n = 1u; n < 4u; n++) {
            let tx = sx + (n & 1u);
            let ty = sy + (n >> 1u);
            if ((mobile_wrote & 1u) != 0u) { store(addr(fmt_at(setups+30u), tx, ty), k, mobile_color); }
            if ((mobile_wrote & 2u) != 0u) { store(addr(fmt_at(setups+35u), tx, ty), k, mobile_depth); }
        }
    }""")
    return shader

if __name__=="__main__":
    for directory in sys.argv[1:]:
        root=Path(directory)/"runtime/src/gs/gpu"
        for file,edit in [("gpu.cpp",integrate),("gs.wgsl",coarse)]:
            p=root/file
            original=p.read_text()
            next_text=edit(original)
            if original!=next_text:p.write_text(next_text)
